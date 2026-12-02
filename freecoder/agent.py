"""The agent loop: send history + tools to the model, run tool calls, repeat."""
from __future__ import annotations

import json
import platform
from pathlib import Path

from . import ui
from .permissions import Permissions, describe, is_dangerous, key_for
from .tools import READ_ONLY_TOOLS, Tools, ToolError, schemas_for, truncate

MAX_STEPS = 40
HISTORY_LIMIT_CHARS = 160_000      # ~40k tokens
AGGRESSIVE_LIMIT_CHARS = 50_000    # used after a context-length error

SYSTEM_PROMPT = """You are free-coder, an expert software engineering agent running in the user's terminal.
You work inside the project folder: {root}
Operating system: {os}. Shell commands run with the system default shell.

How to work:
- Explore before changing things: use list_dir, grep and read_file.
- Make small, targeted edits with edit_file. Use write_file only for new files or full rewrites.
- After changes, verify them (run the code or tests with run_command) when that is practical.
- Be concise. Explain what you did in a few sentences at the end.
- Never invent file contents. If you are unsure, read the file first.
- Do not run destructive commands (deleting many files, git reset --hard, force pushes) unless the user clearly asked.
{mode_note}{agents_md}"""

PLAN_NOTE = """
You are in PLAN mode: you can only read the project. Do not try to edit files or run commands.
Investigate and produce a clear step-by-step plan the user can approve.
"""

INIT_PROMPT = (
    "Explore this project (list files, read the key ones) and create or update AGENTS.md in the project root. "
    "Keep it short and practical: what the project is, how to run and test it, the folder structure, "
    "and coding conventions. Other AI models will read it, so be precise."
)


def _is_context_error(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return any(s in text for s in ("context", "too many tokens", "maximum", "too large", "413", "request too large"))


class Agent:
    def __init__(self, llm, root: Path, auto_approve: bool = False):
        self.llm = llm
        self.root = Path(root).resolve()
        self.tools = Tools(self.root)
        self.messages: list[dict] = []
        self.mode = "build"
        self.auto_approve = auto_approve
        self.session_allow: set[str] = set()
        self.permissions = Permissions(self.root)
        self._last_model: str | None = None

    # ---- prompt --------------------------------------------------------
    def system_prompt(self) -> str:
        agents_md = ""
        f = self.root / "AGENTS.md"
        if f.exists():
            try:
                agents_md = "\nProject notes from AGENTS.md:\n" + truncate(f.read_text(encoding="utf-8", errors="replace"), 6000)
            except OSError:
                pass
        return SYSTEM_PROMPT.format(
            root=self.root,
            os=platform.system() or "unknown",
            mode_note=PLAN_NOTE if self.mode == "plan" else "",
            agents_md=agents_md,
        )

    # ---- history management -------------------------------------------
    def _total_chars(self) -> int:
        return sum(len(str(m.get("content") or "")) + len(json.dumps(m.get("tool_calls") or [])) for m in self.messages)

    def trim(self, limit: int = HISTORY_LIMIT_CHARS) -> None:
        """Bound history while keeping the newest request and complete tool-call groups."""
        if limit <= 0 or self._total_chars() <= limit:
            return

        # Remove complete old turns first to keep the current request intact.
        while self._total_chars() > limit:
            next_user = next((i for i, m in enumerate(self.messages)
                              if i > 0 and m.get("role") == "user"), None)
            if next_user is None:
                break
            del self.messages[:next_user]

        # Bound individual payloads. In particular, a single recent tool
        # result or pasted user request must not make the context retry useless.
        for message in self.messages:
            content = message.get("content")
            if isinstance(content, str) and len(content) > limit // 2:
                message["content"] = truncate(content, limit // 2)
            for call in message.get("tool_calls") or []:
                function = call.get("function") or {}
                arguments = function.get("arguments")
                if isinstance(arguments, str) and len(arguments) > min(8000, limit // 4):
                    function["arguments"] = truncate(arguments, min(8000, limit // 4))

        # One unusually large current turn can still exceed the budget after
        # old turns are gone; shrink its message payloads to fit approximately.
        if self._total_chars() > limit:
            excess = self._total_chars() - limit
            for message in self.messages:
                content = message.get("content")
                if isinstance(content, str) and content:
                    keep = max(0, len(content) - excess - 32)
                    message["content"] = truncate(content, keep) if keep else "[content trimmed to fit model context]"
                    excess = self._total_chars() - limit
                    if excess <= 0:
                        break

    def clear(self) -> None:
        self.messages.clear()
        self.session_allow.clear()

    def compact(self) -> None:
        if not self.messages:
            ui.info("Nothing to compact.")
            return
        ask = {"role": "user", "content": "Summarize our conversation so far in under 300 words: the goal, what has been "
               "done (files changed), key decisions, and what remains. This summary will replace the history."}
        msgs = [{"role": "system", "content": self.system_prompt()}] + self.messages + [ask]
        with ui.Spinner("summarizing"):
            resp = self.llm.chat(msgs, None)
        summary = resp.choices[0].message.content or ""
        self.messages = [{"role": "user", "content": f"[Summary of the conversation so far]\n{summary}"},
                         {"role": "assistant", "content": "Understood. I'll continue from this summary."}]
        ui.info("History compacted.")

    # ---- model call ----------------------------------------------------
    def _call_llm(self):
        for attempt in (0, 1):
            self.trim(HISTORY_LIMIT_CHARS if attempt == 0 else AGGRESSIVE_LIMIT_CHARS)
            msgs = [{"role": "system", "content": self.system_prompt()}] + self.messages
            try:
                with ui.Spinner("thinking"):
                    resp = self.llm.chat(msgs, schemas_for(self.mode))
                model = getattr(resp, "model", None)
                if model and model != self._last_model:
                    ui.info(f"model: {model}")
                    self._last_model = model
                return resp
            except KeyboardInterrupt:
                raise
            except Exception as e:  # noqa: BLE001 - provider errors vary widely
                if attempt == 0 and _is_context_error(e):
                    ui.warn("Context too large for the available models; trimming history and retrying...")
                    continue
                raise

    # ---- tool execution ------------------------------------------------
    def _approve(self, name: str, args: dict) -> tuple[bool, str]:
        """Show a preview and decide whether the action may run. Returns (allowed, note_for_model)."""
        title, body, lang = self.tools.preview(name, args)
        ui.tool_call(title, body, lang)

        key = key_for(name, args)
        dangerous = name == "run_command" and is_dangerous(args.get("command", ""))
        if not dangerous and (self.auto_approve or (key and (key in self.session_allow or self.permissions.is_allowed(key)))):
            return True, ""

        options, actions = ["Allow once"], ["once"]
        if dangerous:
            ui.warn("This command may be destructive or indirect, so it is never remembered or auto-approved. Check it carefully.")
        else:
            if key:
                what = describe(key)
                options += [f"Allow {what} for this session", f"Always allow {what} in this project"]
                actions += ["session", "project"]
            options.append("Full access: allow everything this session")
            actions.append("full")
        options += ["Deny", "Deny and tell the model what to do instead"]
        actions += ["deny", "feedback"]

        action = actions[ui.choose("Allow this action?", options, cancel=actions.index("deny"))]
        if action == "once":
            return True, ""
        if action == "session":
            self.session_allow.add(key)
            return True, ""
        if action == "project":
            self.permissions.add(key)
            ui.info(f"Saved to {self.permissions.path}")
            return True, ""
        if action == "full":
            self.auto_approve = True
            ui.warn("Full access ON for this session (destructive commands still ask). Turn off with /fullaccess.")
            return True, ""
        if action == "feedback":
            return False, ui.ask("What should it do instead?").strip()
        return False, ""

    def _execute(self, call) -> str:
        name = call.function.name
        try:
            args = json.loads(call.function.arguments or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments must be a JSON object")
        except (json.JSONDecodeError, ValueError) as e:
            return f"Error: could not parse tool arguments ({e}). Send valid JSON."
        if self.mode == "plan" and name not in READ_ONLY_TOOLS:
            return "Error: this action is not allowed in plan mode."
        try:
            if name in READ_ONLY_TOOLS:
                short = ", ".join(f"{k}={str(v)[:50]}" for k, v in args.items())
                ui.info(f"-> {name}({short})")
            else:
                allowed, note = self._approve(name, args)
                if not allowed:
                    return "The user denied this action." + (
                        f" The user says: {note}" if note else " Ask what they would like instead.")
            result = self.tools.run(name, args)
        except ToolError as e:
            result = f"Error: {e}"
        except Exception as e:  # noqa: BLE001
            result = f"Error: {type(e).__name__}: {e}"
        if name == "run_command":
            ui.tool_call("output", truncate(result, 1500))
        elif name not in READ_ONLY_TOOLS:
            ui.info(result.splitlines()[0] if result else "")
        return result

    # ---- main loop -----------------------------------------------------
    def can_retry(self) -> bool:
        return bool(self.messages) and self.messages[-1].get("role") in ("user", "tool")

    def run_turn(self, user_text: str | None) -> None:
        """Handle one user request. With user_text=None, resume after a failed model call (/retry)."""
        if user_text is not None:
            self.messages.append({"role": "user", "content": user_text})
        for _ in range(MAX_STEPS):
            resp = self._call_llm()
            msg = resp.choices[0].message
            calls = getattr(msg, "tool_calls", None) or []
            entry: dict = {"role": "assistant", "content": msg.content or ""}
            if calls:
                entry["tool_calls"] = [
                    {"id": c.id, "type": "function",
                     "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}}
                    for c in calls
                ]
            self.messages.append(entry)
            if msg.content:
                ui.assistant(msg.content)
            if not calls:
                if not msg.content:
                    ui.warn("The model returned an empty reply. Type /retry to try again.")
                return
            answered: set[str] = set()
            try:
                for c in calls:
                    result = self._execute(c)
                    self.messages.append({"role": "tool", "tool_call_id": c.id, "content": result})
                    answered.add(c.id)
            except KeyboardInterrupt:
                for c in calls:   # keep history valid: every tool call needs a reply
                    if c.id not in answered:
                        self.messages.append({"role": "tool", "tool_call_id": c.id, "content": "Interrupted by the user."})
                raise
        ui.warn(f"Stopped after {MAX_STEPS} steps. Say 'continue' to keep going.")
