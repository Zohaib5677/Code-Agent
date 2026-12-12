import re
import json
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from api import DeepSeekClient, GENERATOR_SYSTEM

BATCH_SIZE = 8       # files per API call
BATCH_DELAY = 1.5    # seconds between batches (avoids rate-limit on rapid calls)
RETRY_THRESHOLD = 0.6  # retry batch if yield < 60% of expected

_BATCH_USER_TMPL = """\
Generate ONLY the {n} files listed below for the {project_name} project.
Language/stack: {tech_stack}.

Architecture summary:
{arch_summary}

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

def _arch_summary(arch_json: str) -> str:
    try:
        data = json.loads(arch_json)
        arch = data.get("architecture", {})
        priority = ["executive_summary", "tech_stack", "components", "general",
                    "a._executive_summary", "d._detailed_technical_design"]
        keep = {k: arch[k][:300] for k in priority if k in arch}
        if not keep:
            keep = {k: str(v)[:300] for k, v in list(arch.items())[:2]}
        return json.dumps(keep, ensure_ascii=False, separators=(",", ":"))[:1200]
    except Exception:
        return arch_json[:1200]


def _call_batch(
    client: DeepSeekClient,
    arch_json: str,
    plan: dict,
    batch: list,
    log: Callable[[str], None],
) -> Tuple[List[Tuple[str, str]], str]:
    """Single API call for one batch. Returns (pairs, raw_text)."""
    file_list = "\n".join(
        f"- {f['path']}  ({f.get('description', '')})" for f in batch
    )
    user_msg = _BATCH_USER_TMPL.format(
        n=len(batch),
        project_name=plan.get("project_name", "project"),
        tech_stack=plan.get("tech_stack", plan.get("language", "")),
        arch_summary=_arch_summary(arch_json),
        file_list=file_list,
    )

    collected: list = []
    chars = [0]

    def on_chunk(chunk: str) -> None:
        collected.append(chunk)
        prev = chars[0]
        chars[0] += len(chunk)
        # Log at every 5 KB boundary
        if prev // 5000 < chars[0] // 5000:
            log(f"   ↳ {chars[0]:,} chars received...")

    client.call(GENERATOR_SYSTEM, user_msg, stream_cb=on_chunk)
    full_text = "".join(collected)
    pairs = parse_files(full_text, len(batch))
    return pairs, full_text


# ── Main generation function ──────────────────────────────────────────────────

def generate_files(
    client: DeepSeekClient,
    arch_json: str,
    plan: dict,
    output_dir: Path,
    log: Callable[[str], None],
) -> List[Path]:
    all_files = plan.get("files", [])
    if not all_files:
        log("⚠️  File plan is empty.")
        return []

    batches = [all_files[i : i + BATCH_SIZE] for i in range(0, len(all_files), BATCH_SIZE)]
    total = len(batches)
    log(f"   {len(all_files)} files → {total} batches of ≤{BATCH_SIZE}")

    output_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []
    written_paths: set = set()
    skipped: List[str] = []

    for idx, batch in enumerate(batches, 1):
        if idx > 1:
            time.sleep(BATCH_DELAY)   # avoid hitting rate limits on rapid calls

        log(f"⚡ Batch {idx}/{total} — {len(batch)} files...")
        pairs, raw_text = _call_batch(client, arch_json, plan, batch, log)

        # ── Retry once if yield is low ────────────────────────────────────
        if len(pairs) < len(batch) * RETRY_THRESHOLD:
            found_paths = {p for p, _ in pairs}
            missing = [f for f in batch if f["path"] not in found_paths]
            if missing:
                log(f"   ↻ Only {len(pairs)}/{len(batch)} files found — retrying {len(missing)} missing...")
                time.sleep(BATCH_DELAY)
                retry_pairs, retry_raw = _call_batch(client, arch_json, plan, missing, log)
                # Merge: prefer retry results for paths that exist in both
                retry_map = {p: c for p, c in retry_pairs}
                pairs = [(p, retry_map.get(p, c)) for p, c in pairs] + \
                        [(p, c) for p, c in retry_pairs if p not in {pp for pp, _ in pairs}]
                raw_text += "\n---RETRY---\n" + retry_raw

        # ── Write found files ─────────────────────────────────────────────
        for rel_path, content in pairs:
            if rel_path in written_paths:
                continue
            target = output_dir / rel_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            written.append(target)
            written_paths.add(rel_path)
            log(f"✍️  Writing: {rel_path}")

        # ── Track truly skipped files ─────────────────────────────────────
        found_set = {p for p, _ in pairs}
        for f in batch:
            if f["path"] not in found_set:
                skipped.append(f["path"])

        # ── Save raw output for failed/partial batches ────────────────────
        if len(pairs) < len(batch):
            debug_file = output_dir / f"_debug_batch_{idx}.txt"
            debug_file.write_text(raw_text, encoding="utf-8")
            log(f"   💾 Raw saved → _debug_batch_{idx}.txt ({len(raw_text):,} chars)")

    # ── Summary of skipped files ──────────────────────────────────────────────
    if skipped:
        log(f"")
        log(f"⚠️  {len(skipped)} files could not be generated:")
        for p in skipped:
            log(f"   • {p}")
        # Write a manifest so the user knows what's missing
        manifest = output_dir / "_missing_files.txt"
        manifest.write_text("\n".join(skipped), encoding="utf-8")
        log(f"   (list saved to _missing_files.txt)")

    return written
