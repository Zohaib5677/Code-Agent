from pathlib import Path
from typing import Dict, Optional

# Keywords that indicate a file is an architecture description document
_ARCH_KW = [
    "architecture", "component", "microservice", "deployment", "tech stack",
    "requirements", "nfr", "asr", "fr-", "executive summary", "tradeoff",
    "scalab", "security", "api contract", "data model", "observability",
    "kubernetes", "docker", "database", "migration", "openapi",
]

# Keywords that indicate a file contains UML / diagram descriptions
_VIEW_KW = [
    "@startuml", "@enduml", "plantuml", "participant", "usecase", "actor",
    "class diagram", "sequence", "deployment diagram", "component diagram",
    "state diagram", "activity diagram", "package diagram", "container diagram",
    "logicview", "processview", "physicalview", "scenarioview",
]


def _score(text: str, keywords: list) -> int:
    lower = text.lower()
    return sum(lower.count(kw) for kw in keywords)


def find_arch_files(folder: Path) -> Dict[str, Optional[Path]]:
    """
    Scan folder (top-level + one level deep) for markdown files and return
    {"arch": Path, "views": Path | None} for the best matching pair.
    Excludes anything under a 'generated' directory.
    """
    md_files = []
    for f in folder.rglob("*.md"):
        # Skip files inside the generated output directory
        if "generated" in [p.name.lower() for p in f.parents]:
            continue
        md_files.append(f)

    if not md_files:
        return {}

    scored = []
    for f in md_files:
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        scored.append((f, _score(text, _ARCH_KW), _score(text, _VIEW_KW)))

    if not scored:
        return {}

    best_arch = max(scored, key=lambda x: x[1])
    best_view = max(scored, key=lambda x: x[2])

    result: Dict[str, Optional[Path]] = {"arch": best_arch[0]}
    if best_view[0] != best_arch[0] and best_view[2] > 2:
        result["views"] = best_view[0]
    else:
        result["views"] = None

    return result
