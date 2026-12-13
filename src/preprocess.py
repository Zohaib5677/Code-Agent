import re
import json
from pathlib import Path
from typing import Dict, Optional

# Hard caps to bound input tokens in the plan call.
# 12,000 chars ≈ 3,000 tokens → plan input stays under ~3,500 tokens total.
_MAX_SECTION_CHARS = 4_000
_MAX_ARCH_JSON_CHARS = 24_000


def _strip_md(text: str) -> str:
    # Preserve code block content but remove fences
    text = re.sub(r"```[\w]*\n?(.*?)```", r"\1", text, flags=re.DOTALL)
    # Remove inline code ticks
    text = re.sub(r"`([^`]+)`", r"\1", text)
    # Remove bold/italic markers
    text = re.sub(r"[*_]{1,2}([^*_\n]+)[*_]{1,2}", r"\1", text)
    # Remove images
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    # Keep link text, discard URL
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    # Remove HTML comments and tags
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    # Collapse whitespace
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_sections(text: str) -> Dict[str, str]:
    sections: Dict[str, str] = {}
    heading = "general"
    lines: list = []
    for line in text.split("\n"):
        m = re.match(r"^#{1,4}\s+(.+)", line)
        if m:
            if lines:
                body = "\n".join(lines).strip()
                if body:
                    sections[heading] = body[:_MAX_SECTION_CHARS]
            heading = m.group(1).strip().lower().replace(" ", "_")[:60]
            lines = []
        else:
            lines.append(line)
    if lines:
        body = "\n".join(lines).strip()
        if body:
            sections[heading] = body[:_MAX_SECTION_CHARS]
    return sections


def _extract_plantuml(text: str) -> Dict[str, str]:
    blocks = re.findall(r"@startuml\s*(\w*)(.*?)@enduml", text, re.DOTALL | re.IGNORECASE)
    result: Dict[str, str] = {}
    for i, (name, body) in enumerate(blocks):
        key = name.strip() or f"diagram_{i+1}"
        result[key] = body.strip()
    return result


def to_compact_json(files: Dict[str, Optional[Path]]) -> str:
    """
    Convert architecture markdown files into a compact JSON string for the LLM.
    Strips markdown noise, extracts sections and PlantUML diagrams.
    Hard-capped at _MAX_ARCH_JSON_CHARS to keep plan call input tokens bounded.
    """
    result: dict = {}

    arch_path = files.get("arch")
    if arch_path:
        try:
            raw = arch_path.read_text(encoding="utf-8", errors="ignore")
            stripped = _strip_md(raw)
            result["architecture"] = _extract_sections(stripped)
        except Exception as e:
            result["architecture"] = {"error": str(e)}

    views_path = files.get("views")
    if views_path:
        try:
            raw = views_path.read_text(encoding="utf-8", errors="ignore")
            diagrams = _extract_plantuml(raw)
            if diagrams:
                result["diagrams"] = diagrams
            else:
                # No PlantUML found — include stripped text (truncated)
                result["views"] = _strip_md(raw)[:4000]
        except Exception as e:
            result["views"] = {"error": str(e)}

    output = json.dumps(result, ensure_ascii=False, separators=(",", ":"))

    # Hard cap: trim to prevent runaway input costs on large documents.
    # Truncate at a JSON-safe boundary (last complete top-level value).
    if len(output) > _MAX_ARCH_JSON_CHARS:
        output = output[:_MAX_ARCH_JSON_CHARS]
        # Ensure it's still valid JSON by re-parsing the trimmed string
        # as a fallback, re-serialize with only the arch sections present.
        try:
            json.loads(output + "}")  # cheap probe
            output = output + "}"
        except Exception:
            # Rebuild safely from the already-capped sections
            arch_data = result.get("architecture", {})
            safe: dict = {"architecture": {}}
            budget = _MAX_ARCH_JSON_CHARS
            for k, v in arch_data.items():
                entry = json.dumps({k: v}, ensure_ascii=False, separators=(",", ":"))
                if budget - len(entry) > 10:
                    safe["architecture"][k] = v
                    budget -= len(entry)
                else:
                    break
            output = json.dumps(safe, ensure_ascii=False, separators=(",", ":"))

    return output
