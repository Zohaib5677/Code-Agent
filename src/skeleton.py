"""
Two-pass skeleton generation.

Pass 1: component gap analysis + file list + per-file LOC estimates + optimal batch plan.
Pass 2: API contracts (typed exports) for shared files only — files imported by others.

The skeleton output is a superset of what plan.py returns, so it replaces the plan call
when successful. If skeleton fails, runner falls back to plan.py + fixed 8-file batches.
"""
import json
import re
from typing import Callable, List, Optional, Set

from api import DeepSeekClient

# Conservative estimate: 16 K token output / ~6 tokens per LOC * 0.75 safety = 2 000 LOC.
# The skeleton tells the LLM this budget so it packs batches accordingly.
LOC_BUDGET_PER_BATCH = 2000

_PASS1_SYSTEM = (
    "You are a senior software architect and project planner. "
    "Analyse architecture docs, detect ALL component gaps, and produce a complete, "
    "production-ready project skeleton with batch planning. "
    "Output valid JSON only — no markdown, no prose."
)

_PASS1_PROMPT = """\
{clarification_block}\
You are a senior software architect. Analyse the architecture document below and generate \
a COMPLETE, production-ready project skeleton.

ARCHITECTURE DOCUMENT (the JSON may contain a "_gap_hints" field — these are
pre-detected gaps you MUST address before listing any files):
{arch_json}

STEP 1 - COMPONENT DISCOVERY & GAP ANALYSIS
Scan the architecture document for ANY mention or implication of these component types:
  - Backend services (REST API, GraphQL, gRPC, WebSocket, microservice, server, etc.)
  - Frontend / UI  (web app, web-based, browser, React, dashboard, UI, user interface,
                    portal, landing page, SPA, mobile app, admin panel, game UI, etc.)
  - Databases & caches  (SQL, NoSQL, Redis, Elasticsearch, database, store, etc.)
  - Authentication / authorisation layer
  - Background workers / job queues / schedulers
  - Third-party integrations  (payment, email, SMS, file storage, analytics, etc.)
  - Infrastructure  (reverse proxy, load balancer, CDN, secrets manager, etc.)
  - DevOps  (Dockerfile, docker-compose, CI config, Makefile)
  - Tests  (unit, integration, e2e, load tests)
  - Documentation  (README, API docs)

CRITICAL GAP-FILLING RULES:
  Rule 1: If the arch says "web-based", "web application", "browser", "user interface",
  "portal", "dashboard", "SPA", "front-end", or "game UI" but provides NO frontend
  framework/stack details -> you MUST add a complete frontend using React 18 + Vite
  (or the most appropriate framework for the app type) with ALL its source files.

  Rule 2: If a component is NAMED in the architecture (e.g. "GameComponent",
  "UserComponent", "QuestionComponent") but its implementation files are not described
  -> you MUST generate ALL source files for it using industry-standard defaults.

  Rule 3: NEVER produce only backend files for a "web-based" or "interactive"
  application. Web-based = frontend exists and must be fully implemented.

  Rule 4: For EVERY gap you fill, add a detailed entry in "assumptions" explaining
  what was missing and what you chose. There is NO limit on assumptions.

CONCRETE EXAMPLE of gap filling:
  Arch says: "web-based interactive learning tool" with Node.js backend described,
  but no frontend stack mentioned.
  Correct response: Add React 18 + Vite frontend files (src/components/, src/pages/,
  src/App.jsx, src/main.jsx, etc.) AND document assumption: "React 18 + Vite chosen
  for frontend — arch describes web-based app but specifies no frontend framework".

STEP 2 - FILE LIST & BATCH PLANNING RULES
1. List EVERY file needed to run the project end-to-end (source, config, infra, tests, docs).
2. Estimate realistic LOC per file (source: 50-600, config: 10-80, test: 30-200).
3. imports_from: list other PROJECT files this file imports (not 3rd-party packages).
4. Pack files into dependency-ordered batches where estimated_total_loc <= {loc_budget}.
5. A file MUST appear in a LATER batch than every file it imports_from.
6. Group semantically related files in the same batch when possible.

MANDATORY FILES - ALWAYS include ALL of these, no exceptions:
  - requirements.txt  OR  package.json  (all 3rd-party packages, pinned versions)
  - README.md  (title, stack, full directory tree, setup & run instructions)
  - Dockerfile  (one per service for multi-service; always at least one)
  - docker-compose.yml  (all app services + infra: postgres/redis/rabbitmq if used)
  - .env.example  (every env variable with safe placeholder values and descriptions)
  - Makefile  (targets: install, dev, start, stop, restart, test, migrate, clean)
  - At least ONE test file per major component (unit + integration where applicable)

7. Document EVERY inferred decision in "assumptions" - there is NO limit.
   Cover: tech stack choices, framework versions, DB engine, auth mechanism, API style,
   folder structure rationale, any detail absent from the architecture document.

Output ONLY valid JSON (no fences, no prose):
{{
  "project_name": "...",
  "tech_stack": "...",
  "language": "python|javascript|typescript|...",
  "components_found": ["backend-api", "react-frontend", "postgresql", "redis-cache"],
  "assumptions": [
    "React 18 + Vite for frontend - arch mentions UI but no stack details provided",
    "PostgreSQL 15 - inferred from relational data model described in arch",
    "JWT RS256 for auth - industry standard for the stateless API pattern described"
  ],
  "files": [
    {{
      "path": "relative/path/file.ext",
      "description": "one-line purpose",
      "type": "source|test|config|docs|infra",
      "component": "backend|frontend|infra|test|docs|shared",
      "estimated_loc": 80,
      "imports_from": ["other/file.ext"]
    }}
  ],
  "batches": [
    {{
      "id": 1,
      "reason": "Foundation - shared utilities, no internal dependencies",
      "estimated_total_loc": 420,
      "files": ["config.py", "utils/db.py"]
    }}
  ]
}}"""

_PASS1_FALLBACK = """\
{clarification_block}\
List ALL files for this project. Fill in every component gap - if a component is mentioned \
but not detailed, infer standard tech and add all its files.
Architecture: {arch_json}
LOC budget per batch: {loc_budget}
MANDATORY: requirements.txt/package.json, README.md, Dockerfile, docker-compose.yml, \
.env.example, Makefile, test files for every major component.
Return ONLY valid JSON:
{{"project_name":"...","tech_stack":"...","language":"...","components_found":[],"assumptions":[],"files":[{{"path":"...","description":"...","type":"source","component":"backend","estimated_loc":100,"imports_from":[]}}],"batches":[{{"id":1,"reason":"...","estimated_total_loc":400,"files":["..."]}}]}}"""

_PASS2_SYSTEM = (
    "You are a software architect. "
    "Generate precise API contracts for shared modules. "
    "Output valid JSON only — no markdown, no prose."
)

_PASS2_PROMPT = """\
Generate API contracts for the shared files listed below.
These files are imported by other files, so their exports must be precisely defined.

PROJECT : {project_name}
STACK   : {tech_stack}

SHARED FILES NEEDING CONTRACTS:
{shared_files}

ARCHITECTURE CONTEXT:
{arch_summary}

For each file output its complete exports: functions with typed params and return types,
classes with key methods, and important module-level constants.

Output ONLY valid JSON (no fences):
{{
  "contracts": {{
    "utils/db.py": {{
      "exports": [
        {{"name": "get_connection", "kind": "function",
          "params": ["url: str"], "returns": "Connection"}},
        {{"name": "DatabasePool", "kind": "class",
          "methods": [
            {{"name": "__init__", "params": ["url: str", "pool_size: int = 5"], "returns": "None"}},
            {{"name": "acquire", "params": [], "returns": "Connection"}}
          ]}}
      ]
    }}
  }}
}}"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _strip_to_json(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("```"):
        m = re.search(r"```[\w]*\n?(.*?)```", raw, re.DOTALL)
        if m:
            return m.group(1).strip()
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        return raw[start:end + 1]
    return raw


def _arch_summary(arch_json: str) -> str:
    try:
        data = json.loads(arch_json)
        arch = data.get("architecture", {})
        priority = ["executive_summary", "tech_stack", "components", "general",
                    "a._executive_summary", "d._detailed_technical_design"]
        keep = {k: arch[k][:500] for k in priority if k in arch}
        if not keep:
            keep = {k: str(v)[:500] for k, v in list(arch.items())[:3]}
        return json.dumps(keep, ensure_ascii=False, separators=(",", ":"))[:4000]
    except Exception:
        return arch_json[:4000]


def _shared_file_paths(skeleton: dict) -> Set[str]:
    """Return paths of files imported by at least one other file in the project."""
    imported: Set[str] = set()
    for f in skeleton.get("files", []):
        for imp in f.get("imports_from", []):
            imported.add(imp)
    return imported


# ── Main entry point ──────────────────────────────────────────────────────────

def generate_skeleton(
    client: DeepSeekClient,
    arch_json: str,
    log: Callable[[str], None],
    clarifications: Optional[str] = None,
) -> dict:
    """
    Two-pass skeleton generation.
    Returns a dict with keys: project_name, tech_stack, language, components_found,
    assumptions, files, batches, contracts.
    Raises RuntimeError if pass 1 fails completely.
    """
    cblock = ""
    if clarifications:
        cblock = (
            "=" * 60 + "\n"
            "MANDATORY USER REQUIREMENTS — incorporate into every decision:\n"
            f"{clarifications}\n"
            "=" * 60 + "\n\n"
        )

    # ── Pass 1: component gap analysis + file list + LOC estimates + batch plan ─
    log("🏗️  Skeleton Pass 1 — gap analysis, planning files and batches...")
    skeleton: dict = {}

    for attempt, tmpl in enumerate([_PASS1_PROMPT, _PASS1_FALLBACK], 1):
        user_msg = tmpl.format(
            clarification_block=cblock,
            arch_json=arch_json,
            loc_budget=LOC_BUDGET_PER_BATCH,
        )
        try:
            raw = client.call(_PASS1_SYSTEM, user_msg)
        except RuntimeError as exc:
            log(f"   ⚠️  Pass 1 error: {exc}")
            if attempt == 2:
                raise
            continue

        try:
            skeleton = json.loads(_strip_to_json(raw))
            break
        except json.JSONDecodeError as exc:
            log(f"   ⚠️  Pass 1 JSON error: {exc}")
            if attempt == 2:
                raise RuntimeError(
                    f"Skeleton pass 1 failed after 2 attempts.\nLast response: {raw[:300]}"
                )

    files   = skeleton.get("files", [])
    batches = skeleton.get("batches", [])
    log(f"   Project    : {skeleton.get('project_name', 'unknown')}")
    log(f"   Stack      : {skeleton.get('tech_stack', 'unknown')}")
    components = skeleton.get('components_found', [])
    if components:
        log(f"   Components : {', '.join(components)}")
    log(f"   Files      : {len(files)}  ->  {len(batches)} batches")

    for assumption in skeleton.get("assumptions", []):
        log(f"   ✦ {assumption}")

    # ── Pass 2: contracts for shared files only ───────────────────────────────
    shared_paths = _shared_file_paths(skeleton)
    if not shared_paths:
        log("   No shared files — skipping contract pass.")
        skeleton["contracts"] = {}
        return skeleton

    log(f"🔗  Skeleton Pass 2 — contracts for {len(shared_paths)} shared files...")
    file_map = {f["path"]: f for f in files}
    shared_lines = [
        f"- {p}  ({file_map.get(p, {}).get('description', '')})"
        for p in sorted(shared_paths)
    ]

    user_msg = _PASS2_PROMPT.format(
        project_name=skeleton.get("project_name", "project"),
        tech_stack=skeleton.get("tech_stack", ""),
        shared_files="\n".join(shared_lines),
        arch_summary=_arch_summary(arch_json),
    )
    try:
        raw = client.call(_PASS2_SYSTEM, user_msg)
        contracts_data = json.loads(_strip_to_json(raw))
        skeleton["contracts"] = contracts_data.get("contracts", {})
        log(f"   Contracts ready for {len(skeleton['contracts'])} files.")
    except Exception as exc:
        log(f"   ⚠️  Contract pass failed: {exc} — proceeding without contracts.")
        skeleton["contracts"] = {}

    return skeleton


# ── Contract injection helper (used by generate.py) ──────────────────────────

def contracts_for_batch(skeleton: dict, batch_file_paths: List[str]) -> str:
    """
    Returns a compact, human-readable contract block containing ONLY the contracts
    that the given batch's files actually import from. Empty string if none needed.
    """
    contracts = skeleton.get("contracts", {})
    if not contracts:
        return ""

    file_imports: dict = {
        f["path"]: f.get("imports_from", [])
        for f in skeleton.get("files", [])
    }

    needed: Set[str] = set()
    for path in batch_file_paths:
        for imp in file_imports.get(path, []):
            if imp in contracts:
                needed.add(imp)

    if not needed:
        return ""

    lines = [
        "FILE CONTRACTS — use these exact signatures, do not invent alternatives:",
        "",
    ]
    for path in sorted(needed):
        contract = contracts[path]
        lines.append(f"{path}:")
        for exp in contract.get("exports", []):
            kind = exp.get("kind", "function")
            name = exp["name"]
            if kind == "function":
                params = ", ".join(exp.get("params", []))
                ret = exp.get("returns", "None")
                lines.append(f"  def {name}({params}) -> {ret}")
            elif kind == "class":
                lines.append(f"  class {name}:")
                for meth in exp.get("methods", []):
                    mp = ", ".join(meth.get("params", []))
                    mr = meth.get("returns", "None")
                    lines.append(f"    def {meth['name']}({mp}) -> {mr}")
            else:
                vtype = exp.get("value_type", "Any")
                lines.append(f"  {name}: {vtype}")
        lines.append("")

    return "\n".join(lines)
