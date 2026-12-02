"""Model chain + automatic fallback, built on LiteLLM's Router.

The whole conversation is resent on every request, so when the router falls
back to another model mid-task, that model sees the same history (no context
is lost).
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from dotenv import dotenv_values

PROJECT_DIR = Path(__file__).resolve().parent.parent

# Order matters: first = preferred, the rest are fallbacks.
# Free-tier model ids change often. Override without touching code by creating
# a models.json next to this project (see README).
DEFAULT_CANDIDATES = [
    {"model": "gemini/gemini-3.6-flash", "key_env": "GEMINI_API_KEY"},
    {"model": "openrouter/openrouter/free", "key_env": "OPENROUTER_API_KEY"},
    {"model": "mistral/mistral-large-latest", "key_env": "MISTRAL_API_KEY"},
    {"model": "groq/openai/gpt-oss-120b", "key_env": "GROQ_API_KEY"},
    {"model": "groq/llama-3.3-70b-versatile", "key_env": "GROQ_API_KEY"},
]


class NoModelsError(RuntimeError):
    pass


def _looks_like_placeholder(value: str) -> bool:
    v = value.strip().lower()
    return (not v) or "xxxxxxxx" in v or v.startswith("your_") or v == "changeme"


def load_env() -> list[str]:
    """Load .env files (cwd, project folder, ~/.free-coder). Returns names of placeholder keys."""
    placeholders: list[str] = []
    for path in (Path.cwd() / ".env", PROJECT_DIR / ".env", Path.home() / ".free-coder" / ".env"):
        if not path.exists():
            continue
        for key, value in dotenv_values(path).items():
            if value is None:
                continue
            if _looks_like_placeholder(value):
                if value.strip() and key not in placeholders:
                    placeholders.append(key)
                continue
            if not os.environ.get(key):
                os.environ[key] = value.strip()
    return [k for k in placeholders if not os.environ.get(k)]


def load_candidates() -> list[dict]:
    for path in (Path.cwd() / "models.json", PROJECT_DIR / "models.json"):
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as e:
                raise NoModelsError(f"Could not read {path}: {e}") from e
            if not isinstance(data, list) or not data:
                raise NoModelsError(f"{path} must contain a non-empty JSON array of model entries.")
            candidates = []
            for index, entry in enumerate(data, 1):
                if (not isinstance(entry, dict)
                        or not isinstance(entry.get("model"), str) or not entry["model"].strip()
                        or not isinstance(entry.get("key_env"), str) or not entry["key_env"].strip()):
                    raise NoModelsError(
                        f"Invalid model entry {index} in {path}; each entry needs non-empty string fields 'model' and 'key_env'."
                    )
                candidates.append({"model": entry["model"].strip(), "key_env": entry["key_env"].strip()})
            return candidates
    return DEFAULT_CANDIDATES


def active_chain() -> list[dict]:
    return [c for c in load_candidates() if os.environ.get(c["key_env"], "").strip()]


class LLM:
    """Thin wrapper: one `chat()` call that automatically falls back across models."""

    def __init__(self, chain: list[dict] | None = None):
        candidates = load_candidates() if chain is None else chain
        self.chain = [c for c in candidates if os.environ.get(c["key_env"], "").strip()]
        if not self.chain:
            key_names = sorted({c["key_env"] for c in candidates})
            raise NoModelsError(
                "No configured API key values found. Set one of these variables in your environment or .env: "
                + ", ".join(key_names)
            )
        import litellm
        from litellm import Router

        litellm.drop_params = True          # ignore params a given model doesn't support
        litellm.suppress_debug_info = True
        litellm.set_verbose = False
        for name in ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy"):
            logging.getLogger(name).setLevel(logging.CRITICAL)

        names = ["free-coder"] + [f"fb-{i}" for i in range(1, len(self.chain))]
        model_list = [
            {"model_name": n, "litellm_params": {"model": c["model"], "api_key": os.environ[c["key_env"]]}}
            for n, c in zip(names, self.chain)
        ]
        fallbacks = [{"free-coder": names[1:]}] if len(names) > 1 else []
        self.router = Router(
            model_list=model_list,
            fallbacks=fallbacks,
            context_window_fallbacks=fallbacks,
            num_retries=1,
            allowed_fails=1,
            cooldown_time=30,
            timeout=120,
        )

    def chat(self, messages: list[dict], tools: list[dict] | None = None):
        kwargs: dict = {"model": "free-coder", "messages": messages}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        return self.router.completion(**kwargs)

    def describe(self) -> list[str]:
        return [c["model"] for c in self.chain]
