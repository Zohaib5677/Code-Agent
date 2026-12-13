import json
import re
from typing import Callable, Optional

from api import DeepSeekClient, PLANNER_SYSTEM

_PLAN_USER_TMPL = """\
{clarification_block}
Analyze this architecture documentation and produce a complete file plan.

ARCHITECTURE:
{arch_json}

Rules:
1. COVERAGE FIRST — identify every major component/service/module. \
Each must have at least one file before any component gets a second file.
2. MANDATORY — every plan must include:
   - Dependency manifest: package.json OR requirements.txt (match the tech stack)
   - README.md
   - Dockerfile per service (if the architecture mentions containers or deployment)
   - At least one test file per major component/service
   - Frontend/UI source files IF a web or desktop UI was specified in the architecture or clarifications
3. Plan as many files as the project genuinely needs — do NOT cut files to hit an \
arbitrary number. A large microservices project may need 70+ files; a simple \
single-service app may need 15. Let the architecture drive the count.
4. Order files by importance: entry points and core domain logic first, \
shared utilities next, tests last. This ensures the most critical code is \
always generated even if a budget limit is reached.
5. Skip: lock files (package-lock.json, yarn.lock), generated files, IDE configs.

Respond with ONLY valid JSON — no markdown fences, no text before or after:
{{
  "project_name": "...",
  "tech_stack": "...",
  "language": "...",
  "files": [
    {{"path": "relative/path/file.ext", "description": "one-line purpose", "type": "source|test|config|docs|infra"}}
  ]
}}"""

_PLAN_USER_FALLBACK = """\
{clarification_block}
List the most important files for this project as JSON. \
Ensure every component has at least one file, and always include \
package.json or requirements.txt, README.md, Dockerfile, and test files. \
Plan as many files as the architecture needs — small project: ~15, \
large microservices project: 60-80+.
Architecture: {arch_json}
Return ONLY: {{"project_name":"...","tech_stack":"...","language":"...","files":[{{"path":"...","description":"...","type":"source"}}]}}"""


def _strip_fences(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("```"):
        m = re.search(r"```[\w]*\n?(.*?)```", raw, re.DOTALL)
        if m:
            return m.group(1).strip()
    start = raw.find("{")
    end   = raw.rfind("}")
    if start != -1 and end > start:
        return raw[start : end + 1]
    return raw


def generate_plan(
    client: DeepSeekClient,
    arch_json: str,
    log: Callable[[str], None],
    clarifications: Optional[str] = None,
) -> dict:
    # Inject clarifications as a highly visible block at the top of the prompt
    if clarifications:
        cblock = (
            "=" * 60 + "\n"
            "MANDATORY USER REQUIREMENTS — incorporate into every decision:\n"
            f"{clarifications}\n"
            "=" * 60 + "\n\n"
        )
    else:
        cblock = ""

    templates = [_PLAN_USER_TMPL, _PLAN_USER_FALLBACK]
    for attempt, tmpl in enumerate(templates, 1):
        log(f"📋 Call 1/2 — generating file plan (attempt {attempt})...")
        user_msg = tmpl.format(
            arch_json=arch_json,
            clarification_block=cblock,
        )
        try:
            raw = client.call(PLANNER_SYSTEM, user_msg)
        except RuntimeError as exc:
            log(f"⚠️  API error: {exc}")
            if attempt == len(templates):
                raise
            continue

        preview = raw[:160].replace("\n", " ")
        log(f"   Preview: {preview!r}")

        try:
            plan = json.loads(_strip_fences(raw))
        except json.JSONDecodeError as exc:
            log(f"⚠️  JSON parse error: {exc}")
            if attempt == len(templates):
                raise RuntimeError(
                    f"File plan failed after {attempt} attempts.\nLast response: {raw[:400]}"
                )
            continue

        log(f"   Project : {plan.get('project_name', 'unknown')}")
        log(f"   Stack   : {plan.get('tech_stack', 'unknown')}")
        log(f"   Files   : {len(plan.get('files', []))}")
        return plan

    raise RuntimeError("File plan generation failed.")
