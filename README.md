# Code Agent
A Claude Code-style autonomous code generation agent for Windows. Feed it an architecture documentation file and UML view descriptions; it reads, understands, and generates a complete, runnable software project — source code, tests, README, Dockerfile, dependency manifests, and infrastructure files.
Powered by **DeepSeek v4 Pro** via the official DeepSeek API. Designed to generate a full project for within one dollar, when it hit the 0.8 dollars then it stop as a safety guard.
## What it does

1. **Preprocesses** your architecture markdown into compact JSON — strips formatting noise, extracts sections and PlantUML diagrams, and injects gap-detection hints so implied components (frontend, mobile) are never missed. Capped at 24,000 chars to control input costs.
2. **Skeleton (2-pass)** — Pass 1 analyses the full architecture and produces a complete file list with per-file LOC estimates, dependency order, and optimal batch groupings. Pass 2 generates typed API contracts (function signatures, class methods) for every shared module so all batches agree on the same interfaces.
3. **Generates** all files in dependency-ordered batches. Every batch receives the **full architecture document** (endpoints, SQL schemas, protobuf contracts) and a file list with descriptions so the LLM implements the actual spec rather than inventing its own. Missing files are automatically retried per batch.
4. **Fixes** syntax errors locally first (JSON trailing commas, stray markdown fences, Python AST check) — API fix call only as a last resort.
5. **Post-generates** infrastructure in one final call: scans all written files for real package imports, env variable references, Dockerfile locations, and port numbers, then produces `requirements.txt` / `package.json`, `.env.example`, `docker-compose.yml`, `Makefile`, and `README.md`.
6. **Checkpoints** after every batch — if the run is stopped or interrupted, clicking Generate again resumes from where it left off rather than starting over.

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
│   ├── main.py           # Entry point — launches the GUI
│   ├── api.py            # DeepSeek API client (streaming, token counting, cache-aware cost tracking)
│   ├── config.py         # Persistent settings (~/.codeagent/config.json) — API key, theme
│   ├── preprocess.py     # Architecture .md → compact JSON (strips noise, extracts sections + PlantUML, injects gap hints)
│   ├── skeleton.py       # Two-pass skeleton: file list + LOC-based batch plan (Pass 1) + typed API contracts for shared modules (Pass 2)
│   ├── plan.py           # Fallback flat file planner (used if skeleton fails)
│   ├── clarify.py        # Pre-generation gap analysis (currently skipped — skeleton handles gaps autonomously)
│   ├── generate.py       # Batch code generation — passes full arch doc + file descriptions to every batch, retries missing files
│   ├── fix.py            # Syntax validation (JSON / Python AST / YAML) with local fix first, API fix as fallback
│   ├── postgen.py        # Post-gen infrastructure — scans written files for real deps/env vars/ports, generates 5 infra files
│   ├── checkpoint.py     # Checkpoint save/load/clear — enables resume after stop or crash
│   ├── runner.py         # Pipeline orchestrator (background thread) — preprocess → skeleton → generate → fix → postgen
│   └── gui/
│       ├── window.py     # Main application window (CustomTkinter) — sidebar, agent log, batch progress dots, state machine
│       └── dialogs.py    # Settings dialog — API key input and validation
├── example input/
│   ├── Architecture_Documentation.md   # Sample architecture doc (Space Fractions system)
│   └── Architecture_View.md            # Sample UML / views file
├── code_agent.spec       # PyInstaller spec for building the exe
├── build.bat             # One-click build script
└── README.md
```

