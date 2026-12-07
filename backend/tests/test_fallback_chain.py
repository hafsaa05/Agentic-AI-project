"""Fallback provider chain: which rungs run, and what gets sent to them.

These cover the parts of backend/fallback_llm.py that are invisible until Gemini
is down — the path that is hardest to notice breaking and worst to discover in
production, because by then the primary provider is already failing.
"""

import importlib
import json

import anthropic

import pytest

import backend.config as config_mod
import backend.fallback_llm as fb


def _reload(monkeypatch, **env) -> object:
    """Re-import config + fallback_llm under a patched environment."""
    _silence_dotenv(monkeypatch)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    importlib.reload(config_mod)
    return importlib.reload(fb)


def _silence_dotenv(monkeypatch) -> None:
    """Stop the real .env from overwriting what a test just set.

    config.py loads it with override=True on purpose (a shell that exports
    ANTHROPIC_API_KEY must not beat the project's own key), which means a plain
    monkeypatch.setenv would be undone by the reload."""
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)


@pytest.fixture(autouse=True)
def _restore_modules():
    """Leave the real modules in place for every other test in the session."""
    yield
    importlib.reload(config_mod)
    importlib.reload(fb)


# ── which providers are in the chain ──────────────────────────────

def test_digitalocean_is_out_of_the_chain_by_default(monkeypatch):
    mod = _reload(monkeypatch, GROQ_API_KEY="gsk_test", DO_API_KEY="doo_test")
    assert [p[0] for p in mod._PROVIDERS] == ["GROQ"]


def test_digitalocean_returns_when_explicitly_enabled(monkeypatch):
    mod = _reload(
        monkeypatch,
        DO_FALLBACK_ENABLED="true", GROQ_API_KEY="gsk_test", DO_API_KEY="doo_test",
    )
    assert [p[0] for p in mod._PROVIDERS] == ["GROQ", "DO"]


def test_chain_label_lists_only_providers_that_have_a_key(monkeypatch):
    # A rung with no key is skipped at call time, so advertising it in the log
    # would point debugging at a provider that never ran.
    mod = _reload(
        monkeypatch,
        DO_FALLBACK_ENABLED="true", GROQ_API_KEY="gsk_test", DO_API_KEY="", ANTHROPIC_API_KEY="",
    )
    assert mod._CHAIN == "GROQ"


# ── Claude rung ────────────────────────────────────────────────────

def test_claude_leads_the_chain_when_configured(monkeypatch):
    mod = _reload(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test", GROQ_API_KEY="gsk_test")
    assert mod._CHAIN == "CLAUDE -> GROQ"
    assert mod._CLAUDE_CLIENT is not None


def test_claude_is_absent_from_the_chain_when_unconfigured(monkeypatch):
    mod = _reload(monkeypatch, ANTHROPIC_API_KEY="", GROQ_API_KEY="gsk_test")
    assert mod._CHAIN == "GROQ"
    assert mod._CLAUDE_CLIENT is None


def test_claude_is_not_a_providers_row(monkeypatch):
    # Claude goes through the anthropic SDK, not the OpenAI-compatible urllib path,
    # so it must never end up in _PROVIDERS — that loop would send it Groq/DO-shaped
    # requests (Bearer auth, /chat/completions) that Claude's API does not accept.
    mod = _reload(monkeypatch, ANTHROPIC_API_KEY="sk-ant-test", GROQ_API_KEY="gsk_test")
    assert "CLAUDE" not in [p[0] for p in mod._PROVIDERS]


# ── TPM budget trimming ───────────────────────────────────────────

def _msgs(chars: int) -> list[dict]:
    return [{"role": "user", "content": "x" * chars}]


def test_small_prompt_keeps_the_requested_budget():
    assert fb._fit_max_tokens(_msgs(400), 2048, 8000, "GROQ") == 2048


def test_large_prompt_shrinks_the_budget_to_fit():
    # Groq counts prompt + max_tokens against ONE per-minute allowance, so an
    # untrimmed request 413s even though the prompt alone fits comfortably.
    msgs = _msgs(10_000)  # ~2500 tokens
    fitted = fb._fit_max_tokens(msgs, 7000, 8000, "GROQ")
    assert fitted < 7000
    assert fb._estimate_tokens(msgs) + fitted <= 8000


def test_trimming_never_drops_below_the_floor():
    # Better to send a doomed request and let the 413 path halve it than to ask
    # for an output reservation too small to hold any answer.
    assert fb._fit_max_tokens(_msgs(60_000), 7000, 8000, "GROQ") == fb._MIN_MAX_TOKENS


def test_zero_budget_disables_trimming():
    assert fb._fit_max_tokens(_msgs(60_000), 7000, 0, "DO") == 7000


# ── request shaping ───────────────────────────────────────────────

class _FakeResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _capture(monkeypatch, payload: dict) -> dict:
    """Run _chat_sync against a stubbed endpoint; return the request body sent."""
    sent: dict = {}

    def fake_urlopen(req, timeout=None):
        sent.update(json.loads(req.data))
        return _FakeResponse(payload)

    monkeypatch.setattr(fb.urllib.request, "urlopen", fake_urlopen)
    return sent


_OK = {
    "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
}


def test_reasoning_effort_is_sent_to_reasoning_models(monkeypatch):
    sent = _capture(monkeypatch, _OK)
    fb._chat_sync("GROQ", "http://x", "k", "openai/gpt-oss-120b", _msgs(10), 100, 30)
    assert sent["reasoning_effort"] == config_mod.GROQ_REASONING_EFFORT


def test_reasoning_effort_is_withheld_from_models_that_reject_it(monkeypatch):
    # Non-reasoning OpenAI-compatible endpoints 400 on an unknown field.
    sent = _capture(monkeypatch, _OK)
    fb._chat_sync("DO", "http://x", "k", "llama3.3-70b-instruct", _msgs(10), 100, 30)
    assert "reasoning_effort" not in sent


def test_usage_records_the_model_that_actually_answered(monkeypatch):
    _capture(monkeypatch, _OK)
    _, usage = fb._chat_sync("GROQ", "http://x", "k", "openai/gpt-oss-120b", _msgs(10), 100, 30)
    assert usage["model"] == "openai/gpt-oss-120b"


# ── empty completions ─────────────────────────────────────────────

def test_reasoning_model_that_never_reaches_an_answer_raises(monkeypatch):
    # gpt-oss spends max_tokens on hidden reasoning first. Cut off mid-thought it
    # returns 200 with content="" — which must not travel on as a lesson.
    _capture(monkeypatch, {
        "choices": [{"message": {"content": "", "reasoning": "thinking..."}, "finish_reason": "length"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 100, "total_tokens": 110},
    })
    with pytest.raises(fb.EmptyCompletionError):
        fb._chat_sync("GROQ", "http://x", "k", "openai/gpt-oss-120b", _msgs(10), 100, 30)


def test_whitespace_only_completion_counts_as_empty(monkeypatch):
    _capture(monkeypatch, {
        "choices": [{"message": {"content": "   \n "}, "finish_reason": "stop"}],
        "usage": {},
    })
    with pytest.raises(fb.EmptyCompletionError):
        fb._chat_sync("GROQ", "http://x", "k", "openai/gpt-oss-120b", _msgs(10), 100, 30)


@pytest.mark.asyncio
async def test_empty_completion_fails_over_instead_of_escaping(monkeypatch):
    _capture(monkeypatch, {
        "choices": [{"message": {"content": ""}, "finish_reason": "length"}],
        "usage": {},
    })
    # No Claude rung here: this test is about the OpenAI-compatible path, and a
    # live _CLAUDE_CLIENT (the real .env key is loaded during tests) would answer
    # the call for real before Groq ever ran.
    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", None)
    monkeypatch.setattr(fb, "_PROVIDERS", [("GROQ", "http://x", "k", "openai/gpt-oss-120b", 0)])
    with pytest.raises(fb.EmptyCompletionError):
        await fb._chat(_msgs(10), max_tokens=100)


# ── rate-limit backoff ────────────────────────────────────────────

def test_wait_honors_a_hint_longer_than_the_old_20s_cap():
    # On an 8000 TPM budget Groq quotes ~27s when the lesson call lands right
    # after the research call. Capping under the quoted wait retries into the
    # same full window and burns an attempt for nothing.
    assert fb._retry_after_seconds("try again in 27.0975s", default=2.0) == pytest.approx(27.5975)


def test_wait_is_still_bounded():
    assert fb._retry_after_seconds("try again in 9999s", default=2.0) == fb._MAX_RATE_LIMIT_WAIT


def test_millisecond_hints_are_parsed():
    assert fb._retry_after_seconds("try again in 255ms", default=2.0) == pytest.approx(0.755)


# ── Gemini model selection is .env-driven ─────────────────────────

def test_every_gemini_stage_is_overridable_from_env(monkeypatch):
    # The point of these being env vars is that a model can be swapped mid-incident
    # without a code change or redeploy. If a default ever gets hardcoded past the
    # getenv, that escape hatch silently stops working.
    overrides = {
        "GEMINI_RESEARCH_MODEL": "gemini-3.7-flash",
        "GEMINI_LESSON_MODEL": "gemini-3.6-flash",
        "GEMINI_QUIZ_MODEL": "gemini-3.1-flash-lite",
        "GEMINI_RESEARCH_MODEL_DOWNGRADE": "gemini-2.5-flash-lite",
        "GEMINI_LESSON_MODEL_DOWNGRADE": "gemini-2.5-flash",
        "GEMINI_QUIZ_MODEL_DOWNGRADE": "gemini-2.5-flash-lite",
        "GEMINI_LESSON_THINKING": "medium",
    }
    _silence_dotenv(monkeypatch)
    for k, v in overrides.items():
        monkeypatch.setenv(k, v)
    importlib.reload(config_mod)
    for k, v in overrides.items():
        assert getattr(config_mod, k) == v, k


def test_defaults_avoid_the_underprovisioned_model():
    # 3.7-flash answered 1 of 3 keys when this was written, returning 504
    # DEADLINE_EXCEEDED after 25s on the other two. Defaulting to it makes a cold
    # request a coin flip. Flip this test when 3.7 has had time to scale.
    assert config_mod.GEMINI_RESEARCH_MODEL != "gemini-3.7-flash"
    assert config_mod.GEMINI_LESSON_MODEL != "gemini-3.7-flash"


def test_downgrade_is_a_different_model_than_the_primary():
    # A rung pointing at the model that just failed is not a fallback.
    pairs = [
        (config_mod.GEMINI_RESEARCH_MODEL, config_mod.GEMINI_RESEARCH_MODEL_DOWNGRADE),
        (config_mod.GEMINI_LESSON_MODEL, config_mod.GEMINI_LESSON_MODEL_DOWNGRADE),
        (config_mod.GEMINI_QUIZ_MODEL, config_mod.GEMINI_QUIZ_MODEL_DOWNGRADE),
    ]
    for primary, downgrade in pairs:
        assert downgrade and downgrade != primary, f"{primary} -> {downgrade}"


# ── Rung selection: Claude → Gemini → Groq ─────────────────────────────────
#
# Gemini sits BETWEEN two rungs of this module's chain, and it lives in
# lesson_generator, not here. That only works because `_chat` can be asked to run
# one end of the chain at a time — so a regression that makes `rungs` inert would
# put Groq ahead of Gemini with nothing else noticing.


@pytest.mark.asyncio
async def test_claude_rung_never_falls_through_to_groq(monkeypatch):
    """rungs="claude" must raise, not answer from Groq.

    Falling through here would skip Gemini entirely: the caller only tries Gemini
    when this raises, so a silent Groq answer would demote the better provider to
    never running at all."""
    called: list[str] = []

    async def _boom(*a, **k):
        called.append("claude")
        raise RuntimeError("claude down")

    def _groq(*a, **k):
        called.append("groq")
        return "from groq", {}

    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", object())
    monkeypatch.setattr(fb, "_chat_claude", _boom)
    monkeypatch.setattr(fb, "_chat_sync", _groq)
    monkeypatch.setattr(fb, "_PROVIDERS", [("GROQ", "u", "k", "m", 0)])

    with pytest.raises(RuntimeError):
        await fb._chat([{"role": "user", "content": "hi"}], rungs="claude")
    assert called == ["claude"]


@pytest.mark.asyncio
async def test_openai_rung_skips_claude_entirely(monkeypatch):
    """rungs="openai" is what runs AFTER Gemini, so Claude has already had its
    turn — trying it again would double-bill a provider that just failed."""
    called: list[str] = []

    async def _claude(*a, **k):
        called.append("claude")
        return "from claude", {}

    def _groq(*a, **k):
        called.append("groq")
        return "from groq", {}

    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", object())
    monkeypatch.setattr(fb, "_chat_claude", _claude)
    monkeypatch.setattr(fb, "_chat_sync", _groq)
    monkeypatch.setattr(fb, "_PROVIDERS", [("GROQ", "u", "k", "m", 0)])

    text, _ = await fb._chat([{"role": "user", "content": "hi"}], rungs="openai")
    assert text == "from groq"
    assert called == ["groq"]


@pytest.mark.asyncio
async def test_quiz_style_call_still_runs_the_whole_chain(monkeypatch):
    """The quiz stage keeps Gemini first and this module second, so its call has
    to walk Claude→Groq in one go exactly as before."""
    called: list[str] = []

    async def _claude(*a, **k):
        called.append("claude")
        raise RuntimeError("claude down")

    def _groq(*a, **k):
        called.append("groq")
        return "from groq", {}

    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", object())
    monkeypatch.setattr(fb, "_chat_claude", _claude)
    monkeypatch.setattr(fb, "_chat_sync", _groq)
    monkeypatch.setattr(fb, "_PROVIDERS", [("GROQ", "u", "k", "m", 0)])

    text, _ = await fb._chat([{"role": "user", "content": "hi"}])
    assert text == "from groq"
    assert called == ["claude", "groq"]


@pytest.mark.asyncio
async def test_research_asks_claude_for_web_search_but_the_lesson_does_not(monkeypatch):
    """Grounding is why Claude may lead: research searches, everything else does
    not. A lesson call that quietly turned search on would bill per search on
    every request for text the research stage already fetched."""
    seen: list[bool] = []

    async def _claude(messages, max_tokens, timeout, web_search=False, thinking=False, model=None):
        seen.append(web_search)
        return "ok", {}

    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", object())
    monkeypatch.setattr(fb, "_chat_claude", _claude)

    await fb.generate_research_fallback("photosynthesis", "13-15", "medium",
                                        rungs="claude", web_search=True)
    await fb.generate_lesson_fallback(
        topic="photosynthesis", name="Ayesha", age_group="13-15", difficulty="medium",
        dsl_prompt="sys", age_guide="", diff_guide="", rungs="claude",
    )
    assert seen == [True, False]


SEARCH_CAPABLE = {
    "claude-sonnet-5", "claude-opus-5", "claude-opus-4-8",
    "claude-opus-4-7", "claude-opus-4-6", "claude-sonnet-4-6",
    "claude-fable-5", "claude-mythos-5",
}


def test_web_search_tool_targets_a_model_that_supports_it():
    """The dynamic-filtering search tool needs Sonnet 4.6+ / Opus 4.6+. It is the
    PREMIUM id that has to clear that bar, not the everyday one: every searching
    request resolves to premium precisely so Haiku is never handed a tool it 400s
    on."""
    assert fb._WEB_SEARCH_TOOL_TYPE == "web_search_20260209"
    assert config_mod.ANTHROPIC_MODEL_PREMIUM in SEARCH_CAPABLE


# ── Which Claude a request gets ───────────────────────────────────────


@pytest.mark.parametrize("length", ["micro", "short", "detailed", "max"])
def test_searching_always_gets_the_premium_model(length):
    """Not a quality call — a hard requirement. Haiku 400s on the search tool, so
    a searching request on the cheap rung wastes the whole Claude leg."""
    assert fb.resolve_claude_model(length, web_search=True) == fb.ANTHROPIC_MODEL_PREMIUM


def test_max_length_gets_the_premium_model_without_searching():
    # max is the FIDELITY tier: more diagrams and deeper narration off the same
    # research, which is the work a bigger model does better.
    assert fb.resolve_claude_model("max", web_search=False) == fb.ANTHROPIC_MODEL_PREMIUM


@pytest.mark.parametrize("length", ["micro", "short", "detailed"])
def test_everything_else_stays_on_the_cheap_rung(length):
    assert fb.resolve_claude_model(length, web_search=False) == fb.ANTHROPIC_MODEL


def test_the_resolved_model_is_what_actually_gets_sent(monkeypatch):
    """The resolver is only worth anything if it reaches the request body."""
    client = _FakeClaude([_Resp("end_turn", searches=0, text="done")])
    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", client)
    fb._chat_claude_sync(
        [{"role": "user", "content": "hi"}], 100, 60, model="claude-sonnet-5",
    )
    assert client.calls[0]["model"] == "claude-sonnet-5"


# ── Per-provider timeout budgets ───────────────────────────────────────────
#
# Claude is paid and leads the chain; Groq and DO are free and interchangeable.
# Abandoning a slow Claude call throws away tokens already spent AND demotes the
# request to a weaker provider, so it waits longer than the free rungs do.


@pytest.mark.asyncio
async def test_claude_waits_longer_than_the_free_rungs(monkeypatch):
    seen: dict[str, int] = {}

    async def _claude(messages, max_tokens, timeout, web_search=False, thinking=False, model=None):
        seen["claude"] = timeout
        raise RuntimeError("down")

    def _groq(label, base_url, api_key, model, messages, tokens, timeout, json_mode=False):
        seen["groq"] = timeout
        return "ok", {}

    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", object())
    monkeypatch.setattr(fb, "_chat_claude", _claude)
    monkeypatch.setattr(fb, "_chat_sync", _groq)
    monkeypatch.setattr(fb, "_PROVIDERS", [("GROQ", "u", "k", "m", 0)])

    await fb._chat([{"role": "user", "content": "hi"}])
    assert seen["claude"] == fb._CLAUDE_TIMEOUT
    assert seen["groq"] == fb._DEFAULT_TIMEOUT
    assert seen["claude"] > seen["groq"]


@pytest.mark.asyncio
async def test_a_searching_claude_call_gets_the_bigger_budget(monkeypatch):
    """Six web searches put ~70k tokens in context and measured ~68s end to end,
    so the search path needs more room than a plain completion."""
    seen: list[int] = []

    async def _claude(messages, max_tokens, timeout, web_search=False, thinking=False, model=None):
        seen.append(timeout)
        return "ok", {}

    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", object())
    monkeypatch.setattr(fb, "_chat_claude", _claude)

    await fb._chat([{"role": "user", "content": "hi"}], rungs="claude", web_search=True)
    await fb._chat([{"role": "user", "content": "hi"}], rungs="claude")
    assert seen == [fb._CLAUDE_SEARCH_TIMEOUT, fb._CLAUDE_TIMEOUT]
    assert fb._CLAUDE_SEARCH_TIMEOUT > fb._CLAUDE_TIMEOUT


@pytest.mark.asyncio
async def test_a_claude_timeout_is_not_retried(monkeypatch):
    """The budget is already generous, so three attempts would stall one request
    for twelve minutes re-running something that just proved too slow."""
    attempts = 0

    def _slow(*a, **k):
        nonlocal attempts
        attempts += 1
        raise anthropic.APITimeoutError(request=None)

    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", object())
    monkeypatch.setattr(fb, "_chat_claude_sync", _slow)

    with pytest.raises(anthropic.APITimeoutError):
        await fb._chat_claude([{"role": "user", "content": "hi"}], 100, 240)
    assert attempts == 1


# ── .env beats an exported shell variable ─────────────────────────────────


def test_dotenv_overrides_the_ambient_environment(monkeypatch):
    """config.py must load .env with override=True.

    Without it, a developer tool that exports ANTHROPIC_API_KEY into the shell
    (the Claude Code CLI and its VS Code extension both do) silently replaces the
    project's key for any backend started from that terminal. Anthropic answers
    "401 API key is invalid", the chain falls through to Gemini, and the admin
    panel reports a Claude spend of zero as though Claude was never chosen."""
    seen: dict = {}

    def _fake_load_dotenv(*args, **kwargs):
        seen.update(kwargs)
        return False

    monkeypatch.setattr("dotenv.load_dotenv", _fake_load_dotenv)
    importlib.reload(config_mod)
    assert seen.get("override") is True


# ── Web-search budget spans the whole turn, resumes included ───────────────


class _Block:
    def __init__(self, type_: str, text: str = ""):
        self.type = type_
        self.text = text


class _Usage:
    input_tokens = 10
    output_tokens = 5


class _Resp:
    def __init__(self, stop_reason: str, searches: int, text: str = ""):
        self.stop_reason = stop_reason
        self.content = [_Block("server_tool_use") for _ in range(searches)]
        if text:
            self.content.append(_Block("text", text))
        self.usage = _Usage()


class _FakeClaude:
    """Records the tool spec of every leg and pauses until told to stop."""

    def __init__(self, script: list):
        self.script = script
        self.calls: list[dict] = []
        self.messages = self

    def with_options(self, **kw):
        self.options = kw
        return self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.script[min(len(self.calls) - 1, len(self.script) - 1)]


def _run_search_turn(monkeypatch, script):
    client = _FakeClaude(script)
    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", client)
    text, usage = fb._chat_claude_sync([{"role": "user", "content": "hi"}], 100, 240, web_search=True)
    return client, text, usage


def test_search_budget_is_spent_down_across_resumes(monkeypatch):
    # max_uses is enforced per REQUEST, so re-sending the same tool on every
    # pause_turn hands the model a fresh allowance each leg — 6 uses became 11
    # real searches and a 412s research call.
    client, text, _ = _run_search_turn(monkeypatch, [
        _Resp("pause_turn", searches=4),
        _Resp("end_turn", searches=1, text="done"),
    ])
    assert [c["tools"][0]["max_uses"] for c in client.calls] == [fb._WEB_SEARCH_MAX_USES, 2]
    assert text == "done"


def test_the_tool_is_dropped_once_the_budget_is_gone(monkeypatch):
    # Sending max_uses=0 would leave the model asking and collecting "exceeded"
    # results, and every extra leg re-sends the whole search transcript as input.
    client, _, _ = _run_search_turn(monkeypatch, [
        _Resp("pause_turn", searches=fb._WEB_SEARCH_MAX_USES),
        _Resp("end_turn", searches=0, text="done"),
    ])
    assert "tools" in client.calls[0]
    assert "tools" not in client.calls[1]


def test_the_timeout_is_a_budget_for_the_whole_turn(monkeypatch):
    # Per-leg timeouts let a searching call run _MAX_PAUSE_RESUMES x 240s while a
    # learner watches a spinner that promises 45 seconds.
    # deadline, then one reading per leg: start, +100s, +260s (over budget).
    clock = iter([0.0, 0.0, 100.0, 260.0])
    monkeypatch.setattr(fb.time, "monotonic", lambda: next(clock))
    client, text, _ = _run_search_turn(monkeypatch, [
        _Resp("pause_turn", searches=1, text="partial "),
        _Resp("pause_turn", searches=1, text="more"),
        _Resp("end_turn", searches=1, text="never reached"),
    ])
    # Third leg is refused: the 240s budget is already spent at t=260.
    assert len(client.calls) == 2
    assert [round(c) for c in (client.options["timeout"],)] == [140]
    assert text == "partial more"


@pytest.mark.asyncio
async def test_claude_is_not_held_to_groqs_output_ceiling(monkeypatch):
    """max_tokens=7000 is sized for Groq's TPM allowance, which Claude does not
    share. Held to it, Claude's denser lesson JSON was cut mid-string and the
    request died at validation with a 422 after the tokens were already paid."""
    seen: list[int] = []

    async def _claude(messages, max_tokens, timeout, web_search=False, thinking=False, model=None):
        seen.append(max_tokens)
        return "ok", {}

    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", object())
    monkeypatch.setattr(fb, "_chat_claude", _claude)

    await fb._chat([{"role": "user", "content": "hi"}], max_tokens=7000, rungs="claude")
    await fb._chat([{"role": "user", "content": "hi"}], max_tokens=40_000, rungs="claude")
    assert seen == [fb._CLAUDE_MIN_MAX_TOKENS, 40_000]  # a floor, never a cap


# ── Thinking is off for the JSON calls, on for research ─────────────────


def _thinking_of(monkeypatch, **kw):
    """Run one Claude turn and return the `thinking` kwarg it sent, if any."""
    client = _FakeClaude([_Resp("end_turn", searches=0, text="done")])
    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", client)
    fb._chat_claude_sync([{"role": "user", "content": "hi"}], 100, 60, **kw)
    return client.calls[0].get("thinking")


def test_thinking_is_disabled_by_default(monkeypatch):
    """The trap this guards: every Claude 5 model runs ADAPTIVE thinking when
    `thinking` is omitted, bills it against max_tokens, and returns it as blocks
    this module never reads. A lesson call spent all 16k output tokens that way
    and came back with no text at all."""
    assert _thinking_of(monkeypatch) == {"type": "disabled"}


def test_research_keeps_thinking_on(monkeypatch):
    # Omitted, not {"type": "adaptive"}: the right on-value differs per model
    # family, and every family's own default is already the mode we want.
    assert _thinking_of(monkeypatch, thinking=True) is None


def test_the_parameter_is_omitted_on_models_that_reject_disabling(monkeypatch):
    # Fable/Mythos 400 on thinking={"type":"disabled"} — there is no off switch,
    # so sending one would fail every lesson call instead of just the odd one.
    monkeypatch.setattr(fb, "ANTHROPIC_MODEL", "claude-fable-5")
    assert _thinking_of(monkeypatch) is None


def test_empty_completion_names_thinking_as_the_cause(monkeypatch):
    """An empty answer and a starved one need opposite fixes, so the error says
    which happened."""
    client = _FakeClaude([_Resp("max_tokens", searches=0)])
    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", client)
    monkeypatch.setattr(fb, "ANTHROPIC_MODEL", "claude-fable-5")  # thinking on
    with pytest.raises(fb.EmptyCompletionError) as excinfo:
        fb._chat_claude_sync([{"role": "user", "content": "hi"}], 100, 60)
    assert "thinking ON" in str(excinfo.value)


# ── Research reaches the rung that writes the lesson ──────────────────────


async def _lesson_user_turn(monkeypatch, **kw) -> str:
    """Run the Claude lesson rung against a fake client; return its user turn."""
    client = _FakeClaude([_Resp("end_turn", searches=0, text="{}")])
    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", client)
    await fb.generate_lesson_fallback(
        topic="The heart", name="Ali", age_group="18-25", difficulty="advanced",
        dsl_prompt="SYSTEM", age_guide="", diff_guide="", rungs="claude", **kw,
    )
    turns = client.calls[0]["messages"]
    return next(m["content"] for m in turns if m["role"] == "user")


@pytest.mark.asyncio
async def test_the_claude_rung_is_given_the_research(monkeypatch):
    """The bug this pins: the Claude rung is the PRIMARY lesson path, but it was
    called without the research and wrote from the topic string alone. A grounded
    run cost ~150k tokens and reached the model only if Claude failed first."""
    turn = await _lesson_user_turn(monkeypatch, research="The heart has four chambers.")
    assert "---RESEARCH---" in turn
    assert "The heart has four chambers." in turn


@pytest.mark.asyncio
async def test_no_research_means_no_empty_research_block(monkeypatch):
    # Search off, or every research provider down. Sending empty delimiters would
    # tell the model research exists and that it says nothing.
    turn = await _lesson_user_turn(monkeypatch, research="")
    assert "RESEARCH" not in turn


# ── Streaming the lesson to the loading screen ────────────────────────────


class _FakeStream:
    def __init__(self, response, chunks: list[str]):
        self._response = response
        self.text_stream = iter(chunks)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self._response


class _FakeStreamingClaude(_FakeClaude):
    def stream(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeStream(self.script[0], ["{\"ti", "tle\": \"Rain\"}"])


def test_on_text_streams_deltas_and_still_returns_the_whole_answer(monkeypatch):
    client = _FakeStreamingClaude([_Resp("end_turn", 0, text='{"title": "Rain"}')])
    monkeypatch.setattr(fb, "_CLAUDE_CLIENT", client)
    seen: list = []

    text, _ = fb._chat_claude_sync([{"role": "user", "content": "hi"}], 100, 60, on_text=seen.append)

    assert seen == [None, "{\"ti", "tle\": \"Rain\"}"]
    assert text == '{"title": "Rain"}'
