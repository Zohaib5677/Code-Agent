import json
import re
from typing import Callable, List

from api import DeepSeekClient

_CLARIFY_SYSTEM = (
    "You are a software architect. Identify missing or ambiguous information "
    "in architecture docs before code generation. Output JSON only — no prose."
)

_CLARIFY_PROMPT = """\
Review this architecture documentation. Identify what is MISSING or UNCLEAR \
that would prevent generating a complete, runnable software project.

ARCHITECTURE:
{arch_json}

Output JSON only:
{{
  "questions": [
    {{
      "id": 1,
      "question": "Brief question about the gap",
      "options": ["1. Option A", "2. Option B", "3. Option C", "4. Custom (specify)"]
    }}
  ]
}}

Rules:
- Max 6 questions. Only ask about genuinely missing or ambiguous things.
- If a web-based app is described but no frontend tech stack is defined, MUST ask about it.
- If auth is mentioned but mechanism is unclear, ask.
- If nothing is unclear, return {{"questions": []}}
- Output ONLY valid JSON."""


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


def get_clarifications(
    client: DeepSeekClient,
    arch_json: str,
    log: Callable[[str], None],
) -> List[dict]:
    """Returns list of question dicts [{id, question, options}], or [] if nothing to clarify."""
    log("🔍 Analyzing architecture for gaps and missing components...")
    prompt = _CLARIFY_PROMPT.format(arch_json=arch_json[:6000])
    try:
        raw = client.call(_CLARIFY_SYSTEM, prompt, max_tokens=800)
    except Exception as exc:
        log(f"   ⚠️  Clarification skipped: {exc}")
        return []

    try:
        data = json.loads(_strip_to_json(raw))
        questions = data.get("questions", [])
        if questions:
            log(f"   Found {len(questions)} gap(s) — asking for clarification before generating.")
        else:
            log("   Architecture looks complete — proceeding to plan.")
        return questions
    except Exception:
        log("   ⚠️  Could not parse clarification response — proceeding without.")
        return []


def build_clarification_note(questions: List[dict], answers: str) -> str:
    """
    Returns a plain-text clarification block that can be injected prominently
    into both the plan prompt and each generation batch prompt.
    """
    lines = ["User has provided the following clarifications (MUST be reflected in every file):"]
    for q in questions:
        lines.append(f"  Q: {q['question']}")
    lines.append(f"  Answers: {answers}")
    return "\n".join(lines)
