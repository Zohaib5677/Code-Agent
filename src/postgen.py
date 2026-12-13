"""
Post-generation step: scan the written files locally, then make ONE cheap API call
to produce the infrastructure files that need to know the whole project first:
  - package.json  OR  requirements.txt
  - .env.example
  - docker-compose.yml
  - Makefile
"""
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set

from api import DeepSeekClient
from generate import parse_files

# ── Built-in module lists (excluded from dependency manifest) ─────────────────

_NODE_BUILTINS: Set[str] = {
    'assert', 'buffer', 'child_process', 'cluster', 'console', 'constants',
    'crypto', 'dgram', 'dns', 'domain', 'events', 'fs', 'http', 'http2',
    'https', 'module', 'net', 'os', 'path', 'perf_hooks', 'process',
    'querystring', 'readline', 'repl', 'stream', 'string_decoder', 'timers',
    'tls', 'tty', 'url', 'util', 'v8', 'vm', 'worker_threads', 'zlib',
}
# "node:*" prefix variants
_NODE_BUILTINS.update({f"node:{m}" for m in _NODE_BUILTINS})

_PYTHON_BUILTINS: Set[str] = {
    'os', 'sys', 'json', 're', 'math', 'datetime', 'time', 'random',
    'collections', 'itertools', 'functools', 'pathlib', 'typing', 'abc',
    'io', 'logging', 'threading', 'multiprocessing', 'subprocess', 'socket',
    'struct', 'hashlib', 'hmac', 'base64', 'copy', 'enum', 'dataclasses',
    'contextlib', 'traceback', 'inspect', 'importlib', 'ast', 'configparser',
    'argparse', 'unittest', 'shutil', 'glob', 'tempfile', 'signal', 'gc',
    'warnings', 'string', 'textwrap', 'pprint', 'types', 'weakref', 'queue',
    'asyncio', 'concurrent', 'http', 'urllib', 'email', 'html', 'xml',
    'csv', 'sqlite3', 'decimal', 'fractions', 'statistics', 'uuid', 'builtins',
    'keyword', 'token', 'tokenize', 'dis', 'platform', 'getpass', 'secrets',
}

# ── API prompt ────────────────────────────────────────────────────────────────

_POSTGEN_SYSTEM = (
    "You are a senior DevOps engineer. Generate production-ready infrastructure files "
    "for a software project using ONLY <file path=\"...\">content</file> blocks. No prose."
)

_POSTGEN_PROMPT = """\
Generate missing infrastructure files for this project using the scan data below.

PROJECT  : {project_name}
STACK    : {tech_stack}

SERVICES (Dockerfiles found — build contexts are relative to project root):
{services}

EXTERNAL PACKAGES USED (scanned from every source file):
{packages}

ENVIRONMENT VARIABLES REFERENCED (scanned from every source file):
{env_vars}

PORT ASSIGNMENTS DETECTED:
{ports}

Generate ALL four files using ONLY <file path="...">content</file> format.
Start immediately with <file — zero preamble.

FILE 1 — {dep_manifest}
  Include every package listed above at a sensible stable semver version.
  For package.json: include "scripts" (start, dev, test, build) and "engines".

FILE 2 — .env.example
  One line per env var: VAR=placeholder_value  # comment describing what it is
  Group by service. Never use real secrets — use descriptive placeholders.

FILE 3 — docker-compose.yml
  - Wire ALL services above with correct build context paths.
  - Add infrastructure containers: postgres, redis, rabbitmq (only if referenced).
  - Fix any port conflicts (assign unique host ports).
  - Add healthchecks, depends_on, restart: unless-stopped.
  - Use env_file: .env for all services.

FILE 4 — Makefile
  Targets: install, dev, start, stop, restart, logs, test, migrate, clean.
  Use tabs for indentation. Keep commands simple and cross-platform where possible.

End after the last </file>."""


# ── Local scanners (zero API cost) ───────────────────────────────────────────

def _pkg_name(raw: str) -> Optional[str]:
    """Extract the package name from a require/import path. Returns None for local/builtin."""
    raw = raw.strip()
    if not raw or raw[0] in ('.', '/'):
        return None
    if raw.startswith('@'):
        parts = raw.split('/')
        pkg = '/'.join(parts[:2]) if len(parts) >= 2 else raw
    else:
        pkg = raw.split('/')[0]
    return pkg or None


def _scan_js_packages(files: List[Path]) -> Set[str]:
    patterns = [
        re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)"""),
        re.compile(r"""from\s+['"]([^'"]+)['"']"""),
        re.compile(r"""import\s*\(\s*['"]([^'"]+)['"]\s*\)"""),
    ]
    pkgs: Set[str] = set()
    for f in files:
        try:
            text = f.read_text(encoding='utf-8', errors='ignore')
            for pat in patterns:
                for m in pat.finditer(text):
                    pkg = _pkg_name(m.group(1))
                    if pkg and pkg not in _NODE_BUILTINS:
                        pkgs.add(pkg)
        except Exception:
            pass
    return pkgs


def _scan_py_packages(files: List[Path]) -> Set[str]:
    pat = re.compile(r'^(?:import|from)\s+([\w]+)', re.MULTILINE)
    pkgs: Set[str] = set()
    for f in files:
        try:
            text = f.read_text(encoding='utf-8', errors='ignore')
            for m in pat.finditer(text):
                pkg = m.group(1)
                if pkg not in _PYTHON_BUILTINS:
                    pkgs.add(pkg)
        except Exception:
            pass
    return pkgs


def _scan_env_vars(files: List[Path]) -> Set[str]:
    patterns = [
        re.compile(r'process\.env\.([A-Z][A-Z0-9_]+)'),
        re.compile(r"""os\.environ(?:\.get)?\s*\[\s*['"]([A-Z][A-Z0-9_]+)['"]"""),
        re.compile(r"""os\.getenv\s*\(\s*['"]([A-Z][A-Z0-9_]+)['"]"""),
    ]
    env_vars: Set[str] = set()
    for f in files:
        try:
            text = f.read_text(encoding='utf-8', errors='ignore')
            for pat in patterns:
                env_vars.update(m.group(1) for m in pat.finditer(text))
        except Exception:
            pass
    return env_vars


def _scan_services(output_dir: Path) -> List[Dict]:
    """Find Dockerfiles → infer service name, build context, and listening port."""
    services = []
    port_pat = re.compile(r'(?:process\.env\.\w*PORT\w*\s*\|\|\s*|PORT\s*=\s*)(\d{3,5})')

    for dockerfile in sorted(output_dir.rglob('Dockerfile*')):
        svc_dir = dockerfile.parent
        name = svc_dir.name
        context = str(svc_dir.relative_to(output_dir)).replace('\\', '/')

        port = None
        for entry_name in ('index.js', 'server.js', 'app.js', 'main.py',
                            'src/index.js', 'src/server.js', 'src/app.js', 'src/main.py'):
            entry = svc_dir / entry_name
            if entry.exists():
                try:
                    m = port_pat.search(entry.read_text(encoding='utf-8', errors='ignore'))
                    if m:
                        port = int(m.group(1))
                        break
                except Exception:
                    pass

        services.append({'name': name, 'context': context, 'port': port,
                         'dockerfile': str(dockerfile.relative_to(output_dir)).replace('\\', '/')})
    return services


def _detect_port_issues(services: List[Dict]) -> List[str]:
    seen: Dict[int, str] = {}
    lines = []
    for svc in services:
        p = svc.get('port')
        if p:
            if p in seen:
                lines.append(f"{svc['name']}: port {p}  ⚠️ CONFLICT with {seen[p]} — assign a new port")
            else:
                seen[p] = svc['name']
                lines.append(f"{svc['name']}: port {p}")
        else:
            lines.append(f"{svc['name']}: port unknown — assign one")
    return lines


# ── Main entry point ──────────────────────────────────────────────────────────

def run_postgen(
    client: DeepSeekClient,
    output_dir: Path,
    plan: dict,
    log: Callable[[str], None],
) -> List[Path]:
    """
    Scan generated files locally, then make ONE API call to produce
    package.json/.env.example/docker-compose.yml/Makefile.
    Returns list of written paths.
    """
    log("🔎 Post-gen: scanning generated files for infrastructure data...")

    all_files = [
        f for f in output_dir.rglob('*')
        if f.is_file() and not f.name.startswith('_') and f.suffix != '.txt'
    ]

    js_files = [f for f in all_files if f.suffix in ('.js', '.ts', '.jsx', '.tsx')]
    py_files = [f for f in all_files if f.suffix == '.py']

    language = plan.get('language', '').lower()
    is_python = 'python' in language or len(py_files) > len(js_files)

    packages = _scan_py_packages(py_files) if is_python else _scan_js_packages(js_files)
    env_vars  = _scan_env_vars(all_files)
    services  = _scan_services(output_dir)
    port_lines = _detect_port_issues(services)

    log(f"   Services : {len(services)}  |  Packages : {len(packages)}  |  Env vars : {len(env_vars)}")

    if not services and not packages and not env_vars:
        log("   Nothing actionable found — skipping post-gen.")
        return []

    dep_manifest = 'requirements.txt' if is_python else 'package.json'

    services_str = "\n".join(
        f"  - {s['name']}  (context: {s['context']})"
        for s in services
    ) or "  (none detected)"

    packages_str = "\n".join(f"  - {p}" for p in sorted(packages)) or "  (none)"
    env_vars_str = "\n".join(f"  - {v}" for v in sorted(env_vars)) or "  (none)"
    ports_str    = "\n".join(f"  - {l}" for l in port_lines)        or "  (none detected)"

    user_msg = _POSTGEN_PROMPT.format(
        project_name=plan.get('project_name', 'project'),
        tech_stack=plan.get('tech_stack', plan.get('language', 'unknown')),
        services=services_str,
        packages=packages_str,
        env_vars=env_vars_str,
        ports=ports_str,
        dep_manifest=dep_manifest,
    )

    log(f"🔧 Generating {dep_manifest} · .env.example · docker-compose.yml · Makefile...")
    try:
        raw = client.call(_POSTGEN_SYSTEM, user_msg, max_tokens=6000)
    except Exception as exc:
        log(f"   ⚠️  Post-gen API call failed: {exc}")
        return []

    pairs = parse_files(raw, 4)
    if not pairs:
        log("   ⚠️  Could not parse post-gen response — skipping.")
        return []

    written: List[Path] = []
    for rel_path, content in pairs:
        target = output_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
        written.append(target)
        log(f"✍️  {rel_path}  ({len(content.splitlines())} lines)")

    return written
