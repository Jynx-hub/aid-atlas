"""Local chat CLI: talk to Aid Atlas without uAgents or Agentverse.

  python -m aid_atlas.cli                 interactive chat
  python -m aid_atlas.cli --demo          scripted demo conversation
  python -m aid_atlas.cli --ask "..."     one question, then exit
  python -m aid_atlas.cli --warm TX       fetch + cache live OpenFEMA data for a state
  python -m aid_atlas.cli --usage         usage counts recorded by the agent (no message content)
"""

from __future__ import annotations

import argparse
import sys

from .config import Settings
from .engine import AidAtlas
from .usage import UsageCounter

DEMO_SCRIPT = [
    "How much FEMA aid has Travis County TX received since 2005, and how does it compare per person vs Texas?",
    "compare Harris",
    "just Winter Storm Uri",
]


def run_demo(engine: AidAtlas, sender: str = "demo-user") -> None:
    bold, plain = ("\033[1m", "\033[0m") if sys.stdout.isatty() else ("", "")
    for line in DEMO_SCRIPT:
        print(f"\n{bold}you>{plain} {line}\n")
        print(engine.respond(sender, line))
        print("\n" + "-" * 78)


def run_repl(engine: AidAtlas, sender: str) -> None:
    print("Aid Atlas local chat. Type 'help', or 'quit' to exit.")
    while True:
        try:
            line = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if line.lower() in {"quit", "exit", ":q"}:
            return
        if line:
            print("\n" + engine.respond(sender, line))


def warm(engine: AidAtlas, state: str) -> None:
    print(f"Fetching OpenFEMA datasets for {state.upper()} (first run can take a few minutes)...")
    data = engine.repo.load_state(state, wait=True)
    for key, prov in data.provenance.items():
        print(f"  {key}: {prov.label()}" + (f" [{prov.note}]" if prov.note else ""))
    print(f"  {len(data.declarations)} declaration rows, {len(data.records)} aid records")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aid-atlas", description="Chat with the Aid Atlas FEMA aid analyst locally.")
    ap.add_argument("--demo", action="store_true", help="run the scripted demo conversation")
    ap.add_argument("--ask", metavar="QUESTION", help="ask one question and exit")
    ap.add_argument("--warm", metavar="STATE", help="fetch and cache live OpenFEMA data for a state, e.g. TX")
    ap.add_argument("--usage", action="store_true", help="print the agent's usage counts (no message content)")
    ap.add_argument("--sender", default="local-user", help="conversation id (memory is per sender)")
    args = ap.parse_args(argv)

    settings = Settings.from_env()
    if args.usage:
        print(UsageCounter(settings.state_dir / "usage.json").report())
        return 0
    engine = AidAtlas.from_settings(settings)
    mode = "OFFLINE (local cache, then bundled sample)" if settings.offline else "online (live OpenFEMA, cached)"
    print(f"[aid-atlas] data mode: {mode}", file=sys.stderr)

    if args.warm:
        warm(engine, args.warm)
    elif args.demo:
        run_demo(engine)
    elif args.ask:
        print(engine.respond(args.sender, args.ask))
    else:
        run_repl(engine, args.sender)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
