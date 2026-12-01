"""Remembered permissions (per project) and detection of destructive commands.

Rules are small strings:  "edit"  (write_file/edit_file)  and  "run:<command>"
such as "run:python" or "run:git status". They are saved in
<project>/.freecoder/permissions.json (ignored by git, protected from the agent's file tools).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

# Commands starting with these need two words to be meaningful ("git status", "npm test").
TWO_WORD = {"git", "npm", "npx", "pnpm", "yarn", "pip", "uv", "cargo", "docker", "dotnet", "go", "gh", "kubectl"}

# Anything with shell chaining/redirection can't be remembered: it must be allowed one at a time.
_COMPOUND = re.compile(r"(&&|\|\||[;|&<>`]|\$\()")

_DANGEROUS = [re.compile(p, re.IGNORECASE) for p in (
    r"\brm\s+(-\w*[rf]|--recursive|--force)",
    r"\b(del|erase)\b.*(/s|/q|/f)",
    r"\b(rmdir|rd)\b.*/s",
    r"remove-item.*-(recurse|force)",
    r"\bformat\b\s+[a-z]:",
    r"git\s+reset\s+--hard",
    r"git\s+clean\b",
    r"git\s+push\b.*(--force|-f\b)",
    r"\bshutdown\b|\brestart-computer\b",
    r"\bmkfs\b|\bdd\s+if=",
    r"(curl|wget|iwr|invoke-webrequest).*\|\s*(sh|bash|iex|invoke-expression)",
    r"\binvoke-expression\b|\biex\b",
    r"\breg(\.exe)?\s+(delete|add|import)",
    r"\bnetsh\b|\bschtasks\b|\bsc(\.exe)?\s+(delete|config)",
    r"-(enc|encodedcommand)\b",
    r"\bchmod\s+-r\b|\bchown\s+-r\b",
)]


def is_dangerous(command: str) -> bool:
    return any(rx.search(command) for rx in _DANGEROUS)


def key_for(name: str, args: dict) -> str | None:
    """Permission rule an action would fall under, or None if it can only be allowed once."""
    if name in ("write_file", "edit_file"):
        return "edit"
    if name == "run_command":
        cmd = (args.get("command") or "").strip()
        if not cmd or _COMPOUND.search(cmd):
            return None
        words = cmd.split()
        first = re.split(r"[\\/]", words[0].strip("\"'"))[-1].lower()
        if first.endswith(".exe"):
            first = first[:-4]
        if first in TWO_WORD and len(words) > 1:
            return f"run:{first} {words[1].lower()}"
        return f"run:{first}"
    return None


def describe(key: str) -> str:
    if key == "edit":
        return "file edits"
    return f"'{key[4:]}' commands"[:40]


class Permissions:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.path = self.root / ".freecoder" / "permissions.json"
        self.allow: set[str] = set()
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.allow = {str(x) for x in data.get("allow", [])}
        except (OSError, ValueError, AttributeError):
            self.allow = set()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"allow": sorted(self.allow)}, indent=2), encoding="utf-8")

    def is_allowed(self, key: str) -> bool:
        return key in self.allow

    def add(self, key: str) -> None:
        self.allow.add(key)
        self.save()

    def clear(self) -> None:
        self.allow.clear()
        self.save()
