import ast
import json
import re
from pathlib import Path
from typing import Callable, List, Optional

try:
    import yaml as _yaml
    _HAS_YAML = True
except ImportError:
    _HAS_YAML = False

_FIX_SYSTEM = "You are a code corrector. Fix the file shown and return ONLY the corrected content — no markdown fences, no explanation."


def _validate(path: Path) -> Optional[str]:
    """Return an error string if the file has a real syntax problem, else None."""
    ext = path.suffix.lower()
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as e:
        return str(e)

    if ext == ".json":
        try:
            json.loads(text)
        except json.JSONDecodeError as e:
            return str(e)

    elif ext == ".py":
        try:
            ast.parse(text)
        except SyntaxError as e:
            return str(e)

    elif ext in (".yaml", ".yml") and _HAS_YAML:
        try:
            # safe_load_all handles multi-document YAML (--- separators)
            # which is valid and common in Kubernetes manifests
            list(_yaml.safe_load_all(text))
        except _yaml.YAMLError as e:
            return str(e)

    # JS/TS/SQL — skip: too hard to validate locally without a runtime
    return None


def _local_fix(path: Path, error: str) -> bool:
    """Attempt a local fix without any API call. Returns True if fixed."""
    ext = path.suffix.lower()
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return False

    fixed = text

    # Strip accidental markdown fences (applies to any type)
    if fixed.strip().startswith("```"):
        m = re.search(r"```[\w]*\n?(.*?)```", fixed, re.DOTALL)
        if m:
            fixed = m.group(1).strip()

    if ext == ".json":
        # Remove trailing commas before } or ]
        fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
        try:
            json.loads(fixed)
            path.write_text(fixed, encoding="utf-8")
            return True
        except Exception:
            pass

    elif ext == ".py":
        try:
            ast.parse(fixed)
            path.write_text(fixed, encoding="utf-8")
            return True
        except SyntaxError:
            pass

    return False


def fix_all(
    files: List[Path],
    client,
    log: Callable[[str], None],
) -> None:
    """Validate every generated file; fix locally first, API only as last resort."""
    for f in files:
        err = _validate(f)
        if err is None:
            continue

        log(f"⚠️  Syntax error in {f.name}: {err[:80]}")

        if _local_fix(f, err):
            log(f"   🔧 Fixed locally: {f.name}")
            continue

        # API fallback — costs tokens, use sparingly
        log(f"   🤖 API fix for {f.name}...")
        try:
            text = f.read_text(encoding="utf-8")
            fix_prompt = (
                f"This {f.suffix} file has a syntax error:\n{err}\n\n"
                f"Return ONLY the corrected file content:\n\n{text}"
            )
            fixed_text = client.call(_FIX_SYSTEM, fix_prompt)
            if fixed_text.strip():
                ft = fixed_text.strip()
                if ft.startswith("```"):
                    m = re.search(r"```[\w]*\n?(.*?)```", ft, re.DOTALL)
                    if m:
                        ft = m.group(1).strip()
                f.write_text(ft, encoding="utf-8")
                log(f"   ✅ API fix applied: {f.name}")
        except Exception as e:
            log(f"   ❌ Could not fix {f.name}: {e}")
