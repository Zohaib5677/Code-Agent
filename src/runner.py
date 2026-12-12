import threading
from pathlib import Path
from typing import Callable

import config
from api import DeepSeekClient
from detect import find_arch_files
from preprocess import to_compact_json
from plan import generate_plan
from generate import generate_files
from fix import fix_all


class AgentRunner:
    """Orchestrates the full pipeline in a background thread."""

    def __init__(
        self,
        folder: str,
        log: Callable[[str], None],
        done: Callable[[bool, str], None],
        update_stats: Callable[[int, float], None] = lambda t, c: None,
    ):
        self._folder = Path(folder)
        self._log = log
        self._done = done
        self._update_stats = update_stats

    def start(self) -> None:
        t = threading.Thread(target=self._run, daemon=True)
        t.start()

    def _run(self) -> None:
        try:
            api_key = config.get("api_key")
            if not api_key:
                self._done(False, "No API key — open Settings (⚙) to configure.")
                return

            client = DeepSeekClient(api_key)
            output_dir = self._folder / "generated"

            # ── 1. Detect ──────────────────────────────────────────────────
            self._log("🔍 Scanning for architecture documents...")
            files = find_arch_files(self._folder)
            if not files or not files.get("arch"):
                self._done(False, "No markdown architecture files found.")
                return

            arch_path = files["arch"]
            views_path = files.get("views")
            self._log(f"   Architecture doc : {arch_path.name}")
            if views_path:
                self._log(f"   UML views file   : {views_path.name}")
            else:
                self._log("   UML views file   : (none detected separately)")

            # ── 2. Preprocess ──────────────────────────────────────────────
            self._log("⚙️  Preprocessing documents → compact JSON...")
            arch_json = to_compact_json(files)
            tok_estimate = max(1, len(arch_json) // 4)
            self._log(f"   Compressed input : ~{tok_estimate:,} tokens")

            # ── 3. Plan ────────────────────────────────────────────────────
            plan = generate_plan(client, arch_json, self._log)
            self._update_stats(
                client.prompt_tokens + client.completion_tokens, client.cost
            )

            # ── 4. Generate ────────────────────────────────────────────────
            written = generate_files(client, arch_json, plan, output_dir, self._log)
            self._update_stats(
                client.prompt_tokens + client.completion_tokens, client.cost
            )

            # ── 5. Fix ─────────────────────────────────────────────────────
            self._log(f"🔧 Validating {len(written)} generated files...")
            fix_all(written, client, self._log)
            self._update_stats(
                client.prompt_tokens + client.completion_tokens, client.cost
            )

            # ── Done ───────────────────────────────────────────────────────
            self._log("")
            self._log(f"✅ Project generated successfully!")
            self._log(f"   Files created  : {len(written)}")
            self._log(f"   Output folder  : generated/")
            self._log(f"   Tokens used    : {client.prompt_tokens + client.completion_tokens:,}")
            self._log(f"💰 Estimated cost : ${client.cost:.4f}")

            self._done(True, f"Done — {len(written)} files · ${client.cost:.4f}")

        except Exception as exc:
            import traceback
            self._log(f"❌ {exc}")
            self._log(traceback.format_exc())
            self._done(False, str(exc))
