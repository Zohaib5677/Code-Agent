# Code Agent
A Claude Code-style autonomous code generation agent for Windows. Feed it an architecture documentation file and UML view descriptions; it reads, understands, and generates a complete, runnable software project — source code, tests, README, Dockerfile, dependency manifests, and infrastructure files.
Powered by **DeepSeek v4 Pro** via the official DeepSeek API. Designed to generate a full project for within one dollar, when it hit the 0.8 dollars then it stop as a safety guard.
## What it does
1. **Preprocesses** your architecture markdown into a compact JSON representation the LLM can reason over efficiently.
2. **Clarifies** it asks you targeted questions about anything ambiguous in the architecture before writing a single file.
3. **Plans** a complete file list driven entirely by the architecture's complexity (no artificial file count cap).
4. **Generates** all files in parallel batches, then runs up to 5 automatic retry sweeps until every planned file exists.
5. **Fixes** broken JSON, YAML, and syntax errors locally where possible; falls back to an API fix call only when needed.
6. **Post-generates** infrastructure files in one cheap final call: scans actual written files for real dependencies, env vars, and services, then produces `package.json` / `requirements.txt`, `.env.example`, `docker-compose.yml`, and `Makefile`.

**Budget guard:** stops the entire run if cumulative cost reaches $0.80.

## Requirements
- A DeepSeek API key
- Windows 10 or later

## How to run

### Option 1 — Standalone executable (no Python needed)

1. Download `CodeAgent.exe` from the repo (https://github.com/Zohaib5677/Code-Agent/releases) page (or from `dist/CodeAgent.exe` if you cloned the repo).
2. Double-click `CodeAgent.exe` — it runs directly, no install needed.

### Option 2 — Run from source (requires Python 3.11+)

```bash
git clone https://github.com/Zohaib5677/Code-Agent.git
cd Code-Agent
pip install customtkinter openai

### Step-by-step

1. **Start the agent**
   ```bash
   python src/main.py
   ```

2. Configure your API key
   - Click  API Key buton in the top-right corner, paste your DeepSeek API key, and click save.
   - Click Arch Doc → select Architecture_Documentation file as a input.
   - Click Views → select Architecture_View file as input
   - Click Output Dir and select or create an empty folder for saving the ouput file
   - Click **Generate**. The agent will:
   - Read and compress both input files
   - Ask you a few clarifying questions in the chat (answer them in one message and press Enter)
   - Plan the full project file list
   - Generate all source files, tests, Dockerfile, and README
   - Run a post-generation pass to produce `package.json`, `.env.example`, `docker-compose.yml`, and `Makefile`

6. **Run the generated project**
   Once generation completes, follow the `README.md` inside the output folder. Typically:
   ```bash
   cd <output-folder>
   cp .env.example .env        # fill in real values
   docker-compose up --build
   ```



## Building the executable yourself

If you want to rebuild `CodeAgent.exe` from source (requires Python 3.11+ and PyInstaller):

```bash
git clone https://github.com/Zohaib5677/Code-Agent.git
cd Code-Agent
build.bat
```

The script installs dependencies, runs PyInstaller `--onefile`, and outputs `dist\CodeAgent.exe`. The resulting file has no external dependencies — ship it alone.

## Project structure

```
Code-Agent/
├── src/
│   ├── main.py          # Entry point
│   ├── api.py           # DeepSeek API client (token counting, cost tracking)
│   ├── config.py        # API key persistence (~/.codeagent/config.json)
│   ├── preprocess.py    # Markdown → compact JSON (capped at 24,000 chars)
│   ├── clarify.py       # Pre-generation gap analysis
│   ├── plan.py          # File plan generation
│   ├── generate.py      # Batch file generation + sweep retry loop
│   ├── fix.py           # Local + API-assisted file fixing
│   ├── postgen.py       # Post-generation infrastructure file creator
│   ├── runner.py        # Pipeline orchestrator (background thread)
│   └── gui/
│       ├── window.py    # Main application window (CustomTkinter)
│       └── dialogs.py   # API key settings dialog
├── example input/
│   ├── Architecture_Documentation.md
│   └── Architecture_View.md
└── README.md
```

