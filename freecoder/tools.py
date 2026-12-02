"""File and shell tools the agent can call. All paths are confined to the project root."""
from __future__ import annotations

import difflib
import fnmatch
import re
import subprocess
from pathlib import Path

MAX_OUTPUT = 10_000
SKIP_DIRS = {".freecoder", ".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".idea", ".vscode"}

READ_ONLY_TOOLS = {"list_dir", "read_file", "grep"}
WRITE_TOOLS = {"write_file", "edit_file", "run_command"}


class ToolError(Exception):
    """Raised for problems the model should see and correct (bad path, no match, ...)."""


def truncate(text: str, limit: int = MAX_OUTPUT) -> str:
    limit = max(0, int(limit))
    if len(text) <= limit:
        return text
    if limit == 0:
        return ""
    marker = "\n... output truncated ...\n"
    if len(marker) >= limit:
        return marker[:limit]
    available = limit - len(marker)
    left = (available + 1) // 2
    right = available - left
    return text[:left] + marker + (text[-right:] if right else "")


def _schema(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOL_SCHEMAS = [
    _schema("list_dir", "List files and folders in a directory.",
            {"path": {"type": "string", "description": "Directory, relative to project root. Default '.'"}}, []),
    _schema("read_file", "Read a UTF-8 text file as numbered lines. Use start_line and end_line to page through large files.",
            {"path": {"type": "string"},
             "start_line": {"type": "integer", "description": "1-based first line (optional)"},
             "end_line": {"type": "integer", "description": "1-based last line (optional)"}},
            ["path"]),
    _schema("grep", "Search files for a regular expression. Returns file:line: text.",
            {"pattern": {"type": "string"},
             "path": {"type": "string", "description": "Directory or file. Default '.'"},
             "glob": {"type": "string", "description": "Filename filter such as '*.py' (optional)"},
             "ignore_case": {"type": "boolean"}},
            ["pattern"]),
    _schema("write_file", "Create or completely overwrite a file with the given content.",
            {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    _schema("edit_file", "Replace one exact occurrence of old_string with new_string in a file. "
            "old_string must match exactly once; include surrounding lines to make it unique.",
            {"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}},
            ["path", "old_string", "new_string"]),
    _schema("run_command", "Run a shell command in the project root and return its output.",
            {"command": {"type": "string"},
             "timeout": {"type": "integer", "description": "Seconds, default 60"}},
            ["command"]),
]


def schemas_for(mode: str) -> list[dict]:
    """In plan mode only read-only tools are offered."""
    if mode == "plan":
        return [s for s in TOOL_SCHEMAS if s["function"]["name"] in READ_ONLY_TOOLS]
    return TOOL_SCHEMAS


class Tools:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    # ---- helpers -------------------------------------------------------
    def resolve(self, p: str) -> Path:
        path = (self.root / (p or ".")).resolve()
        try:
            path.relative_to(self.root)
        except ValueError:
            raise ToolError(f"Path is outside the project folder: {p}")
        return path

    def _check_writable(self, path: Path) -> None:
        parts = path.relative_to(self.root).parts
        if parts and parts[0] == ".freecoder":
            raise ToolError("The .freecoder folder holds permission settings and cannot be modified by the agent.")

    def rel(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.root))
        except ValueError:
            return str(path)

    @staticmethod
    def _is_binary(path: Path) -> bool:
        try:
            with open(path, "rb") as f:
                return b"\0" in f.read(4096)
        except OSError:
            return True

    def _read_text(self, path: Path) -> tuple[str, bool]:
        """Return (text with LF newlines, original_had_crlf)."""
        if not path.exists():
            raise ToolError(f"File not found: {self.rel(path)}")
        if path.is_dir():
            raise ToolError(f"{self.rel(path)} is a directory")
        if self._is_binary(path):
            raise ToolError(f"{self.rel(path)} looks like a binary file")
        try:
            raw = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as e:
            raise ToolError(f"{self.rel(path)} is not valid UTF-8 text; refusing to read or rewrite it as text.") from e
        crlf = "\r\n" in raw
        return raw.replace("\r\n", "\n"), crlf

    @staticmethod
    def _write_text(path: Path, text: str, crlf: bool) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if crlf:
            text = text.replace("\n", "\r\n")
        path.write_bytes(text.encode("utf-8"))

    # ---- tools ---------------------------------------------------------
    def list_dir(self, path: str = ".") -> str:
        p = self.resolve(path)
        if not p.is_dir():
            raise ToolError(f"Not a directory: {path}")
        entries = sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
        visible = [e for e in entries if e.name not in SKIP_DIRS]
        lines = [e.name + ("/" if e.is_dir() else "") for e in visible]
        if len(lines) > 200:
            lines = lines[:200] + [f"... ({len(visible) - 200} more)"]
        return "\n".join(lines) or "(empty)"

    def read_file(self, path: str, start_line: int | None = None, end_line: int | None = None) -> str:
        text, _ = self._read_text(self.resolve(path))
        lines = text.splitlines() or ([""] if not text else [])
        start = max(1, int(start_line or 1))
        end = min(len(lines), int(end_line or start + 1999))
        body = "\n".join(f"{i}\t{lines[i - 1]}" for i in range(start, end + 1))
        note = f"\n... (file has {len(lines)} lines)" if end < len(lines) else ""
        return truncate(body + note)

    def grep(self, pattern: str, path: str = ".", glob: str | None = None, ignore_case: bool = False) -> str:
        try:
            rx = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
        except re.error as e:
            raise ToolError(f"Invalid regex: {e}")
        base = self.resolve(path)
        files = [base] if base.is_file() else self._walk(base)
        hits: list[str] = []
        for f in files:
            if glob and not fnmatch.fnmatch(f.name, glob):
                continue
            try:
                if f.stat().st_size > 1_000_000 or self._is_binary(f):
                    continue
                for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if rx.search(line):
                        hits.append(f"{self.rel(f)}:{n}: {line.strip()[:200]}")
                        if len(hits) >= 100:
                            return "\n".join(hits) + "\n... (stopped at 100 matches)"
            except OSError:
                continue
        return "\n".join(hits) or "No matches."

    def _walk(self, base: Path):
        for p in sorted(base.iterdir()):
            if p.name in SKIP_DIRS:
                continue
            if p.is_dir():
                yield from self._walk(p)
            else:
                yield p

    def write_file(self, path: str, content: str) -> str:
        p = self.resolve(path)
        self._check_writable(p)
        crlf = False
        if p.exists():
            if self._is_binary(p):
                raise ToolError(f"{self.rel(p)} looks binary; refusing to overwrite it as text.")
            _, crlf = self._read_text(p)
        self._write_text(p, content, crlf)
        return f"Wrote {content.count(chr(10)) + 1} lines to {self.rel(p)}"

    def edit_file(self, path: str, old_string: str, new_string: str) -> str:
        p = self.resolve(path)
        self._check_writable(p)
        text, crlf = self._read_text(p)
        old = old_string.replace("\r\n", "\n")
        new = new_string.replace("\r\n", "\n")
        if not old:
            raise ToolError("old_string is empty")
        count = text.count(old)
        if count == 0:
            raise ToolError("old_string was not found. Re-read the file and copy the text exactly.")
        if count > 1:
            raise ToolError(f"old_string matches {count} places. Include more surrounding lines to make it unique.")
        self._write_text(p, text.replace(old, new, 1), crlf)
        return f"Edited {self.rel(p)}"

    def run_command(self, command: str, timeout: int = 60) -> str:
        try:
            timeout = int(timeout or 60)
        except (TypeError, ValueError) as e:
            raise ToolError("timeout must be a positive number of seconds") from e
        if timeout < 1 or timeout > 3600:
            raise ToolError("timeout must be between 1 and 3600 seconds")
        try:
            r = subprocess.run(
                command, shell=True, cwd=self.root, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return f"Command timed out after {timeout}s."
        out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
        return truncate(f"exit code {r.returncode}\n{out}".rstrip())

    # ---- preview (shown to the user before approval) -------------------
    def preview(self, name: str, args: dict) -> tuple[str, str, str]:
        """Return (title, body, language) describing what a write tool is about to do."""
        if name == "run_command":
            body = (f"Working directory: {self.root}\n"
                    f"Timeout: {args.get('timeout', 60)} seconds\n\n"
                    f"{args.get('command', '')}")
            return "run_command (system shell)", body, "text"
        p = self.resolve(args.get("path", ""))
        self._check_writable(p)
        if name == "write_file":
            new = args.get("content", "")
            if p.exists() and not self._is_binary(p):
                old, _ = self._read_text(p)
                diff = "".join(difflib.unified_diff(
                    old.splitlines(True), new.splitlines(True), "before", "after", n=2))
                return f"write_file {self.rel(p)} (overwrite)", truncate(diff or "(no changes)", 4000), "diff"
            return f"write_file {self.rel(p)} (new file)", truncate(new, 2000), "text"
        if name == "edit_file":
            old = args.get("old_string", "")
            new = args.get("new_string", "")
            diff = "".join(difflib.unified_diff(
                old.splitlines(True), new.splitlines(True), "before", "after", n=0))
            return f"edit_file {self.rel(p)}", truncate(diff or "(no changes)", 4000), "diff"
        return name, "", "text"

    # ---- dispatch ------------------------------------------------------
    def run(self, name: str, args: dict) -> str:
        fn = getattr(self, name, None)
        if name not in READ_ONLY_TOOLS | WRITE_TOOLS or fn is None:
            raise ToolError(f"Unknown tool: {name}")
        try:
            return fn(**args)
        except TypeError as e:
            raise ToolError(f"Bad arguments for {name}: {e}")
