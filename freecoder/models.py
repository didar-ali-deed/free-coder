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
    {"model": "gemini/gemini-3.5-flash", "key_env": "GEMINI_API_KEY"},
    {"model": "openrouter/openrouter/free", "key_env": "OPENROUTER_API_KEY"},
    {"model": "mistral/mistral-large-latest", "key_env": "MISTRAL_API_KEY"},
    {"model": "groq/openai/gpt-oss-120b", "key_env": "GROQ_API_KEY"},
    {"model": "groq/llama-3.3-70b-versatile", "key_env": "GROQ_API_KEY"},
    {"model": "openrouter/openrouter/free", "key_env": "OPENROUTER_API_KEY"},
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
            data = json.loads(path.read_text(encoding="utf-8"))
            return [{"model": d["model"], "key_env": d["key_env"]} for d in data]
    return DEFAULT_CANDIDATES


def active_chain() -> list[dict]:
    return [c for c in load_candidates() if os.environ.get(c["key_env"])]


class LLM:
    """Thin wrapper: one `chat()` call that automatically falls back across models."""

    def __init__(self, chain: list[dict] | None = None):
        self.chain = chain if chain is not None else active_chain()
        if not self.chain:
            raise NoModelsError(
                "No API keys found. Add at least one of OPENROUTER_API_KEY, GROQ_API_KEY, "
                "GEMINI_API_KEY, MISTRAL_API_KEY to your .env file."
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
