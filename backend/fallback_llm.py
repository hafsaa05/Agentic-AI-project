"""Fallback inference when Gemini is unavailable.

Chain: Claude (Anthropic) → Groq → DigitalOcean GenAI. Claude runs through the
official `anthropic` SDK, since its native API is not OpenAI-compatible (separate
`system` field, content-block responses). Groq and DO are OpenAI-compatible and
share the urllib path below. DO is disabled by default via DO_FALLBACK_ENABLED —
its account is out of credit, and a rung that answers 402 turns a Gemini outage
into a billing error. Flip the flag to restore it.

The Groq rung runs a reasoning model under a hard per-minute token budget, so two
things matter here that do not matter for Gemini: reasoning tokens are billed
against max_tokens, and prompt + max_tokens share one TPM allowance.
"""

import asyncio
import json
import logging
import re
import time
import urllib.error
import urllib.request
from typing import Callable

import anthropic

from backend.config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    ANTHROPIC_MODEL_PREMIUM,
    ANTHROPIC_WORKSPACE_ID,
    DO_API_KEY,
    DO_BASE_URL,
    DO_FALLBACK_ENABLED,
    DO_FALLBACK_MODEL,
    GROQ_API_KEY,
    GROQ_BASE_URL,
    GROQ_MODEL,
    GROQ_REASONING_EFFORT,
    GROQ_TPM_BUDGET,
)

logger = logging.getLogger(__name__)

# Per-attempt read timeout. Kept tight so a slow/stalled provider (e.g. DO, which
# hangs on large prompts) fails fast and we fall through to the next provider instead
# of freezing the whole request. Healthy providers answer these sizes in <15s.
_DEFAULT_TIMEOUT = 90
_MAX_RETRIES = 3

# Claude gets longer than the free rungs, because the trade is different there.
# Groq and DO are free and interchangeable, so a slow one is worth abandoning
# immediately. Claude is PAID and now leads the chain: giving up on it early
# throws away the tokens already spent AND demotes the request to a weaker
# provider, so it is worth waiting out. Measured: a grounded research call runs
# ~68s (six searches land ~70k tokens in context), a lesson call ~33s.
_CLAUDE_TIMEOUT = 150
_CLAUDE_SEARCH_TIMEOUT = 240

# Floor for Claude's output reservation. The callers' max_tokens (7000 for a lesson)
# is sized for Groq's free-tier TPM allowance, which counts prompt + max_tokens
# against one per-minute budget — a limit Claude does not share. Claude writes a
# denser lesson than Gemini and ran into that 7000 ceiling mid-string: the JSON came
# back truncated and the request failed validation with "Unterminated string ... 422"
# after the tokens were already paid for. Only a floor, so a caller asking for more
# still gets it, and unused reservation is not billed.
_CLAUDE_MIN_MAX_TOKENS = 16000

# Smallest output reservation we'll shrink to when a provider rejects a request as
# "too large". Groq's free tier counts max_tokens toward its per-minute token budget
# (TPM), so an oversized max_tokens alone can trip a 413 even on a short prompt.
_MIN_MAX_TOKENS = 1024

# Held back from the TPM budget for the difference between our char/4 token estimate
# and the provider's real tokenizer. JSON-heavy prompts tokenize worse than prose.
_TPM_MARGIN = 400

# Ceiling on how long we honor a provider's "try again in Ns" hint. See _retry_after_seconds.
_MAX_RATE_LIMIT_WAIT = 35.0

# Models that spend hidden reasoning tokens out of max_tokens before answering.
# They accept OpenAI's `reasoning_effort`; models that don't 400 on the unknown field,
# so it is only sent to these.
_REASONING_MODEL_PREFIXES = ("openai/gpt-oss", "qwen/qwen3")


class EmptyCompletionError(RuntimeError):
    """Provider returned 200 with no answer text.

    For a reasoning model this means the whole max_tokens budget went to reasoning
    and the response was cut before the content began. Raised rather than returned
    so it is retried/failed over instead of surfacing as a JSON parse error three
    call frames away."""


# OpenAI-compatible providers, tried in order after Claude fails (or is unconfigured).
# (label, base_url, api_key, model, tpm_budget) — tpm_budget 0 = no trimming.
_PROVIDERS = [
    ("GROQ", GROQ_BASE_URL, GROQ_API_KEY, GROQ_MODEL, GROQ_TPM_BUDGET),
]
if DO_FALLBACK_ENABLED:
    _PROVIDERS.append(("DO", DO_BASE_URL, DO_API_KEY, DO_FALLBACK_MODEL, 0))

# Claude goes through the anthropic SDK, not the urllib path above, so it is not a
# _PROVIDERS row — the client is built once here and reused across calls.
# default_headers, not a per-call param: messages.create() has no typed workspace
# kwarg for this (only identity-linked keys need it — see config.py), so it goes
# on as a raw header, once, rather than threaded through every call site.
_CLAUDE_CLIENT = (
    anthropic.Anthropic(
        api_key=ANTHROPIC_API_KEY,
        default_headers=(
            {"anthropic-workspace-id": ANTHROPIC_WORKSPACE_ID} if ANTHROPIC_WORKSPACE_ID else None
        ),
    )
    if ANTHROPIC_API_KEY
    else None
)

# "CLAUDE -> GROQ" / "CLAUDE -> GROQ -> DO" — logged so it is obvious from a log line
# alone which rungs were actually available for a failed request. ASCII arrow, not
# "→": a Windows console defaults to cp1252, which cannot encode it, and the logging
# call then dies inside the handler instead of printing the chain.
CHAIN = " -> ".join(
    (["CLAUDE"] if ANTHROPIC_API_KEY else [])
    + [label for label, _u, key, _m, _t in _PROVIDERS if key]
) or "none configured"

# Kept as the private name the call sites already use.
_CHAIN = CHAIN
# What a rungs="openai" call can actually reach: Claude runs on its own rung.
_OPENAI_CHAIN = " -> ".join(label for label, _u, key, _m, _t in _PROVIDERS if key) or "none configured"


def _chain_for(rungs: str) -> str:
    return _OPENAI_CHAIN if rungs == "openai" else _CHAIN


def _estimate_tokens(messages: list[dict]) -> int:
    """Rough prompt size in tokens. ~4 chars/token plus per-message framing."""
    return sum(len(m.get("content") or "") for m in messages) // 4 + 8 * len(messages)


def _fit_max_tokens(messages: list[dict], max_tokens: int, tpm: int, label: str) -> int:
    """Shrink the output reservation so prompt + max_tokens fits the provider's TPM.

    Groq counts both halves against one per-minute allowance, so a request can 413
    purely because max_tokens was optimistic. Trimming up front costs one round trip
    less than discovering it from the 413 path."""
    if tpm <= 0:
        return max_tokens
    room = tpm - _estimate_tokens(messages) - _TPM_MARGIN
    if room >= max_tokens:
        return max_tokens
    fitted = max(_MIN_MAX_TOKENS, room)
    logger.warning(
        "[%s-FALLBACK] trimming max_tokens %d → %d to fit %d TPM budget",
        label, max_tokens, fitted, tpm,
    )
    return fitted


def _chat_sync(
    label: str, base_url: str, api_key: str, model: str,
    messages: list[dict], max_tokens: int, timeout: int, json_mode: bool = False,
) -> tuple[str, dict | None]:
    """Blocking call to an OpenAI-compatible chat endpoint. Returns (text, usage).

    `json_mode` asks for response_format json_object: the provider then refuses
    (HTTP 400 json_validate_failed) rather than returning a truncated or chatty
    answer, and the caller moves on to the next rung instead of failing the
    whole lesson on a JSON parse error."""
    body: dict = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if model.startswith(_REASONING_MODEL_PREFIXES):
        body["reasoning_effort"] = GROQ_REASONING_EFFORT
    payload = json.dumps(body).encode()
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            # Groq's Cloudflare edge blocks the default Python-urllib UA (error 1010).
            "User-Agent": "clarimind/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    raw_usage = data.get("usage") or {}
    usage = None
    if raw_usage:
        usage = {
            "input": raw_usage.get("prompt_tokens", 0),
            "output": raw_usage.get("completion_tokens", 0),
            "total": raw_usage.get("total_tokens", 0),
            # Which provider actually answered. Recorded by the caller so a
            # fallback run's cost is not priced at the Gemini rate.
            "model": model,
        }
        logger.info(
            "[%s-FALLBACK] Tokens — input: %d, output: %d, total: %d",
            label, usage["input"], usage["output"], usage["total"],
        )
    choice = data["choices"][0]
    content = (choice["message"].get("content") or "").strip()
    if not content:
        # A reasoning model that hits the cap mid-thought returns an empty content
        # field with finish_reason "length" and the reasoning trace intact.
        raise EmptyCompletionError(
            f"{label} returned no content (finish_reason={choice.get('finish_reason')}, "
            f"max_tokens={max_tokens})"
        )
    return content, usage


def _read_err_body(e: urllib.error.HTTPError) -> str:
    """Pull the response body off an HTTPError so the provider's actual message
    (e.g. Groq's 'reduce your message size') is logged instead of a bare status code."""
    try:
        return e.read().decode(errors="replace")
    except Exception:
        return ""


def _retry_after_seconds(body: str, default: float) -> float:
    """Parse a provider's 'try again in 1.93s' / 'in 255ms' rate-limit hint into
    seconds, with a small buffer and a hard cap so a retry never stalls the request."""
    m = re.search(r"try again in ([\d.]+)\s*(ms|s)\b", body)
    if not m:
        return min(default, 20.0)
    secs = float(m.group(1)) / (1000.0 if m.group(2) == "ms" else 1.0)
    # Buffer for clock skew; cap so one wait clears a typical rolling-window overflow
    # without stalling forever on a request that can never fit the TPM budget.
    #
    # 35s, not 20s: on an 8000 TPM budget a lesson call that lands right after the
    # research call is told to wait ~27s. Capping under the quoted wait means retrying
    # into the same full window and burning an attempt, which is how a recoverable
    # 429 turns into a failed request.
    return max(0.25, min(secs + 0.5, _MAX_RATE_LIMIT_WAIT))


# Anthropic's server-side web search — what replaces the Google Search grounding
# the Gemini research runner carries, now that Claude is the first research rung.
# ONLY the research call turns it on: searches are billed on top of tokens, and a
# lesson or quiz call has the research text in front of it already.
_WEB_SEARCH_TOOL_TYPE = "web_search_20260209"

# Total searches allowed across the WHOLE turn, resumes included. max_uses is
# enforced per request, so re-sending the tool unchanged on every pause_turn resume
# hands the model a fresh allowance each leg: a 6-use tool ran 11 searches over four
# legs and took 412s. _web_search_tool() spends this budget down instead.
_WEB_SEARCH_MAX_USES = 6

# A server tool hands the turn back with stop_reason "pause_turn" so the caller
# can resume it. Bounded: a resume loop that never converges bills forever.
_MAX_PAUSE_RESUMES = 3

# Models that think whether or not you ask, and REJECT thinking={"type":"disabled"}
# with a 400. On those the parameter is omitted entirely and max_tokens has to be
# large enough for thinking plus the answer — there is no off switch to hit.
_THINKING_ALWAYS_ON = ("claude-fable-", "claude-mythos-")


def resolve_claude_model(length: str = "detailed", web_search: bool = False) -> str:
    """Which Claude a request gets: the everyday rung, or the premium one.

    Two things earn the premium tier, and both are the learner's own choice:

    - `web_search` — not a quality call but a HARD requirement. The
      web_search_20260209 tool needs Opus 4.6+ / Sonnet 4.6+; asking Haiku for it
      400s, the research rung falls through to Gemini, and the learner waits out
      a Claude call that was never going to work.
    - `length="max"` — the fidelity tier. It asks for more diagrams, more
      labelled parts and deeper narration off the same research, which is exactly
      the work a bigger model does better.

    Everything else runs on the cheap rung. Both ids are env-overridable, so this
    stays a policy about WHEN to spend, not a hardcoded model list.
    """
    return ANTHROPIC_MODEL_PREMIUM if (web_search or length == "max") else ANTHROPIC_MODEL


def _thinking_param(thinking: bool, model: str) -> dict | None:
    """What to send as `thinking`, or None to omit the parameter.

    Off is the important direction. Every Claude 5 model runs ADAPTIVE thinking
    when `thinking` is omitted, and its default display is "omitted" — so the
    reasoning is billed against max_tokens, arrives as thinking blocks this module
    does not read, and shows up as nothing at all. A structured-JSON call that
    plans a whole lesson before writing a single character can spend the entire
    max_tokens ceiling that way and return stop_reason=max_tokens with zero text,
    which is exactly what a 16k lesson call did in production.

    On is expressed by OMITTING the parameter rather than sending a value: the
    right value differs per model family ({"type":"adaptive"} on Claude 4.6+,
    {"type":"enabled","budget_tokens":N} before that), and every family's own
    default is already the mode we want. Both model ids are operator-configurable,
    so guessing wrong here would 400 every research call on some models.
    """
    if thinking or model.startswith(_THINKING_ALWAYS_ON):
        return None
    return {"type": "disabled"}


def _web_search_tool(remaining: int) -> dict:
    """The web-search tool definition with the searches still left in this turn."""
    return {"type": _WEB_SEARCH_TOOL_TYPE, "name": "web_search", "max_uses": remaining}


def _chat_claude_sync(
    messages: list[dict], max_tokens: int, timeout: int, web_search: bool = False,
    thinking: bool = False, model: str | None = None,
    on_text: "Callable[[str | None], None] | None" = None,
) -> tuple[str, dict | None]:
    """Blocking call to Claude via the official Anthropic SDK. Returns (text, usage).

    Claude takes the system prompt as its own field rather than a role:"system"
    message, so it is split out of the OpenAI-shaped messages list the callers
    below build for the (also OpenAI-compatible) Groq/DO rungs. The kwarg is
    omitted rather than passed as system=None when there is no system message —
    the API rejects an explicit null ("system: Input should be a valid array")
    where it accepts the key being absent entirely.

    With `web_search`, the model may pause mid-turn to run a search; the loop
    resumes it by feeding its own partial content back as history, and sums usage
    across every leg so the cost report covers the whole turn rather than the
    last one. `timeout` is the budget for the WHOLE turn, not per leg: each resume
    gets only what is left of it, so a search-heavy turn cannot quietly run for
    _MAX_PAUSE_RESUMES x timeout seconds while the learner waits on a spinner.

    With `on_text`, the answer is STREAMED and each text delta is handed to it as
    it arrives (called on this worker thread). It first receives None, meaning
    "any text you saw from an earlier attempt is void" — a retried call starts its
    answer over. This is what lets the loading screen show the lesson being
    planned live instead of a spinner."""
    model = model or ANTHROPIC_MODEL
    system = next((m["content"] for m in messages if m["role"] == "system"), None)
    turns = [m for m in messages if m["role"] != "system"]
    kwargs = {"model": model, "max_tokens": max_tokens, "messages": turns}
    if system:
        kwargs["system"] = system
    if web_search:
        kwargs["tools"] = [_web_search_tool(_WEB_SEARCH_MAX_USES)]
    thinking_param = _thinking_param(thinking, model)
    if thinking_param is not None:
        kwargs["thinking"] = thinking_param

    deadline = time.monotonic() + timeout
    parts: list[str] = []
    tokens_in = tokens_out = searches = 0
    stop_reason = None
    for _ in range(_MAX_PAUSE_RESUMES + 1):
        left = deadline - time.monotonic()
        if left <= 0:
            logger.warning("[CLAUDE] turn budget of %ds spent after %d search(es)", timeout, searches)
            break
        client = _CLAUDE_CLIENT.with_options(timeout=left)
        if on_text is None:
            response = client.messages.create(**kwargs)
        else:
            if not parts:
                on_text(None)
            with client.messages.stream(**kwargs) as stream:
                for delta in stream.text_stream:
                    on_text(delta)
                response = stream.get_final_message()
        stop_reason = response.stop_reason
        tokens_in += response.usage.input_tokens
        tokens_out += response.usage.output_tokens
        searches += sum(1 for b in response.content if b.type == "server_tool_use")
        parts.append("".join(b.text for b in response.content if b.type == "text"))
        if stop_reason != "pause_turn":
            break
        kwargs["messages"] = [*kwargs["messages"], {"role": "assistant", "content": response.content}]
        if web_search:
            # Spend the turn's search budget down — see _WEB_SEARCH_MAX_USES. Once it
            # is gone the tool is dropped from the request entirely rather than sent
            # with max_uses=0: leaving it in place lets the model keep asking and
            # collecting "max_uses exceeded" results, and every extra leg re-sends the
            # whole search transcript as input tokens.
            left_uses = _WEB_SEARCH_MAX_USES - searches
            if left_uses > 0:
                kwargs["tools"] = [_web_search_tool(left_uses)]
            else:
                kwargs.pop("tools", None)

    content = "".join(parts).strip()
    if not content:
        # Naming the cause matters: the two ways this happens need opposite fixes.
        # Thinking that ate the whole ceiling wants thinking off or a bigger
        # max_tokens; anything else is a genuinely empty answer.
        cause = (
            f" — {tokens_out} output tokens were spent with thinking ON, so the"
            " reasoning consumed the max_tokens ceiling before any text was written"
            if stop_reason == "max_tokens" and thinking_param is None and tokens_out
            else ""
        )
        raise EmptyCompletionError(
            f"CLAUDE returned no content (stop_reason={stop_reason}){cause}"
        )
    usage = {
        "input": tokens_in,
        "output": tokens_out,
        "total": tokens_in + tokens_out,
        "model": model,
    }
    logger.info(
        "[CLAUDE] Tokens — input: %d, output: %d, total: %d%s",
        usage["input"], usage["output"], usage["total"],
        f", web searches requested: {searches}" if web_search else "",
    )
    return content, usage


async def _chat_claude(
    messages: list[dict], max_tokens: int, timeout: int, web_search: bool = False,
    thinking: bool = False, model: str | None = None,
    on_text: "Callable[[str | None], None] | None" = None,
) -> tuple[str, dict | None]:
    """Retry loop for the Claude rung — same shape as the per-provider loop in
    _chat below, minus the 413 handling (Claude has no shared TPM budget to trim
    for). Rate limits wait and retry; a deterministic 4xx, an empty completion, or
    an exhausted retry budget raises so _chat can fall through to Groq/DO."""
    last_err: Exception | None = None
    attempt = 0
    while attempt < _MAX_RETRIES:
        attempt += 1
        try:
            return await asyncio.to_thread(
                _chat_claude_sync, messages, max_tokens, timeout, web_search,
                thinking, model, *((on_text,) if on_text else ()),
            )
        except anthropic.RateLimitError as e:
            last_err = e
            if attempt < _MAX_RETRIES:
                wait = min(2.0 * attempt, _MAX_RATE_LIMIT_WAIT)
                logger.warning("[CLAUDE-FALLBACK] rate-limited — waiting %.1fs before retry", wait)
                await asyncio.sleep(wait)
        except anthropic.APIStatusError as e:
            last_err = e
            logger.warning("[CLAUDE-FALLBACK] HTTP %d: %s", e.status_code, str(e)[:300])
            if e.status_code >= 500 and attempt < _MAX_RETRIES:
                # Transient server error — retry, same as the Groq/DO 5xx path.
                await asyncio.sleep(2 * attempt)
                continue
            break  # deterministic 4xx (401/403/404/...) — next provider
        except EmptyCompletionError as e:
            last_err = e
            logger.warning("[CLAUDE-FALLBACK] %s — moving to next provider", e)
            break
        except anthropic.APITimeoutError as e:
            # Caught BEFORE APIConnectionError, which it subclasses. A timeout is
            # not retried: the budget is already generous (up to 240s on a search
            # call), so three attempts would stall one request for twelve minutes
            # to re-run something that just proved too slow. Same call the Groq
            # rung makes below — hand the turn to the next provider instead.
            last_err = e
            logger.warning("[CLAUDE] timed out after %ds — handing off to the next provider", timeout)
            break
        except anthropic.APIConnectionError as e:
            last_err = e
            logger.warning("[CLAUDE] attempt %d/%d failed: %s", attempt, _MAX_RETRIES, e)
            if attempt < _MAX_RETRIES:
                await asyncio.sleep(2 * attempt)
    raise last_err  # type: ignore[misc]


async def _chat(
    messages: list[dict],
    max_tokens: int = 6000,
    timeout: int = _DEFAULT_TIMEOUT,
    rungs: str = "all",
    web_search: bool = False,
    thinking: bool = False,
    model: str | None = None,
    on_text: "Callable[[str | None], None] | None" = None,
    json_mode: bool = False,
    max_rate_wait: float | None = None,
) -> tuple[str, dict | None]:
    """Try Claude, then each configured OpenAI-compatible provider in order, off
    the event loop.

    `rungs` selects which of those run. The research and lesson stages call Claude
    FIRST (rungs="claude"), fall through to Gemini in lesson_generator, and only
    then come back here for Groq (rungs="openai") — so this function has to be
    splittable, or Gemini could never sit between two of its rungs. The quiz stage
    keeps Gemini first and uses the whole chain ("all") unchanged.

    Per provider:
    - Transient failures (timeouts, connection drops, 5xx) get a quick retry, then
      we move to the next provider.
    - 413 "too large": halve max_tokens and retry the SAME provider (Groq counts
      max_tokens toward its TPM limit, so a single oversized request 413s outright).
    - 429 rate-limited: wait the duration the provider suggests and retry the SAME
      provider — short waits beat falling through to a slow backup.
    - Other deterministic 4xx (401/403/404/...) are NOT retried — straight to next.
    - An empty completion (reasoning model ran out of budget before answering) halves
      nothing and is not retried at the same size — it moves on, since the same
      request would spend the same budget on reasoning again.
    Raises the last error if every provider fails."""
    last_err: Exception | None = None
    if rungs in ("all", "claude") and _CLAUDE_CLIENT is not None:
        # Claude runs on its OWN budget, not the `timeout` the free rungs share —
        # see _CLAUDE_TIMEOUT. Searching costs the most wall-clock, so it gets the
        # larger of the two.
        claude_timeout = _CLAUDE_SEARCH_TIMEOUT if web_search else _CLAUDE_TIMEOUT
        claude_max_tokens = max(max_tokens, _CLAUDE_MIN_MAX_TOKENS)
        try:
            return await _chat_claude(
                messages, claude_max_tokens, claude_timeout, web_search, thinking, model,
                **({"on_text": on_text} if on_text else {}),
            )
        except Exception as e:
            last_err = e
            logger.warning("[FALLBACK] provider CLAUDE exhausted — trying next provider")
    if rungs == "claude":
        # Nothing else may run on this call — the caller has Gemini to try next.
        raise last_err or RuntimeError("Claude rung is not configured (no ANTHROPIC_API_KEY)")
    for label, base_url, api_key, model, tpm in _PROVIDERS:
        if not api_key:
            continue
        tokens = _fit_max_tokens(messages, max_tokens, tpm, label)
        attempt = 0
        while attempt < _MAX_RETRIES:
            attempt += 1
            try:
                return await asyncio.to_thread(
                    _chat_sync, label, base_url, api_key, model, messages, tokens, timeout,
                    json_mode,
                )
            except urllib.error.HTTPError as e:
                # HTTPError subclasses URLError, so it MUST be caught first.
                last_err = e
                body = _read_err_body(e)
                logger.warning("[%s-FALLBACK] HTTP %d: %s", label, e.code, body[:300])
                if e.code == 413 and tokens > _MIN_MAX_TOKENS:
                    # Single request too large. Shrink the output reservation (Groq counts
                    # max_tokens toward its TPM limit) and retry the same provider.
                    tokens = max(_MIN_MAX_TOKENS, tokens // 2)
                    logger.warning("[%s-FALLBACK] 413 too large — retrying same provider with max_tokens=%d", label, tokens)
                    continue
                if e.code == 429:
                    # Rate-limited (e.g. Groq's rolling-window TPM, when calls bunch up).
                    # The body says how long to wait; honor it and retry the SAME provider —
                    # a ~2s wait beats failing the request outright.
                    if attempt < _MAX_RETRIES:
                        wait = _retry_after_seconds(body, default=2.0 * attempt)
                        if max_rate_wait is not None and wait > max_rate_wait:
                            # The caller has a fast backup (Gemini) waiting: hand
                            # the request over rather than idle out a long window.
                            logger.warning(
                                "[%s-FALLBACK] rate-limited for %.1fs (> %.1fs cap) — handing off",
                                label, wait, max_rate_wait,
                            )
                            break
                        logger.warning("[%s-FALLBACK] rate-limited — waiting %.1fs before retry", label, wait)
                        await asyncio.sleep(wait)
                    continue
                if 400 <= e.code < 500:
                    break  # deterministic client error (400/401/403/404/...) — next provider
                # 5xx server error — transient; retry the same provider.
                if attempt < _MAX_RETRIES:
                    await asyncio.sleep(2 * attempt)
            except EmptyCompletionError as e:
                last_err = e
                logger.warning("[%s-FALLBACK] %s — moving to next provider", label, e)
                break
            except TimeoutError as e:
                # Provider too slow — retrying the same one just wastes more time.
                # Move straight to the next provider (Groq is fast and reliable).
                last_err = e
                logger.warning("[%s-FALLBACK] timed out after %ds — skipping to next provider", label, timeout)
                break
            except urllib.error.URLError as e:
                # Transient connection error — worth a quick retry on the same provider.
                last_err = e
                logger.warning("[%s-FALLBACK] attempt %d/%d failed: %s", label, attempt, _MAX_RETRIES, e)
                if attempt < _MAX_RETRIES:
                    await asyncio.sleep(2 * attempt)
        logger.warning("[FALLBACK] provider %s exhausted — trying next provider", label)
    raise last_err  # type: ignore[misc]


async def generate_research_fallback(
    topic: str, age_group: str, difficulty: str,
    rungs: str = "all", web_search: bool = False, model: str | None = None,
) -> tuple[str, dict | None]:
    """Synthesize research for a lesson. Returns (research text, usage).

    With `web_search` this is a GROUNDED call, not a degraded substitute: Claude
    runs Anthropic's server-side search before answering, which is what lets the
    Claude rung sit in front of Gemini without lessons losing current facts."""
    if rungs == "claude":
        logger.info(
            "[RESEARCH] Claude rung (%s)%s",
            model or ANTHROPIC_MODEL, " with web search" if web_search else "",
        )
    else:
        logger.warning("[RESEARCH] falling through to chain: %s", _chain_for(rungs))
    grounding = (
        "\n\nSearch the web for current, authoritative sources before answering, "
        "and prefer what you find there over recollection."
        if web_search else ""
    )
    messages = [
        {
            "role": "system",
            "content": (
                "You are an educational research assistant. "
                "Summarize key facts, concepts, and real-world context about the given topic "
                "for use in an educational lesson. Be factual and thorough."
                f"{grounding}"
            ),
        },
        {
            "role": "user",
            "content": (
                f"Research and summarize key facts about: {topic}\n"
                f"Audience: age group {age_group}, difficulty: {difficulty}"
            ),
        },
    ]
    # Grounded research is worth more room: the search results land in the model's
    # context and the summary is what every later stage reads.
    # Thinking stays ON here, unlike every other Claude call in this module. This
    # one writes prose, not JSON, and with web search it has to decide what to look
    # up and which result to trust — the part of the pipeline reasoning actually
    # pays for. It also cannot starve the answer the way the lesson call did: the
    # summary runs a few thousand tokens against a 16k floor, not tens of
    # thousands. See _thinking_param.
    return await _chat(
        messages, max_tokens=4096 if web_search else 2048,
        rungs=rungs, web_search=web_search, thinking=True, model=model,
    )


async def generate_lesson_fallback(
    topic: str,
    name: str,
    age_group: str,
    difficulty: str,
    dsl_prompt: str,
    age_guide: str,
    diff_guide: str,
    length_directive: str = "",
    rungs: str = "all",
    model: str | None = None,
    research: str = "",
    on_text: "Callable[[str | None], None] | None" = None,
    max_rate_wait: float | None = None,
) -> tuple[str, dict | None]:
    """Generate lesson JSON. Returns (raw JSON string, usage).

    `rungs="claude"` is the PRIMARY lesson path, not a fallback — Gemini runs only
    if it fails, and Groq ("openai") only after that.

    `research` is what the research stage produced, already trimmed by the caller.
    It is a PARAMETER rather than something this module fetches because the three
    rungs are interleaved across two files: Claude here, Gemini in
    lesson_generator, Groq back here. Pass it and every rung teaches from the same
    facts; omit it and the rung quietly teaches from the topic string alone — which
    is how a 150k-token grounded research run once got paid for and thrown away.

    Empty is legal and means exactly one thing: no research exists (search off, or
    every research provider failed). It must never mean "the caller forgot"."""
    if rungs == "claude":
        logger.info("[LESSON] Claude rung (%s)", model or ANTHROPIC_MODEL)
    else:
        logger.warning("[LESSON] falling through to chain: %s", _chain_for(rungs))
    personalization = (
        f"\n\nPERSONALIZATION:\n"
        f"- Address learner as {name} occasionally in narrations\n"
        f"- Adjust vocabulary for age group {age_group}, difficulty: {difficulty}\n"
        f"- Age group style: {age_guide}\n"
        f"- Difficulty style: {diff_guide}\n"
        f"- JSON output format must remain exactly as specified in the system prompt"
    )
    length_prefix = f"{length_directive}\n\n" if length_directive else ""
    # Byte-for-byte the block the Gemini rung sends (lesson_generator, rung 2), so
    # which provider answers changes the writer and nothing else about the ask.
    research_block = (
        "Use this research to create an accurate, up-to-date lesson:\n\n"
        f"---RESEARCH---\n{research.strip()}\n---END RESEARCH---\n\n"
        if research.strip() else ""
    )
    messages = [
        {"role": "system", "content": dsl_prompt},
        {"role": "user", "content": (
            f"{length_prefix}{research_block}"
            f"Create a visual whiteboard lesson about: {topic}{personalization}"
        )},
    ]
    # Thinking is OFF for this call (the _chat default) — see _thinking_param. The
    # lesson agent emits one long JSON document and nothing else; on Claude 5 the
    # adaptive-thinking default planned the whole lesson invisibly, spent all 16k
    # output tokens doing it, and returned no text at all.
    #
    # Ceiling, not a target: _fit_max_tokens trims it to whatever GROQ_TPM_BUDGET
    # leaves after the prompt (~5.1k on the 8000 TPM free tier with the v2 prompt) —
    # the research now sits in that prompt too, so the Groq rung's output room
    # shrinks by roughly the research's own token count. That rung is a last resort
    # and the trim is logged, so it costs a shorter lesson rather than a 413.
    # Real lessons use ~1.5-3k completion tokens plus a low reasoning budget, so this
    # does not truncate in practice. On 413 the caller halves it automatically.
    # `on_text` streams the Claude rung's answer to the loading screen; the other
    # rungs ignore it and simply report their stage.
    return await _chat(
        messages, max_tokens=7000, rungs=rungs, model=model, on_text=on_text, json_mode=True,
        max_rate_wait=max_rate_wait,
    )


async def generate_quizzes_fallback(
    prompt: str,
    quiz_system_prompt: str,
    model: str | None = None,
    rungs: str = "all",
    max_rate_wait: float | None = None,
) -> tuple[str, dict | None]:
    """Generate quiz JSON via the fallback chain. Returns (raw JSON string, usage)."""
    logger.info("[QUIZ] Using chain %s (rungs=%s) for quiz generation", _CHAIN, rungs)
    messages = [
        {"role": "system", "content": quiz_system_prompt},
        {"role": "user", "content": prompt},
    ]
    # 2500, not 4096: a quiz answer is ~800 tokens, and on Groq the reservation
    # (prompt + max_tokens) is checked against the same 8000 TPM the lesson call
    # just used, so a smaller ask waits less for the window to refill.
    return await _chat(
        messages, max_tokens=2500, model=model, rungs=rungs, json_mode=True,
        max_rate_wait=max_rate_wait,
    )
