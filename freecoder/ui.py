"""Tiny UI layer. Uses `rich` when installed, falls back to plain print."""
from __future__ import annotations

import os
import sys

try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.syntax import Syntax
    from rich.text import Text

    _console = Console()
    HAVE_RICH = True
except Exception:  # rich missing or broken
    _console = None
    HAVE_RICH = False


def info(text: str) -> None:
    if HAVE_RICH:
        _console.print(Text(text, style="dim"))
    else:
        print(text)


def warn(text: str) -> None:
    if HAVE_RICH:
        _console.print(Text(text, style="yellow"))
    else:
        print(text)


def error(text: str) -> None:
    if HAVE_RICH:
        _console.print(Text(text, style="bold red"))
    else:
        print(text)


def assistant(text: str) -> None:
    if not text.strip():
        return
    if HAVE_RICH:
        _console.print(Markdown(text))
    else:
        print(text)


def tool_call(title: str, body: str = "", lang: str = "text") -> None:
    if HAVE_RICH:
        content = Syntax(body, lang, word_wrap=True) if body else ""
        _console.print(Panel(content, title=Text(title), title_align="left", border_style="cyan"))
    else:
        print(f"\n--- {title} ---")
        if body:
            print(body)


def ask(prompt: str) -> str:
    """Read a line. The prompt is plain text (no markup), so brackets are safe."""
    if HAVE_RICH:
        return _console.input(Text(prompt + " ", style="bold green"))
    return input(prompt + " ")


# ----------------------------------------------------------------------------
# Selection menu (arrow keys on Windows, numbered prompt elsewhere)
# ----------------------------------------------------------------------------
def choose(title: str, options: list[str], default: int = 0, cancel: int | None = None) -> int:
    """Show a menu and return the chosen index.

    Keys: Up/Down (or k/j) move, Enter selects, 1-9 selects directly, Esc cancels.
    `cancel` is the index returned for Esc / Ctrl+D (defaults to the last option).
    """
    cancel = len(options) - 1 if cancel is None else cancel
    if HAVE_RICH:
        _console.print(Text(title, style="bold"))
    else:
        print(title)
    if sys.platform == "win32" and sys.stdin.isatty() and sys.stdout.isatty():
        try:
            return _choose_keys(options, default, cancel)
        except ImportError:
            pass
    return _choose_numbered(options, default, cancel)


def _choose_numbered(options: list[str], default: int, cancel: int) -> int:
    for i, o in enumerate(options, 1):
        print(f"  {i}. {o}")
    while True:
        try:
            raw = input(f"Choose 1-{len(options)} [{default + 1}]: ").strip()
        except EOFError:
            return cancel
        if not raw:
            return default
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw) - 1


def _choose_keys(options: list[str], default: int, cancel: int) -> int:
    import msvcrt  # Windows only

    os.system("")  # turn on ANSI escape handling in the Windows console
    out = sys.stdout
    n = len(options)
    idx = default

    def draw(first: bool) -> None:
        if not first:
            out.write(f"\x1b[{n}A")
        for i, o in enumerate(options):
            line = f"\x1b[1;36m> {i + 1}. {o}\x1b[0m" if i == idx else f"  {i + 1}. {o}"
            out.write(f"\x1b[2K\r{line}\n")
        out.flush()

    out.write("\x1b[?25l")  # hide cursor
    draw(True)
    try:
        while True:
            ch = msvcrt.getwch()
            if ch in ("\r", "\n"):
                break
            if ch == "\x03":
                raise KeyboardInterrupt
            if ch == "\x1b":
                idx = cancel
                break
            if ch in ("\x00", "\xe0"):          # arrow keys come as a 2-key sequence
                k = msvcrt.getwch()
                if k == "H":
                    idx = (idx - 1) % n
                elif k == "P":
                    idx = (idx + 1) % n
                draw(False)
            elif ch in "kK":
                idx = (idx - 1) % n
                draw(False)
            elif ch in "jJ":
                idx = (idx + 1) % n
                draw(False)
            elif ch.isdigit() and 1 <= int(ch) <= n:
                idx = int(ch) - 1
                break
    finally:
        out.write(f"\x1b[{n}A\x1b[J\x1b[?25h")   # erase menu, show cursor
        out.flush()
    info(f"> {options[idx]}")
    return idx


class Spinner:
    """Context manager showing a status line while waiting for the model."""

    def __init__(self, text: str):
        self.text = text
        self._status = None

    def __enter__(self):
        if HAVE_RICH:
            self._status = _console.status(Text(self.text, style="dim"))
            self._status.__enter__()
        else:
            print(self.text + " ...")
        return self

    def __exit__(self, *exc):
        if self._status is not None:
            self._status.__exit__(*exc)
        return False
