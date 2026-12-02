"""Command line entry point:  python -m freecoder [options] [prompt]"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__, ui
from .models import LLM, NoModelsError, load_candidates, load_env

HELP = """Commands:
  /plan       read-only mode: investigate and make a plan, no edits
  /build      normal mode (can edit files and run commands, with your approval)
  /fullaccess toggle full access (no prompts; destructive commands still ask)
  /permissions  show remembered permissions; '/permissions clear' forgets them
  /retry      retry the last request after an error
  /compact    summarize the conversation to free up context
  /clear      start a fresh conversation
  /init       create or update AGENTS.md for this project
  /models     show the fallback chain
  /help       show this help
  /exit       quit
Tip: Ctrl+C interrupts the current task."""


def short_error(e: Exception) -> str:
    text = str(e).strip().replace("\n", " ")
    return f"{type(e).__name__}: {text[:500]}"


def handle(agent, text: str) -> bool:
    """Process one line of input. Returns False to quit."""
    from .agent import INIT_PROMPT

    if text.startswith("/"):
        cmd = text.split()[0].lower()
        if cmd in ("/exit", "/quit", "/q"):
            return False
        elif cmd == "/help":
            ui.info(HELP)
        elif cmd == "/plan":
            agent.mode = "plan"
            ui.info("PLAN mode: read-only.")
        elif cmd == "/build":
            agent.mode = "build"
            ui.info("BUILD mode.")
        elif cmd in ("/fullaccess", "/yes"):
            agent.auto_approve = not agent.auto_approve
            ui.warn("Full access ON: edits and commands run without asking (destructive commands still ask)."
                    if agent.auto_approve else "Full access OFF.")
        elif cmd == "/permissions":
            if text.split()[1:2] == ["clear"]:
                agent.permissions.clear()
                agent.session_allow.clear()
                ui.info("All remembered permissions cleared.")
            else:
                ui.info("Full access: " + ("ON" if agent.auto_approve else "OFF"))
                ui.info("This session: " + (", ".join(sorted(agent.session_allow)) or "(none)"))
                ui.info("This project: " + (", ".join(sorted(agent.permissions.allow)) or "(none)"))
        elif cmd == "/clear":
            agent.clear()
            ui.info("Conversation cleared.")
        elif cmd == "/models":
            for i, m in enumerate(agent.llm.describe()):
                ui.info(f"{'primary ' if i == 0 else f'fallback {i}'}: {m}")
        elif cmd == "/compact":
            try:
                agent.compact()
            except Exception as e:  # noqa: BLE001
                ui.error(short_error(e))
        elif cmd == "/retry":
            if agent.can_retry():
                run_safely(agent, None)
            else:
                ui.info("Nothing to retry.")
        elif cmd == "/init":
            agent.mode = "build"
            run_safely(agent, INIT_PROMPT)
        else:
            ui.info("Unknown command. Type /help.")
        return True
    run_safely(agent, text)
    return True


def run_safely(agent, text: str | None) -> bool:
    try:
        agent.run_turn(text)
        return True
    except KeyboardInterrupt:
        ui.warn("\nInterrupted.")
        return False
    except Exception as e:  # noqa: BLE001
        ui.error(f"Request failed on every model: {short_error(e)}")
        ui.info("Check your keys / model ids (see README). Type /retry to try again.")
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="freecoder", description="Free multi-model coding agent")
    ap.add_argument("prompt", nargs="*", help="run one task and exit (omit for interactive mode)")
    ap.add_argument("-C", "--dir", default=".", help="project folder (default: current folder)")
    ap.add_argument("--yes", "--full-access", dest="yes", action="store_true",
                    help="full access: no approval prompts (destructive commands still ask)")
    ap.add_argument("--version", action="version", version=f"freecoder {__version__}")
    args = ap.parse_args(argv)

    os.environ.setdefault("PYTHONUTF8", "1")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    placeholders = load_env()
    for key in placeholders:
        ui.warn(f"{key} in your .env still has a placeholder value. Paste your real key.")

    root = Path(args.dir).resolve()
    if not root.is_dir():
        ui.error(f"Not a folder: {root}")
        return 2

    try:
        with ui.Spinner("loading model router (first start can take a while)"):
            llm = LLM()
    except NoModelsError as e:
        ui.error(str(e))
        return 1

    for candidate in load_candidates():
        if not os.environ.get(candidate["key_env"], "").strip():
            ui.warn(f"Skipping {candidate['model']}: {candidate['key_env']} is not configured.")

    from .agent import Agent

    agent = Agent(llm, root, auto_approve=args.yes)
    ui.info(f"free-coder {__version__}  |  project: {root}")
    ui.info("models: " + " > ".join(m.split("/", 1)[0] + ":" + m.split("/")[-1] for m in llm.describe()))

    if args.prompt:
        return 0 if run_safely(agent, " ".join(args.prompt)) else 1

    ui.info("Type a task, or /help. Ctrl+C interrupts, /exit quits.\n")
    while True:
        try:
            line = ui.ask(f"[{agent.mode}] >").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if not handle(agent, line):
            return 0


if __name__ == "__main__":
    sys.exit(main())
