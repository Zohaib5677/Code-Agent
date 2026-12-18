import re
import time
import threading
from pathlib import Path
from typing import Callable, List, Optional, Set, Tuple

from api import DeepSeekClient, GENERATOR_SYSTEM
from skeleton import contracts_for_batch

MAX_TOKENS_PER_BATCH = 16_000
BATCH_DELAY          = 1.5
TOKENS_PER_LOC       = 7    # conservative: tokens-per-line used for dynamic max_tokens
MIN_BATCH_TOKENS     = 4_000

# Fallback batch size when no skeleton batch plan is available
_FALLBACK_BATCH_SIZE = 8

_BATCH_USER_TMPL = """\
{clarification_block}\
{contract_block}\
Generate ONLY the {n} files listed below for the {project_name} project.
Language/stack: {tech_stack}.

Full project file list (path — purpose, for correct imports and cross-file consistency):
{full_plan_paths}

Architecture document (follow ALL endpoint specs, schemas, and contracts exactly):
{arch_json}

GENERATION RULES:
- Implement EVERY file completely — no TODOs, no placeholders, no truncation.
- Use ONLY the imports that exist in the full file list above or 3rd-party packages.
- Implement endpoints, schemas, and data models exactly as defined in the architecture document above.
- For infrastructure files (Dockerfile, docker-compose.yml, Makefile, .env.example,
  requirements.txt, package.json): generate complete, production-ready content.
- For README.md: include project title, tech stack, full directory structure, and
  setup instructions.
- If a file is a test: write real assertions, not empty stubs.

FILES TO GENERATE — produce ALL {n}, in order:
{file_list}

Start your response with the first <file tag. End after the last </file>. Nothing else."""


# ── File-block parsers ────────────────────────────────────────────────────────

def _extract_xml(text: str) -> List[Tuple[str, str]]:
    return [
        (m.group(1).strip(), m.group(2).strip())
        for m in re.finditer(
            r'<file\s+path=["\']([^"\'>\n]+)["\'][^>]*>(.*?)</file>',
            text, re.DOTALL,
        )
    ]

def _extract_md_headers(text: str) -> List[Tuple[str, str]]:
    return [
        (m.group(1).strip(), m.group(2).strip())
        for m in re.compile(
            r'^#{1,4}\s+([\w./\-]+(?:\.[\w]+)+)\s*\n```[\w]*\n(.*?)```',
            re.MULTILINE | re.DOTALL,
        ).finditer(text)
    ]

def _extract_bold_path(text: str) -> List[Tuple[str, str]]:
    return [
        (m.group(1).strip(), m.group(2).strip())
        for m in re.compile(
            r'\*\*([\w./\-]+(?:\.[\w]+)+)\*\*\s*\n```[\w]*\n(.*?)```',
            re.DOTALL,
        ).finditer(text)
    ]

def _extract_comment_path(text: str) -> List[Tuple[str, str]]:
    return [
        (m.group(1).strip(), m.group(2).strip())
        for m in re.compile(
            r'```[\w]*\n(?://|#)\s*([\w./\-]+(?:\.[\w]+)+)\n(.*?)```',
            re.DOTALL,
        ).finditer(text)
    ]

def parse_files(text: str, expected: int) -> List[Tuple[str, str]]:
    best: List[Tuple[str, str]] = []
    for fn in [_extract_xml, _extract_md_headers, _extract_bold_path, _extract_comment_path]:
        result = fn(text)
        if len(result) > len(best):
            best = result
        if len(best) >= max(1, expected * 0.8):
            break
    seen: set = set()
    return [(p, c) for p, c in best if p not in seen and not seen.add(p)]  # type: ignore


# ── Helpers ───────────────────────────────────────────────────────────────────

def _full_plan_paths(plan: dict) -> str:
    lines = []
    for f in plan.get("files", []):
        desc = f.get("description", "").strip()
        if desc:
            lines.append(f"{f['path']}  — {desc}")
        else:
            lines.append(f["path"])
    return "\n".join(lines)


def _dynamic_max_tokens(estimated_total_loc: int) -> int:
    if estimated_total_loc > 0:
        return min(MAX_TOKENS_PER_BATCH, max(MIN_BATCH_TOKENS,
                                             int(estimated_total_loc * TOKENS_PER_LOC)))
    return MAX_TOKENS_PER_BATCH


def _check_format(raw: str) -> bool:
    """Return True if the response looks like valid file-block output."""
    return raw.lstrip().startswith("<file") or "```" in raw or "**" in raw


# ── Batch API call ────────────────────────────────────────────────────────────

def _call_batch(
    client: DeepSeekClient,
    arch_json: str,
    plan: dict,
    batch_files: list,
    log: Callable[[str], None],
    clarifications: Optional[str] = None,
    contract_block: str = "",
    max_tokens: int = MAX_TOKENS_PER_BATCH,
) -> Tuple[List[Tuple[str, str]], str]:
    file_list = "\n".join(
        f"- {f['path']}  ({f.get('description', '')})" for f in batch_files
    )

    cblock = ""
    if clarifications:
        cblock = (
            "=" * 60 + "\n"
            "MANDATORY USER REQUIREMENTS — apply to every file you generate:\n"
            f"{clarifications}\n"
            "=" * 60 + "\n\n"
        )

    # Contracts block (only relevant imports, pre-formatted by skeleton.py)
    formatted_contracts = ""
    if contract_block:
        formatted_contracts = (
            "-" * 60 + "\n"
            + contract_block
            + "-" * 60 + "\n\n"
        )

    user_msg = _BATCH_USER_TMPL.format(
        clarification_block=cblock,
        contract_block=formatted_contracts,
        n=len(batch_files),
        project_name=plan.get("project_name", "project"),
        tech_stack=plan.get("tech_stack", plan.get("language", "")),
        full_plan_paths=_full_plan_paths(plan),
        arch_json=arch_json,
        file_list=file_list,
    )

    collected: list = []
    chars = [0]

    def on_chunk(chunk: str) -> None:
        collected.append(chunk)
        prev = chars[0]
        chars[0] += len(chunk)
        if prev // 5000 < chars[0] // 5000:
            log(f"   ↳ {chars[0]:,} chars received...")

    client.call(GENERATOR_SYSTEM, user_msg, stream_cb=on_chunk, max_tokens=max_tokens)
    full_text = "".join(collected)

    # Format check: if LLM went off-format, return empty to trigger retry
    if not _check_format(full_text):
        log("   ⚠️  Response in unexpected format — retrying batch...")
        return [], full_text

    pairs = parse_files(full_text, len(batch_files))
    return pairs, full_text


# ── Main generation function ──────────────────────────────────────────────────

def generate_files(
    client: DeepSeekClient,
    arch_json: str,
    plan: dict,
    output_dir: Path,
    log: Callable[[str], None],
    stop_event:   Optional[threading.Event] = None,
    pause_event:  Optional[threading.Event] = None,
    resume_event: Optional[threading.Event] = None,
    clarifications: Optional[str] = None,
    skeleton: Optional[dict] = None,
    skip_batch_ids: Optional[Set[int]] = None,
    on_batch_done: Optional[Callable[[int, List[str]], None]] = None,
) -> List[Path]:
    all_files = plan.get("files", [])
    if not all_files:
        log("⚠️  File plan is empty.")
        return []

    # ── Build batch list ──────────────────────────────────────────────────────
    if skeleton and skeleton.get("batches"):
        file_map = {f["path"]: f for f in all_files}
        batches = []
        for sb in skeleton["batches"]:
            batch_files = [file_map[p] for p in sb.get("files", []) if p in file_map]
            if batch_files:
                batches.append({
                    "id": sb["id"],
                    "files": batch_files,
                    "estimated_total_loc": sb.get("estimated_total_loc", 0),
                })
        if not batches:
            # skeleton had batches but none matched plan files — fall back
            batches = [
                {"id": i + 1, "files": all_files[i:i + _FALLBACK_BATCH_SIZE], "estimated_total_loc": 0}
                for i in range(0, len(all_files), _FALLBACK_BATCH_SIZE)
            ]
    else:
        batches = [
            {"id": i + 1, "files": all_files[i:i + _FALLBACK_BATCH_SIZE], "estimated_total_loc": 0}
            for i in range(0, len(all_files), _FALLBACK_BATCH_SIZE)
        ]

    total = len(batches)
    skip_ids: Set[int] = skip_batch_ids or set()
    remaining = total - len(skip_ids)
    log(f"   {len(all_files)} files → {total} batches  ({remaining} remaining)")

    output_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []
    written_paths: set = set()
    skipped: List[str] = []

    for batch in batches:
        bid = batch["id"]

        # ── Skip already-completed batches (resume) ───────────────────────────
        if bid in skip_ids:
            log(f"   ✓ Batch {bid}/{total} already done — skipping")
            continue

        # ── Stop check ────────────────────────────────────────────────────────
        if stop_event and stop_event.is_set():
            log("🛑 Generation stopped by user.")
            break

        # ── Pause check (between batches) ─────────────────────────────────────
        if pause_event and pause_event.is_set():
            if on_batch_done:
                on_batch_done(bid - 1, [str(p) for p in written])
            log("⏸ Paused — click Continue to resume")
            if resume_event:
                resume_event.wait()
                resume_event.clear()
            pause_event.clear()
            log("▶ Resuming...")
            if stop_event and stop_event.is_set():
                log("🛑 Generation stopped by user.")
                break

        if bid > 1 and (bid - 1) not in skip_ids:
            time.sleep(BATCH_DELAY)

        batch_files = batch["files"]
        max_tok = _dynamic_max_tokens(batch["estimated_total_loc"])
        log(f"⚡ Batch {bid}/{total} — {len(batch_files)} files  (max {max_tok:,} tokens)")

        # Targeted contract injection — only what this batch actually imports
        contract_block = ""
        if skeleton:
            batch_paths = [f["path"] for f in batch_files]
            contract_block = contracts_for_batch(skeleton, batch_paths)

        pairs, raw_text = _call_batch(
            client, arch_json, plan, batch_files, log,
            clarifications=clarifications,
            contract_block=contract_block,
            max_tokens=max_tok,
        )

        # ── Retry missing files ───────────────────────────────────────────────
        found_paths = {p for p, _ in pairs}
        missing = [f for f in batch_files if f["path"] not in found_paths]
        if missing and not (stop_event and stop_event.is_set()):
            log(f"   ↻ {len(missing)}/{len(batch_files)} files missing — retrying...")
            time.sleep(BATCH_DELAY)
            retry_pairs, retry_raw = _call_batch(
                client, arch_json, plan, missing, log,
                clarifications=clarifications,
                contract_block=contract_block,
                max_tokens=_dynamic_max_tokens(
                    sum(f.get("estimated_loc", 100) * TOKENS_PER_LOC for f in missing)
                ),
            )
            retry_map = {p: c for p, c in retry_pairs}
            pairs = [(p, retry_map.get(p, c)) for p, c in pairs] + \
                    [(p, c) for p, c in retry_pairs if p not in {pp for pp, _ in pairs}]
            raw_text += "\n---RETRY---\n" + retry_raw

        # ── Write found files ─────────────────────────────────────────────────
        for rel_path, content in pairs:
            if rel_path in written_paths:
                continue
            target = output_dir / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            written.append(target)
            written_paths.add(rel_path)
            log(f"✍️  {rel_path}")

        found_set = {p for p, _ in pairs}
        for f in batch_files:
            if f["path"] not in found_set:
                skipped.append(f["path"])

        if len(pairs) < len(batch_files):
            debug_file = output_dir / f"_debug_batch_{bid}.txt"
            debug_file.write_text(raw_text, encoding="utf-8")
            log(f"   💾 Raw saved → _debug_batch_{bid}.txt")

        # ── Checkpoint after each completed batch ─────────────────────────────
        if on_batch_done:
            on_batch_done(bid, [str(p) for p in written])

    if skipped:
        log("")
        log(f"⚠️  {len(skipped)} files could not be generated:")
        for p in skipped:
            log(f"   • {p}")
        (output_dir / "_missing_files.txt").write_text("\n".join(skipped), encoding="utf-8")
        log("   (list saved to _missing_files.txt)")

    return written
