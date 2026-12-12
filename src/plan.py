import json
import re
from typing import Callable

from api import DeepSeekClient, PLANNER_SYSTEM

MAX_FILES = 25   # hard cap — keeps generation cost predictable

_PLAN_USER_TMPL = """\
Analyze this architecture documentation and produce a file plan.

ARCHITECTURE:
{arch_json}

Rules:
- Maximum {max_files} files total. Prioritise: entry points, core domain logic, \
shared utilities, one representative test per service, Dockerfile, SQL schema, \
k8s deployment manifest, README.
- Skip: lock files, generated files, IDE configs, duplicate configs.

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
List the {max_files} most important files for this project as JSON.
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
) -> dict:
    templates = [_PLAN_USER_TMPL, _PLAN_USER_FALLBACK]
    for attempt, tmpl in enumerate(templates, 1):
        log(f"📋 Call 1/2 — generating file plan (attempt {attempt})...")
        user_msg = tmpl.format(arch_json=arch_json, max_files=MAX_FILES)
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

        # Enforce hard cap
        files = plan.get("files", [])
        if len(files) > MAX_FILES:
            plan["files"] = files[:MAX_FILES]
            log(f"   (truncated to {MAX_FILES} files)")

        log(f"   Project : {plan.get('project_name', 'unknown')}")
        log(f"   Stack   : {plan.get('tech_stack', 'unknown')}")
        log(f"   Language: {plan.get('language', 'unknown')}")
        log(f"   Files   : {len(plan.get('files', []))}")
        return plan

    raise RuntimeError("File plan generation failed.")
