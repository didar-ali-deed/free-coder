# Free Coder

**An AI-powered coding assistant built with Python.**

Free Coder is a Python-based coding assistant with a modular structure
for agent logic, model handling, tools, permissions, and the user
interface.

## Features

-   Agent-oriented architecture
-   Python-based implementation
-   Model integration module
-   Developer tools
-   Permission management
-   User interface module
-   Environment-based configuration

## Project Structure

``` text
free-coder/
├── freecoder/
│   ├── __init__.py
│   ├── __main__.py
│   ├── agent.py
│   ├── models.py
│   ├── permissions.py
│   ├── tools.py
│   └── ui.py
├── bin/
│   ├── freecoder.cmd
│   └── fcode.cmd
├── .env.example
├── .gitignore
├── README.md
├── requirements.txt
└── run.py
```

## Installation

### 1. Clone the repository

Replace `YOUR-USERNAME` with your GitHub username:

``` bash
git clone https://github.com/didar-ali-deed/free-coder.git
cd free-coder
```

### 2. Create and activate a virtual environment

**Windows PowerShell**

``` powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS**

``` bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

``` bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy the example environment file:

``` powershell
Copy-Item .env.example .env
```

Edit `.env` and provide the configuration required by your setup.

> **Security:** Never commit `.env` or expose API keys, tokens, or other
> secrets in your repository.

## Run

Start the application from the project directory:

``` bash
python run.py
```

If you have configured the Windows command wrappers and added
`free-coder\bin` to your user PATH, you can also run:

``` powershell
freecoder
```

Or use the shorter command:

``` powershell
fcode
```

## Safety

Review the permission settings and tool behavior before allowing the
assistant to execute commands or modify files. Keep sensitive
credentials in environment variables.

## Contributing

Contributions, bug reports, and suggestions are welcome.

1.  Fork the repository.
2.  Create a feature branch.
3.  Make your changes.
4.  Test your changes.
5.  Submit a pull request.

## License

No license has been specified yet. Add a license file before granting
others permission to reuse, modify, or distribute this project.
