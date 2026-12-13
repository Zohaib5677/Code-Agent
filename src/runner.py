import threading
from pathlib import Path
from typing import Callable, List, Optional

import config
from api import DeepSeekClient
from preprocess import to_compact_json
from clarify import get_clarifications, build_clarification_note
from plan import generate_plan
from generate import generate_files
from fix import fix_all
from postgen import run_postgen

BUDGET_LIMIT = 0.80


class AgentRunner:
    """Orchestrates the full pipeline in a background thread.

    Flow: preprocess → clarify (optional, waits for user) → plan → generate → fix → post-gen
    """

    def __init__(
        self,
        arch_path: Path,
        views_path: Optional[Path],
        output_dir: Path,
        log: Callable[[str], None],
        done: Callable[[bool, str], None],
        update_stats: Callable[[int, float], None] = lambda t, c: None,
        ask_questions: Optional[Callable[[List[dict]], None]] = None,
    ):
        self._arch_path = arch_path
        self._views_path = views_path
        self._output_dir = output_dir
        self._log = log
        self._done = done
        self._update_stats = update_stats
        self._ask_questions = ask_questions

        self._answer_event = threading.Event()
        self._user_answers: Optional[str] = None
        self._stop_event = threading.Event()

    def provide_answers(self, answers: str) -> None:
        """Called from the UI thread when the user submits clarification answers."""
        self._user_answers = answers
        self._answer_event.set()

    def stop(self) -> None:
        """Signal the runner to stop after the current batch completes."""
        self._stop_event.set()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _check_budget(self, client: DeepSeekClient) -> bool:
        if client.cost >= BUDGET_LIMIT:
            self._log(f"🛑 Budget guard: ${client.cost:.4f} ≥ ${BUDGET_LIMIT:.2f} — stopping.")
            return False
        return True

    def _run(self) -> None:
        try:
            api_key = config.get("api_key")
            if not api_key:
                self._done(False, "No API key — open Settings (⚙ API Key) to configure.")
                return

            client = DeepSeekClient(api_key)

            # ── 1. Preprocess ──────────────────────────────────────────────
            self._log("⚙️  Preprocessing architecture documents...")
            arch_json = to_compact_json({
                "arch":  self._arch_path,
                "views": self._views_path,
            })
            self._log(f"   Compressed: ~{max(1, len(arch_json) // 4):,} tokens")

            # ── 2. Clarify ─────────────────────────────────────────────────
            clarifications: Optional[str] = None
            questions = get_clarifications(client, arch_json, self._log)
            self._update_stats(client.prompt_tokens + client.completion_tokens, client.cost)

            if questions and self._ask_questions:
                self._ask_questions(questions)       # UI shows questions, enables input bar
                self._answer_event.wait()            # BLOCK until user submits answers
                if self._user_answers:
                    # Build a plain-text note injected prominently into plan + generation prompts
                    clarifications = build_clarification_note(questions, self._user_answers)
                    self._log("✅ Answers incorporated — starting plan...")

            if self._stop_event.is_set():
                self._done(False, "Stopped by user.")
                return

            # ── 3. Plan ────────────────────────────────────────────────────
            plan = generate_plan(client, arch_json, self._log, clarifications=clarifications)
            self._update_stats(client.prompt_tokens + client.completion_tokens, client.cost)
            if not self._check_budget(client):
                self._done(False, f"Budget limit ${BUDGET_LIMIT:.2f} reached after planning.")
                return

            if self._stop_event.is_set():
                self._done(False, "Stopped by user.")
                return

            # ── 4. Generate ────────────────────────────────────────────────
            written = generate_files(
                client, arch_json, plan, self._output_dir, self._log,
                stop_event=self._stop_event,
                clarifications=clarifications,
            )
            self._update_stats(client.prompt_tokens + client.completion_tokens, client.cost)

            if self._stop_event.is_set():
                self._done(False, f"Stopped — {len(written)} files written so far · ${client.cost:.4f}")
                return

            if not self._check_budget(client):
                self._done(False, f"Budget limit ${BUDGET_LIMIT:.2f} reached after generation.")
                return

            # ── 5. Fix ─────────────────────────────────────────────────────
            self._log(f"🔧 Validating {len(written)} generated files...")
            fix_all(written, client, self._log)
            self._update_stats(client.prompt_tokens + client.completion_tokens, client.cost)

            # ── 6. Post-generate ───────────────────────────────────────────
            if not self._check_budget(client):
                self._log("⚠️  Skipping post-gen — budget limit reached.")
            else:
                postgen_written = run_postgen(client, self._output_dir, plan, self._log)
                written.extend(postgen_written)
                self._update_stats(client.prompt_tokens + client.completion_tokens, client.cost)

            self._log("")
            self._log(f"✅ Project generated: {len(written)} files")
            self._log(f"   Output: {self._output_dir}")
            self._log(f"💰 Estimated cost: ${client.cost:.4f}")
            self._done(True, f"{len(written)} files · ${client.cost:.4f}")

        except Exception as exc:
            import traceback
            self._log(f"❌ {exc}")
            self._log(traceback.format_exc())
            self._done(False, str(exc))
