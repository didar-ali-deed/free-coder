# free-coder (Python)

A small open-source coding agent for the terminal, like OpenCode / Claude Code / Codex,
that runs on **free model tiers** and **automatically falls back** to the next model when
one is rate-limited or fails. The full conversation is resent on every request, so a
fallback model continues with the same context.

Tools: list_dir, read_file, grep, write_file, edit_file, run_command.
Edits and commands show a preview and ask for approval (y / n / a = always this session).
Files can only be touched inside the project folder.

## Install (Windows PowerShell)

    cd C:\Users\Didar\Desktop\free-coder
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -r requirements.txt

Put your keys in `.env` in this folder (see `.env.example`). One per line, no quotes,
no spaces around `=`. Leave out providers you don't have.

## Run

    # inside the folder of the project you want to work on:
    python C:\Users\Didar\Desktop\free-coder\run.py

    # or from this folder, pointing at a project:
    python -m freecoder -C C:\path\to\your\project

    # one-shot task:
    python -m freecoder "add a --verbose flag to main.py"

Optional: add `run.py`'s folder to PATH, or create a PowerShell function:

    function fc { & C:\Users\Didar\Desktop\free-coder\.venv\Scripts\python.exe C:\Users\Didar\Desktop\free-coder\run.py @args }

## Commands inside the agent

    /plan    read-only mode (investigate and plan)      /build   normal mode
    /yes     toggle auto-approve                         /retry   retry after an error
    /compact summarize history to save context           /clear   new conversation
    /init    create AGENTS.md for the project            /models  show the fallback chain
    /help    /exit

## Changing models

Free model ids change often. To change the chain without editing code, create
`models.json` next to this README (order = priority):

    [
      {"model": "gemini/gemini-3.5-flash",        "key_env": "GEMINI_API_KEY"},
      {"model": "openrouter/openrouter/free",     "key_env": "OPENROUTER_API_KEY"},
      {"model": "groq/llama-3.3-70b-versatile",   "key_env": "GROQ_API_KEY"}
    ]

Model ids use LiteLLM naming: `<provider>/<model>`. A provider whose key is missing
or still a placeholder is skipped automatically.

## Troubleshooting

- "Request failed on every model": read the error. `NotFound` means that model id no
  longer exists (change it in models.json); `401/Authentication` means a bad key.
- Slow first start: LiteLLM takes a while to import the first time.
- Free tiers can log prompts. Don't use this on private or proprietary code.
- Commit to git before big tasks; weaker models sometimes make bad edits.
