import shutil
import threading
from pathlib import Path
from typing import Callable, List, Optional

import config
from api import DeepSeekClient
from checkpoint import CheckpointData, CheckpointManager
from preprocess import to_compact_json
from skeleton import generate_skeleton
from plan import generate_plan
from generate import generate_files
from fix import fix_all
from postgen import run_postgen

BUDGET_LIMIT = 0.80


class AgentRunner:
    """
    Orchestrates the full pipeline in a background thread.

    Flow (fresh run):
      preprocess → clarify → skeleton → generate (batched) → fix → post-gen

    Flow (resume from checkpoint):
      load checkpoint → generate remaining batches → fix → post-gen

    States: idle → running → paused → running → done/error
    """

    def __init__(
        self,
        arch_path: Path,
        views_path: Optional[Path],
        output_dir: Path,
        log: Callable[[str], None],
        done: Callable[[bool, str], None],
        update_stats: Callable[[int, float], None] = lambda t, c: None,
        on_pause: Optional[Callable[[], None]] = None,
        on_generating: Optional[Callable[[], None]] = None,
        fresh_start: bool = False,
    ):
        self._arch_path    = arch_path
        self._views_path   = views_path
        self._output_dir   = output_dir
        self._log          = log
        self._done         = done
        self._update_stats = update_stats
        self._on_pause     = on_pause
        self._on_generating = on_generating
        self._fresh_start  = fresh_start

        self._stop_event   = threading.Event()
        self._pause_event  = threading.Event()
        self._resume_event = threading.Event()

        self._checkpoint_mgr = CheckpointManager(output_dir)

    # ── Public control API ────────────────────────────────────────────────────

    def pause(self) -> None:
        self._pause_event.set()

    def resume(self) -> None:
        self._pause_event.clear()
        self._resume_event.set()

    def stop(self) -> None:
        self._stop_event.set()
        # Unblock any active pause so the thread can exit cleanly
        self._resume_event.set()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _check_budget(self, client: DeepSeekClient) -> bool:
        if client.cost >= BUDGET_LIMIT:
            self._log(f"🛑 Budget guard: ${client.cost:.4f} ≥ ${BUDGET_LIMIT:.2f} — stopping.")
            return False
        return True

    def _stats(self, client: DeepSeekClient) -> None:
        self._update_stats(
            client.prompt_tokens + client.completion_tokens,
            client.cost,
        )

    def _make_on_batch_done(self, ckpt: CheckpointData) -> Callable:
        """Returns a callback that saves checkpoint after each completed batch."""
        def cb(batch_id: int, written_files: List[str]) -> None:
            if batch_id not in ckpt.completed_batch_ids:
                ckpt.completed_batch_ids.append(batch_id)
            ckpt.written_files = written_files
            self._checkpoint_mgr.save(ckpt)
        return cb

    def _clear_output_dir(self) -> None:
        """Remove all generated files but keep the directory itself."""
        if not self._output_dir.exists():
            return
        for item in self._output_dir.iterdir():
            try:
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()
            except Exception:
                pass

    # ── Main pipeline ─────────────────────────────────────────────────────────

    def _run(self) -> None:
        try:
            api_key = config.get("api_key")
            if not api_key:
                self._done(False, "No API key — open Settings (⚙ API Key) to configure.")
                return

            client = DeepSeekClient(api_key)

            # ── Fresh start: wipe previous run ────────────────────────────────
            if self._fresh_start:
                self._log("🗑️  Fresh start — clearing previous output...")
                self._checkpoint_mgr.clear()
                self._clear_output_dir()

            # ── Check for resumable checkpoint ────────────────────────────────
            checkpoint = self._checkpoint_mgr.load() if not self._fresh_start else None

            if checkpoint:
                # ── RESUME PATH ───────────────────────────────────────────────
                completed = set(checkpoint.completed_batch_ids)
                total = checkpoint.total_batches
                self._log(f"🔄 Resuming from checkpoint — {len(completed)}/{total} batches done")
                skeleton       = checkpoint.skeleton
                plan           = checkpoint.plan
                clarifications = checkpoint.clarifications
                ckpt           = checkpoint

                # Re-run preprocess (free, no API call) so arch_json is available
                # for the remaining batch prompts.
                self._log("⚙️  Re-reading architecture document...")
                arch_json = to_compact_json({
                    "arch":  self._arch_path,
                    "views": self._views_path,
                })
            else:
                # ── FRESH PIPELINE ────────────────────────────────────────────

                # 1. Preprocess
                self._log("⚙️  Preprocessing architecture documents...")
                arch_json: str = to_compact_json({
                    "arch":  self._arch_path,
                    "views": self._views_path,
                })
                self._log(f"   Compressed: ~{max(1, len(arch_json) // 4):,} tokens")

                # 2. Clarify — skipped: the skeleton makes all decisions autonomously.
                # Its Pass 1 prompt instructs the LLM to infer sensible production
                # defaults for any missing details and document them as "assumptions".
                clarifications: Optional[str] = None

                if self._stop_event.is_set():
                    self._done(False, "Stopped by user.")
                    return

                # 3. Skeleton (two-pass) with plan fallback
                try:
                    self._log("🏗️  Generating project skeleton...")
                    skeleton = generate_skeleton(
                        client, arch_json, self._log, clarifications=clarifications
                    )
                    self._stats(client)
                    # Build plan-compatible dict from skeleton
                    plan = {
                        "project_name": skeleton.get("project_name", "project"),
                        "tech_stack":   skeleton.get("tech_stack", ""),
                        "language":     skeleton.get("language", ""),
                        "files":        skeleton.get("files", []),
                    }
                except Exception as exc:
                    self._log(f"   ⚠️  Skeleton failed ({exc}) — falling back to plan...")
                    plan = generate_plan(
                        client, arch_json, self._log, clarifications=clarifications
                    )
                    self._stats(client)
                    skeleton = {}

                if not self._check_budget(client):
                    self._done(False, f"Budget limit ${BUDGET_LIMIT:.2f} reached after planning.")
                    return

                if self._stop_event.is_set():
                    self._done(False, "Stopped by user.")
                    return

                # Save checkpoint after skeleton/plan so a stop during generation
                # doesn't require redoing the expensive planning calls.
                total_batches = len(skeleton.get("batches", [])) or \
                                ((len(plan.get("files", [])) + 7) // 8)
                ckpt = CheckpointData(
                    project_name=plan.get("project_name", "project"),
                    output_dir=str(self._output_dir),
                    skeleton=skeleton,
                    plan=plan,
                    clarifications=clarifications,
                    completed_batch_ids=[],
                    written_files=[],
                    total_batches=total_batches,
                )
                self._checkpoint_mgr.save(ckpt)
                completed = set()

            # ── 4. Generate ───────────────────────────────────────────────────
            # Signal GUI to show Stop + Pause buttons now that generation is starting
            if self._on_generating:
                self._on_generating()

            # Wrap the log callback so we can detect the pause marker and flip
            # the GUI state via on_pause without threading into generate.py.
            _paused = [False]

            def _log_and_detect(text: str) -> None:
                self._log(text)
                if text.startswith("⏸ Paused") and not _paused[0]:
                    _paused[0] = True
                    if self._on_pause:
                        self._on_pause()

            written = generate_files(
                client, arch_json,
                plan, self._output_dir, _log_and_detect,
                stop_event=self._stop_event,
                pause_event=self._pause_event,
                resume_event=self._resume_event,
                clarifications=clarifications,
                skeleton=skeleton,
                skip_batch_ids=completed,
                on_batch_done=self._make_on_batch_done(ckpt),
            )
            self._stats(client)

            if self._stop_event.is_set():
                self._done(False, f"Stopped — {len(written)} files written · ${client.cost:.4f}")
                return

            if not self._check_budget(client):
                self._done(False, f"Budget limit ${BUDGET_LIMIT:.2f} reached after generation.")
                return

            # ── 5. Fix ────────────────────────────────────────────────────────
            # Only fix files from this run (not files from a previous partial run)
            if written:
                self._log(f"🔧 Validating {len(written)} generated files...")
                fix_all(written, client, self._log)
                self._stats(client)

            # ── 6. Post-generate ──────────────────────────────────────────────
            if not self._check_budget(client):
                self._log("⚠️  Skipping post-gen — budget limit reached.")
            else:
                postgen_written = run_postgen(client, self._output_dir, plan, self._log)
                written.extend(postgen_written)
                self._stats(client)

            # ── Done — clear checkpoint ───────────────────────────────────────
            self._checkpoint_mgr.clear()

            self._log("")
            self._log(f"✅ Project generated: {len(written)} files")
            self._log(f"   Output: {self._output_dir}")
            if client.cache_hit_tokens:
                savings = client.cache_hit_tokens / 1_000_000 * (0.66 - 0.022)
                self._log(f"💰 Cost: ${client.cost:.4f}  (cache saved ~${savings:.4f})")
            else:
                self._log(f"💰 Cost: ${client.cost:.4f}")
            self._done(True, f"{len(written)} files · ${client.cost:.4f}")

        except Exception as exc:
            import traceback
            self._log(f"❌ {exc}")
            self._log(traceback.format_exc())
            self._done(False, str(exc))
