# free-coder (Python)

A small open-source coding agent for the terminal, like OpenCode / Claude Code / Codex,
that runs on **free model tiers** and **automatically falls back** to the next model when
one is rate-limited or fails. The full conversation is resent on every request, so a
fallback model continues with the same context.

Tools: list_dir, read_file, grep, write_file, edit_file, run_command.
Edits and commands show a preview and open a permission menu (see Permissions below).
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

    /plan        read-only mode (investigate and plan)    /build   normal mode
    /fullaccess  toggle full access (no prompts)           /retry   retry after an error
    /permissions show / '/permissions clear' saved rules   /clear   new conversation
    /compact     summarize history to save context         /models  show the fallback chain
    /init        create AGENTS.md for the project          /help  /exit

## Permissions

Before any file edit or shell command you get a menu (Up/Down + Enter, or press 1-6, Esc = deny):

    Allow once
    Allow <file edits | 'python' commands> for this session
    Always allow <...> in this project        (saved in .freecoder/permissions.json)
    Full access: allow everything this session
    Deny
    Deny and tell the model what to do instead

- Reading files (list, read, grep) never asks.
- Commands are remembered by name (`run:python`, `run:git status`). Commands with `&&`, `|`, `>`, `;`
  can only be allowed once.
- Destructive-looking commands (rm -rf, git reset --hard, git push --force, Remove-Item -Recurse, ...)
  always ask, even in full access, and are never remembered.
- The agent's file tools cannot edit `.freecoder/`.
- Important: shell commands are NOT sandboxed. The project-folder limit applies to the file tools only.
  Allowing a command like `python` means trusting the code the model writes. Always run the agent
  from inside a project folder, never from your Desktop or home folder.
- `python -m freecoder --full-access` starts with full access on.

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
