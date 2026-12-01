"""Tiny UI layer. Uses `rich` when installed, falls back to plain print."""
from __future__ import annotations

try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.syntax import Syntax

    _console = Console()
    HAVE_RICH = True
except Exception:  # rich missing or broken
    _console = None
    HAVE_RICH = False


def info(text: str) -> None:
    if HAVE_RICH:
        _console.print(f"[dim]{text}[/dim]")
    else:
        print(text)


def warn(text: str) -> None:
    if HAVE_RICH:
        _console.print(f"[yellow]{text}[/yellow]")
    else:
        print(text)


def error(text: str) -> None:
    if HAVE_RICH:
        _console.print(f"[bold red]{text}[/bold red]", highlight=False)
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
        _console.print(Panel(content, title=title, title_align="left", border_style="cyan"))
    else:
        print(f"\n--- {title} ---")
        if body:
            print(body)


def ask(prompt: str) -> str:
    if HAVE_RICH:
        return _console.input(f"[bold green]{prompt}[/bold green] ")
    return input(prompt + " ")


class Spinner:
    """Context manager showing a status line while waiting for the model."""

    def __init__(self, text: str):
        self.text = text
        self._status = None

    def __enter__(self):
        if HAVE_RICH:
            self._status = _console.status(f"[dim]{self.text}[/dim]")
            self._status.__enter__()
        else:
            print(self.text + " ...")
        return self

    def __exit__(self, *exc):
        if self._status is not None:
            self._status.__exit__(*exc)
        return False
