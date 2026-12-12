import json
from pathlib import Path

_DIR = Path.home() / ".codeagent"
_FILE = _DIR / "config.json"

_DEFAULTS: dict = {
    "api_key": "",
    "last_folder": "",
    "theme": "dark",
}


def _load() -> dict:
    if _FILE.exists():
        try:
            return {**_DEFAULTS, **json.loads(_FILE.read_text(encoding="utf-8"))}
        except Exception:
            pass
    return _DEFAULTS.copy()


def _save(cfg: dict) -> None:
    _DIR.mkdir(parents=True, exist_ok=True)
    _FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def get(key: str, default=None):
    return _load().get(key, default if default is not None else _DEFAULTS.get(key, ""))


def set(key: str, value) -> None:
    cfg = _load()
    cfg[key] = value
    _save(cfg)
