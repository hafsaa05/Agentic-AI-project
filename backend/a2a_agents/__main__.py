"""Run Sir Jee's A2A agents.

    python -m backend.a2a_agents all          # research, lesson and narration, one process each
    python -m backend.a2a_agents research     # just one
    python -m backend.a2a_agents cards        # print each running agent's card summary

Each agent listens on the port in its URL (A2A_RESEARCH_URL, A2A_LESSON_URL,
A2A_NARRATION_URL; 8101, 8102 and 8103 by default) on 127.0.0.1, or on --host.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import signal
import subprocess
import sys
import time

AGENTS = {
    "research": ("backend.a2a_agents.research_agent", "A2A_RESEARCH_URL"),
    "lesson": ("backend.a2a_agents.lesson_agent", "A2A_LESSON_URL"),
    "narration": ("backend.a2a_agents.narration_agent", "A2A_NARRATION_URL"),
}


def _url(name: str) -> str:
    from backend import config

    return getattr(config, AGENTS[name][1])


def serve_one(name: str, host: str) -> None:
    import logging

    import uvicorn

    # Same format as the website's log. The research and lesson agents also get
    # this from lesson_generator; the narration agent would otherwise log nothing.
    logging.basicConfig(level=logging.INFO, format=f"%(asctime)s [{name}] [%(name)s] %(levelname)s: %(message)s")

    from backend import config
    from backend.a2a_agents.runtime import port_of

    if host not in ("127.0.0.1", "localhost", "::1") and not config.A2A_TOKEN:
        logging.getLogger(__name__).warning(
            "[A2A] %s listens on %s without A2A_TOKEN: the website on another host cannot call it "
            "(only loopback callers are trusted). Set the same A2A_TOKEN on the website and the agents.",
            name, host,
        )
    module = importlib.import_module(AGENTS[name][0])
    uvicorn.run(module.create_app(), host=host, port=port_of(_url(name)), log_level="info")


def serve_all(host: str) -> int:
    procs = {
        name: subprocess.Popen([sys.executable, "-m", "backend.a2a_agents", name, "--host", host])
        for name in AGENTS
    }
    print(f"[a2a] started {', '.join(f'{n} (pid {p.pid}) at {_url(n)}' for n, p in procs.items())}", flush=True)

    def stop(*_: object) -> None:
        for p in procs.values():
            if p.poll() is None:
                p.terminate()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        while procs:
            for name, p in list(procs.items()):
                code = p.poll()
                if code is not None:
                    print(f"[a2a] {name} agent exited with code {code}", flush=True)
                    del procs[name]
                    stop()
            time.sleep(0.5)
    finally:
        stop()
    return 0


async def show_cards() -> int:
    from backend.a2a_agents.protocol import fetch_card

    ok = True
    for name in AGENTS:
        try:
            card = await fetch_card(_url(name))
            skills = ", ".join(s["id"] for s in card.get("skills", []))
            print(f"{name:10} UP    {card['name']} v{card.get('version')}  skills: {skills}")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"{name:10} DOWN  {_url(name)}  ({type(e).__name__})")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.a2a_agents", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("agent", choices=[*AGENTS, "all", "cards"])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--json", action="store_true", help="with `cards`: print the full cards")
    args = parser.parse_args(argv)
    if args.agent == "all":
        return serve_all(args.host)
    if args.agent == "cards":
        if args.json:
            from backend.a2a_agents.protocol import fetch_card

            async def dump() -> int:
                # One JSON document (name -> card, or null when down), so it can be piped to jq.
                cards: dict[str, object] = {}
                for name in AGENTS:
                    try:
                        cards[name] = await fetch_card(_url(name))
                    except Exception:  # noqa: BLE001 - a down agent is reported as null
                        cards[name] = None
                print(json.dumps(cards, indent=2))
                return 0 if all(cards.values()) else 1
            return asyncio.run(dump())
        return asyncio.run(show_cards())
    serve_one(args.agent, args.host)
    return 0


if __name__ == "__main__":
    sys.exit(main())
