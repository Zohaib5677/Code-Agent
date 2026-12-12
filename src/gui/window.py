import sys
import os
import tkinter as tk
from tkinter import filedialog
from pathlib import Path

import customtkinter as ctk

import config
from gui.tree import FileTree
from gui.feed import ActivityFeed
from gui.dialogs import SettingsDialog
from detect import find_arch_files
from runner import AgentRunner

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

_BG_DARK  = "#0f172a"
_BG_MID   = "#1e293b"
_BG_LINE  = "#334155"
_FG_DIM   = "#64748b"


class MainWindow(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Code Agent")
        self.geometry("1300x760")
        self.minsize(960, 580)
        self.configure(fg_color=_BG_DARK)

        self._folder: Path | None = None
        self._detected: dict = {}
        self._running = False

        self._build_toolbar()
        self._build_body()
        self._build_statusbar()

        self._feed.welcome()

        # Re-open last folder automatically
        last = config.get("last_folder")
        if last and Path(last).is_dir():
            self.after(100, lambda: self._open_folder(last))

    # ── Layout ─────────────────────────────────────────────────────────────

    def _build_toolbar(self) -> None:
        bar = ctk.CTkFrame(self, height=50, corner_radius=0, fg_color=_BG_MID)
        bar.pack(fill="x")
        bar.pack_propagate(False)

        ctk.CTkLabel(
            bar, text="⚡  Code Agent",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="#60a5fa",
        ).pack(side="left", padx=16)

        # Right-side buttons (pack right-to-left)
        self._gen_btn = ctk.CTkButton(
            bar, text="▶   Generate", width=130, height=34,
            fg_color="#2563eb", hover_color="#1d4ed8",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._start_generation,
        )
        self._gen_btn.pack(side="right", padx=10, pady=8)

        ctk.CTkButton(
            bar, text="⚙   Settings", width=110, height=34,
            fg_color="transparent", border_width=1, border_color=_BG_LINE,
            hover_color=_BG_DARK,
            command=self._open_settings,
        ).pack(side="right", padx=4, pady=8)

        ctk.CTkButton(
            bar, text="📂  Open Folder", width=130, height=34,
            fg_color="transparent", border_width=1, border_color=_BG_LINE,
            hover_color=_BG_DARK,
            command=self._pick_folder,
        ).pack(side="right", padx=4, pady=8)

    def _build_body(self) -> None:
        body = tk.Frame(self, bg=_BG_DARK)
        body.pack(fill="both", expand=True)

        # Left panel — file tree (fixed width)
        self._tree = FileTree(body)
        self._tree.pack(side="left", fill="y")
        self._tree.configure(width=270)

        # Divider
        tk.Frame(body, bg=_BG_LINE, width=1).pack(side="left", fill="y")

        # Right panel — activity feed
        self._feed = ActivityFeed(body)
        self._feed.pack(side="left", fill="both", expand=True)

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self, bg=_BG_DARK, height=28)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        tk.Frame(bar, bg=_BG_LINE, height=1).pack(fill="x")

        self._status_lbl = tk.Label(
            bar, text="Ready",
            bg=_BG_DARK, fg=_FG_DIM, font=("Consolas", 9), padx=12,
        )
        self._status_lbl.pack(side="left")

        from api import MODEL
        tk.Label(
            bar, text=f"Model: {MODEL}",
            bg=_BG_DARK, fg="#1e3a5f", font=("Consolas", 9), padx=10,
        ).pack(side="right")

        self._cost_lbl = tk.Label(
            bar, text="Cost: $0.0000",
            bg=_BG_DARK, fg=_FG_DIM, font=("Consolas", 9), padx=10,
        )
        self._cost_lbl.pack(side="right")

        self._tok_lbl = tk.Label(
            bar, text="Tokens: 0",
            bg=_BG_DARK, fg=_FG_DIM, font=("Consolas", 9), padx=10,
        )
        self._tok_lbl.pack(side="right")

    # ── Folder handling ────────────────────────────────────────────────────

    def _pick_folder(self) -> None:
        folder = filedialog.askdirectory(title="Open Project Folder")
        if folder:
            self._open_folder(folder)

    def _open_folder(self, folder: str) -> None:
        self._folder = Path(folder)
        config.set("last_folder", folder)
        self._detected = find_arch_files(self._folder)
        self._tree.load(self._folder, self._detected)
        self._status(f"📂  {self._folder.name}")
        self._feed.clear()
        self._feed.log(f"📂 Opened: {self._folder}")
        arch = self._detected.get("arch")
        views = self._detected.get("views")
        if arch:
            self._feed.log(f"📋 Architecture doc : {arch.name}  ⭐")
        if views:
            self._feed.log(f"📋 UML views file   : {views.name}  ⭐")
        if not arch:
            self._feed.log("⚠️  No markdown files found — ensure the folder contains .md docs.")
        self._feed.log("")

    # ── Generation ─────────────────────────────────────────────────────────

    def _start_generation(self) -> None:
        if self._running:
            return
        if not self._folder:
            self._feed.log("❌ Open a folder first (📂 Open Folder).")
            return
        if not config.get("api_key"):
            self._feed.log("❌ No API key configured — opening Settings.")
            self._open_settings()
            return

        self._running = True
        self._gen_btn.configure(text="⏳  Running…", state="disabled", fg_color="#374151")
        self._feed.clear()

        def log(msg: str) -> None:
            self.after(0, lambda m=msg: self._feed.log(m))

        def update_stats(tokens: int, cost: float) -> None:
            def _upd() -> None:
                self._tok_lbl.configure(text=f"Tokens: {tokens:,}")
                self._cost_lbl.configure(text=f"Cost: ${cost:.4f}")
            self.after(0, _upd)

        def done(success: bool, message: str) -> None:
            def _done() -> None:
                self._running = False
                self._gen_btn.configure(
                    text="▶   Generate", state="normal", fg_color="#2563eb"
                )
                self._status(message)
                # Refresh tree so generated/ folder appears
                if self._folder:
                    self._tree.load(self._folder, self._detected)
            self.after(0, _done)

        AgentRunner(
            folder=str(self._folder),
            log=log,
            done=done,
            update_stats=update_stats,
        ).start()

    # ── Settings ───────────────────────────────────────────────────────────

    def _open_settings(self) -> None:
        SettingsDialog(self)

    # ── Status bar ─────────────────────────────────────────────────────────

    def _status(self, msg: str) -> None:
        self._status_lbl.configure(text=msg)
