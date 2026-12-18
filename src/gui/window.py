"""
Code Agent — Premium UI
Two-panel layout: 270 px fixed sidebar | flex main content
Animated bottom action bar with batch progress dots + control buttons.
"""
from __future__ import annotations
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import List, Optional

import customtkinter as ctk

import config
from api import MODEL
from checkpoint import CheckpointManager
from runner import AgentRunner

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ── Color system ──────────────────────────────────────────────────────────────
_BG        = "#07090f"   # canvas background
_SURFACE   = "#0d1017"   # base surface
_PANEL     = "#0f1623"   # panels / sidebar
_CARD      = "#141e30"   # cards
_CARD_HI   = "#1a2640"   # card hover
_BORDER    = "#1c2a40"   # subtle border
_BORDER_B  = "#2a3f60"   # medium border
_BORDER_A  = "#3d6090"   # accent border (active card)

_INDIGO    = "#6366f1"
_INDIGO_D  = "#4f46e5"
_INDIGO_L  = "#818cf8"
_VIOLET    = "#8b5cf6"
_CYAN      = "#22d3ee"
_CYAN_D    = "#0891b2"

_TEXT1     = "#e8f0ff"
_TEXT2     = "#8899bb"
_TEXT3     = "#3d5070"

_SUCCESS   = "#10b981"
_SUCCESS_B = "#064e3b"
_ERROR     = "#f87171"
_ERROR_B   = "#450a0a"
_WARN      = "#fbbf24"
_WARN_B    = "#451a03"
_PAUSE_C   = "#fb923c"
_PAUSE_B   = "#431407"
_STOP_C    = "#ef4444"
_COST_C    = "#c084fc"
_FILE_C    = "#38bdf8"
_USER_BG   = "#1e3a5f"
_SECTION_C = "#6366f1"


# ── Batch-dot canvas widget ───────────────────────────────────────────────────

class _BatchDots(tk.Canvas):
    _D   = 9    # dot diameter
    _GAP = 6    # gap between dots
    _MAX = 18   # max dots shown

    def __init__(self, parent):
        super().__init__(parent, bg=_PANEL, highlightthickness=0,
                         height=self._D + 2, width=10)
        self._total     = 0
        self._completed = 0
        self._active    = 0
        self._pulse     = False

    def setup(self, total: int):
        self._total     = min(total, self._MAX)
        self._completed = 0
        self._active    = 0
        self._redraw()

    def set_progress(self, completed: int, active: int):
        self._completed = completed
        self._active    = active
        self._redraw()

    def pulse(self):
        self._pulse = not self._pulse
        if self._active > 0:
            self._redraw()

    def reset(self):
        self._total = self._completed = self._active = 0
        self._pulse = False
        self.delete("all")
        self.configure(width=10)

    def _redraw(self):
        self.delete("all")
        n = self._total
        if n == 0:
            return
        w = n * (self._D + self._GAP) - self._GAP
        self.configure(width=w)
        for i in range(n):
            x1 = i * (self._D + self._GAP)
            y1 = 1
            x2 = x1 + self._D
            y2 = y1 + self._D
            if i < self._completed:
                fill = _SUCCESS
            elif i == self._active - 1:
                fill = _INDIGO if self._pulse else _CYAN
            else:
                fill = _BORDER_B
            self.create_oval(x1, y1, x2, y2, fill=fill, outline="")


# ── File picker card ──────────────────────────────────────────────────────────

class _FileCard(ctk.CTkFrame):
    def __init__(self, parent, icon: str, title: str, placeholder: str,
                 required: bool = True):
        super().__init__(parent, fg_color=_CARD, corner_radius=10,
                         border_width=1, border_color=_BORDER)
        self._path_var   = tk.StringVar()
        self._placeholder = placeholder
        self._required   = required
        self._path_set   = False
        self._pick_fn: Optional[callable] = None

        # Header row
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=10, pady=(9, 2))

        ctk.CTkLabel(hdr, text=icon, font=ctk.CTkFont(size=13),
                     text_color=_INDIGO_L).pack(side="left")
        ctk.CTkLabel(hdr, text=f"  {title}",
                     font=ctk.CTkFont(size=11, weight="bold"),
                     text_color=_TEXT2).pack(side="left")
        if required:
            ctk.CTkLabel(hdr, text=" ✦", font=ctk.CTkFont(size=10),
                         text_color=_INDIGO_L).pack(side="left")

        # Path label
        self._lbl = ctk.CTkLabel(self, text=placeholder,
                                  font=ctk.CTkFont(size=11),
                                  text_color=_TEXT3, anchor="w", justify="left")
        self._lbl.pack(fill="x", padx=10, pady=(0, 3))

        # Buttons
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=8, pady=(0, 8))

        self._browse_btn = ctk.CTkButton(
            btns, text="Browse", width=66, height=24,
            fg_color=_BORDER, hover_color=_BORDER_B,
            font=ctk.CTkFont(size=11), corner_radius=6,
            command=self._browse)
        self._browse_btn.pack(side="left", padx=(0, 4))

        self._clear_btn = ctk.CTkButton(
            btns, text="✕", width=24, height=24,
            fg_color="transparent", hover_color=_CARD_HI,
            font=ctk.CTkFont(size=11), text_color=_TEXT3, corner_radius=6,
            command=self._clear)
        # hidden until path is set

        # Hover border
        self.bind("<Enter>", lambda _: self._on_hover(True))
        self.bind("<Leave>", lambda _: self._on_hover(False))

    def set_pick_fn(self, fn) -> None:
        self._pick_fn = fn

    def _browse(self):
        if self._pick_fn:
            path = self._pick_fn()
            if path:
                self.set(path)

    def _clear(self):
        self._path_var.set("")
        self._path_set = False
        self._lbl.configure(text=self._placeholder, text_color=_TEXT3)
        self._clear_btn.pack_forget()
        self.configure(border_color=_BORDER)

    def _on_hover(self, entering: bool):
        if entering:
            self.configure(border_color=_BORDER_A if self._path_set else _BORDER_B)
        else:
            self.configure(border_color=_BORDER_A if self._path_set else _BORDER)

    def set(self, path: str):
        self._path_var.set(path)
        self._path_set = True
        name = Path(path).name
        display = name if len(name) <= 26 else name[:23] + "…"
        self._lbl.configure(text=display, text_color=_TEXT1)
        self._clear_btn.pack(side="left")
        self.configure(border_color=_BORDER_A)

    def get(self) -> str:
        return self._path_var.get()


# ── Stat row ──────────────────────────────────────────────────────────────────

class _StatRow(ctk.CTkFrame):
    def __init__(self, parent, label: str):
        super().__init__(parent, fg_color="transparent")
        ctk.CTkLabel(self, text=label, font=ctk.CTkFont(size=10),
                     text_color=_TEXT3).pack(anchor="w")
        bar_row = ctk.CTkFrame(self, fg_color="transparent")
        bar_row.pack(fill="x", pady=(2, 0))
        self._bar = ctk.CTkProgressBar(bar_row, height=4, corner_radius=2,
                                        fg_color=_BORDER, progress_color=_INDIGO)
        self._bar.set(0)
        self._bar.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._val = ctk.CTkLabel(bar_row, text="—",
                                  font=ctk.CTkFont(size=11, weight="bold"),
                                  text_color=_TEXT1, width=72, anchor="e")
        self._val.pack(side="right")

    def update(self, value: str, ratio: float, color: str = _INDIGO):
        self._val.configure(text=value)
        self._bar.configure(progress_color=color)
        self._bar.set(max(0.0, min(1.0, ratio)))


# ── Main window ───────────────────────────────────────────────────────────────

class MainWindow(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Code Agent")
        self.geometry("1130x800")
        self.minsize(900, 640)
        self.configure(fg_color=_BG)

        self._runner:            Optional[AgentRunner] = None
        self._state              = "idle"
        self._placeholder_shown  = True
        self._total_batches      = 0
        self._completed_batches  = 0
        self._active_batch       = 0
        self._pulse_timer:       Optional[str] = None

        self._build()
        self._start_pulse()

    # ── Layout ────────────────────────────────────────────────────────────────

    def _build(self):
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self._build_topbar()
        self._build_main_area()
        self._build_action_bar()

    # ── Top bar ───────────────────────────────────────────────────────────────

    def _build_topbar(self):
        bar = ctk.CTkFrame(self, fg_color=_PANEL, height=52, corner_radius=0)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(1, weight=1)

        # Logo
        logo = ctk.CTkFrame(bar, fg_color=_INDIGO_D, corner_radius=8,
                             width=34, height=34)
        logo.grid(row=0, column=0, padx=(14, 0), pady=9)
        logo.grid_propagate(False)
        ctk.CTkLabel(logo, text="⚡", font=ctk.CTkFont(size=16),
                     text_color="#ffffff").place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(bar, text="CODE AGENT",
                     font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=_TEXT1).grid(row=0, column=0, padx=(56, 0),
                                             sticky="w", pady=9)

        # Center status
        self._status_center = ctk.CTkLabel(
            bar, text="Ready · Select your architecture document to begin",
            font=ctk.CTkFont(size=12), text_color=_TEXT3)
        self._status_center.grid(row=0, column=1, sticky="")

        # Right: model pill + settings
        right = ctk.CTkFrame(bar, fg_color="transparent")
        right.grid(row=0, column=2, padx=14, sticky="e")

        model_pill = ctk.CTkFrame(right, fg_color=_BORDER, corner_radius=20)
        model_pill.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(model_pill, text=f"  {MODEL}  ",
                     font=ctk.CTkFont(size=10), text_color=_TEXT3).pack(pady=4)

        ctk.CTkButton(right, text="⚙", width=34, height=34,
                      fg_color=_CARD, hover_color=_CARD_HI,
                      font=ctk.CTkFont(size=15), corner_radius=8,
                      command=self._open_settings).pack(side="left")

    # ── Main area ─────────────────────────────────────────────────────────────

    def _build_main_area(self):
        main = ctk.CTkFrame(self, fg_color=_BG, corner_radius=0)
        main.grid(row=1, column=0, sticky="nsew")
        main.grid_rowconfigure(0, weight=1)
        main.grid_columnconfigure(0, minsize=272, weight=0)
        main.grid_columnconfigure(1, weight=1)

        self._build_sidebar(main)
        self._build_content(main)

    # ── Sidebar ───────────────────────────────────────────────────────────────

    def _build_sidebar(self, parent):
        sidebar = ctk.CTkFrame(parent, fg_color=_PANEL, corner_radius=0,
                               border_width=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(10, weight=1)  # pushes stats down

        # Accent line at top of sidebar
        accent_line = tk.Frame(sidebar, bg=_INDIGO, height=2)
        accent_line.pack(fill="x")

        # ── PROJECT section ───────────────────────────────────────────────
        self._section_label(sidebar, "PROJECT")

        self._arch_card = _FileCard(sidebar, "📄", "Architecture Doc",
                                    "No file selected", required=True)
        self._arch_card.set_pick_fn(self._pick_arch)
        self._arch_card.pack(fill="x", padx=12, pady=(0, 6))

        self._views_card = _FileCard(sidebar, "📐", "Views / UML",
                                     "Optional · PlantUML or .md", required=False)
        self._views_card.set_pick_fn(self._pick_views)
        self._views_card.pack(fill="x", padx=12, pady=(0, 6))

        self._output_card = _FileCard(sidebar, "📁", "Output Folder",
                                      "No folder selected", required=True)
        self._output_card.set_pick_fn(self._pick_output)
        self._output_card.pack(fill="x", padx=12, pady=(0, 10))

        # Divider
        ctk.CTkFrame(sidebar, fg_color=_BORDER, height=1,
                     corner_radius=0).pack(fill="x", padx=12)

        # ── STATISTICS section ────────────────────────────────────────────
        self._section_label(sidebar, "STATISTICS")

        stats_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        stats_frame.pack(fill="x", padx=16, pady=(0, 10))

        self._stat_tokens = _StatRow(stats_frame, "TOKENS USED")
        self._stat_tokens.pack(fill="x", pady=(0, 10))

        self._stat_cost = _StatRow(stats_frame, "ESTIMATED COST")
        self._stat_cost.pack(fill="x", pady=(0, 10))

        self._stat_cache = _StatRow(stats_frame, "CACHE EFFICIENCY")
        self._stat_cache.pack(fill="x")

        # Spacer (pushes nothing but fills remaining space)
        ctk.CTkFrame(sidebar, fg_color="transparent").pack(fill="both", expand=True)

        # Version footer
        ctk.CTkLabel(sidebar, text="Code Agent  v2",
                     font=ctk.CTkFont(size=9), text_color=_TEXT3).pack(pady=(0, 8))

    @staticmethod
    def _section_label(parent, text: str):
        ctk.CTkLabel(parent, text=text,
                     font=ctk.CTkFont(size=9, weight="bold"),
                     text_color=_TEXT3).pack(anchor="w", padx=16, pady=(14, 6))

    # ── Content (log + input) ─────────────────────────────────────────────────

    def _build_content(self, parent):
        content = ctk.CTkFrame(parent, fg_color=_SURFACE, corner_radius=0)
        content.grid(row=0, column=1, sticky="nsew")
        content.grid_rowconfigure(1, weight=1)
        content.grid_columnconfigure(0, weight=1)

        # Chat header bar
        hdr = ctk.CTkFrame(content, fg_color=_SURFACE, height=38, corner_radius=0)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_propagate(False)
        hdr.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(hdr, text="  AGENT LOG",
                     font=ctk.CTkFont(size=10, weight="bold"),
                     text_color=_TEXT3).grid(row=0, column=0, sticky="w", padx=4)

        self._status_badge = ctk.CTkLabel(
            hdr, text="  ● IDLE  ",
            font=ctk.CTkFont(size=10, weight="bold"),
            fg_color=_BORDER, corner_radius=10, text_color=_TEXT3)
        self._status_badge.grid(row=0, column=2, padx=14, pady=7)

        # Thin separator under header
        ctk.CTkFrame(content, fg_color=_BORDER, height=1,
                     corner_radius=0).grid(row=0, column=0, sticky="sew")

        # Scrollable log
        self._chat = ctk.CTkScrollableFrame(
            content, fg_color=_SURFACE, corner_radius=0,
            scrollbar_button_color=_BORDER,
            scrollbar_button_hover_color=_BORDER_B)
        self._chat.grid(row=1, column=0, sticky="nsew")
        self._chat.grid_columnconfigure(0, weight=1)

        # Placeholder
        self._placeholder = ctk.CTkLabel(
            self._chat,
            text="⚡  Code Agent is ready\n\nSelect your architecture document\nand output folder, then click Generate.",
            font=ctk.CTkFont(size=14), text_color=_TEXT3,
            justify="center")
        self._placeholder.pack(pady=120)

        # (No input bar — pipeline is fully automated; skeleton makes all decisions)

    # ── Action bar ────────────────────────────────────────────────────────────

    def _build_action_bar(self):
        bar = ctk.CTkFrame(self, fg_color=_PANEL, corner_radius=0)
        bar.grid(row=2, column=0, sticky="ew")
        bar.grid_columnconfigure(0, weight=1)

        # Top accent border
        tk.Frame(bar, bg=_BORDER, height=1).grid(
            row=0, column=0, columnspan=2, sticky="ew")

        # Progress section (left)
        prog = ctk.CTkFrame(bar, fg_color="transparent")
        prog.grid(row=1, column=0, sticky="ew", padx=16, pady=(10, 10))
        prog.grid_columnconfigure(0, weight=1)

        # Batch dots + label row
        dots_row = ctk.CTkFrame(prog, fg_color="transparent")
        dots_row.grid(row=0, column=0, sticky="ew")

        self._batch_dots = _BatchDots(dots_row)
        self._batch_dots.pack(side="left", padx=(0, 10))

        self._progress_lbl = ctk.CTkLabel(
            dots_row, text="",
            font=ctk.CTkFont(size=11), text_color=_TEXT3)
        self._progress_lbl.pack(side="left")

        # Progress bar
        self._progress_bar = ctk.CTkProgressBar(
            prog, height=5, corner_radius=3,
            fg_color=_BORDER, progress_color=_INDIGO)
        self._progress_bar.set(0)
        self._progress_bar.grid(row=1, column=0, sticky="ew", pady=(6, 0))

        # Button cluster (right)
        self._btn_cluster = ctk.CTkFrame(bar, fg_color="transparent")
        self._btn_cluster.grid(row=1, column=1, padx=(0, 16), pady=10, sticky="e")

        self._main_btn = ctk.CTkButton(
            self._btn_cluster,
            text="⚡  Generate", width=176, height=40,
            fg_color=_INDIGO, hover_color=_INDIGO_D,
            font=ctk.CTkFont(size=13, weight="bold"), corner_radius=10,
            command=self._on_action_btn)
        self._main_btn.pack(side="right", padx=(6, 0))

        self._secondary_btn = ctk.CTkButton(
            self._btn_cluster,
            text="⏸  Pause", width=118, height=40,
            fg_color=_CARD, hover_color=_CARD_HI,
            border_width=1, border_color=_BORDER_B,
            font=ctk.CTkFont(size=13, weight="bold"), corner_radius=10,
            text_color=_PAUSE_C,
            command=self._on_secondary_btn)
        # hidden until generating

    # ── Pulse animation ───────────────────────────────────────────────────────

    def _start_pulse(self):
        def _tick():
            self._batch_dots.pulse()
            self._pulse_timer = self.after(650, _tick)
        _tick()

    # ── File pickers ──────────────────────────────────────────────────────────

    def _pick_arch(self) -> Optional[str]:
        path = filedialog.askopenfilename(
            title="Architecture Document",
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")])
        if path and not self._output_card.get():
            self._output_card.set(str(Path(path).parent / "generated"))
        return path or None

    def _pick_views(self) -> Optional[str]:
        path = filedialog.askopenfilename(
            title="Views / UML File",
            filetypes=[("Markdown/PlantUML", "*.md *.puml"), ("All files", "*.*")])
        return path or None

    def _pick_output(self) -> Optional[str]:
        path = filedialog.askdirectory(title="Output Directory")
        return path or None

    # ── Settings ──────────────────────────────────────────────────────────────

    def _open_settings(self):
        from gui.dialogs import SettingsDialog
        SettingsDialog(self)

    # ── Log rendering ─────────────────────────────────────────────────────────

    def _clear_placeholder(self):
        if self._placeholder_shown:
            self._placeholder_shown = False
            try:
                self._placeholder.pack_forget()
            except Exception:
                pass

    def _activity(self, text: str, _ignored: str = ""):
        """Render a log entry with smart categorisation."""
        self._clear_placeholder()
        t = text.strip()

        # ── Batch header ──────────────────────────────────────────────────────
        if t.startswith("⚡ Batch"):
            self._log_batch_header(t)
            # Update batch progress
            import re
            m = re.search(r"Batch (\d+)/(\d+)", t)
            if m:
                active = int(m.group(1))
                total  = int(m.group(2))
                if total != self._total_batches:
                    self._total_batches = total
                    self._batch_dots.setup(total)
                self._active_batch = active
                self._batch_dots.set_progress(active - 1, active)
                ratio = (active - 1) / max(total, 1)
                self._progress_bar.set(ratio)
                self._progress_lbl.configure(
                    text=f"Batch {active} / {total}")
            return

        # ── File written ──────────────────────────────────────────────────────
        if t.startswith("✍️"):
            self._log_file(t)
            return

        # ── Section / step starters ───────────────────────────────────────────
        if any(t.startswith(x) for x in
               ("🏗️", "🔗", "⚙️", "🔎", "🔧", "🔄", "🔍")):
            self._log_section(t)
            return

        # ── Completion ────────────────────────────────────────────────────────
        if t.startswith("✅"):
            self._log_msg(t, _TEXT1, _SUCCESS_B, _SUCCESS)
            # Mark all batches done
            if self._total_batches:
                self._batch_dots.set_progress(self._total_batches, 0)
                self._progress_bar.configure(progress_color=_SUCCESS)
                self._progress_bar.set(1.0)
                self._progress_lbl.configure(text="Complete", text_color=_SUCCESS)
            return

        # ── Cost ──────────────────────────────────────────────────────────────
        if t.startswith("💰"):
            self._log_msg(t, _COST_C, _BORDER, _COST_C)
            return

        # ── Errors ────────────────────────────────────────────────────────────
        if any(t.startswith(x) for x in ("❌", "🛑")):
            self._log_msg(t, _ERROR, _ERROR_B, _ERROR)
            return

        # ── Warnings ──────────────────────────────────────────────────────────
        if t.startswith("⚠️"):
            self._log_msg(t, _WARN, _WARN_B, _WARN)
            return

        # ── Pause / resume ────────────────────────────────────────────────────
        if t.startswith("⏸"):
            self._log_msg(t, _PAUSE_C, _PAUSE_B, _PAUSE_C)
            return
        if t.startswith("▶"):
            self._log_msg(t, _SUCCESS, _SUCCESS_B, _SUCCESS)
            return

        # ── Property lines (indented) ─────────────────────────────────────────
        if text.startswith("   ") and not t.startswith("↻") and len(t) < 120:
            ctk.CTkLabel(
                self._chat, text=f"  {t}",
                font=ctk.CTkFont(size=11), text_color=_TEXT3,
                anchor="w", justify="left",
            ).pack(anchor="w", padx=24, pady=0, fill="x")
            self._scroll_bottom()
            return

        # ── Default ───────────────────────────────────────────────────────────
        ctk.CTkLabel(
            self._chat, text=f"  {text}",
            font=ctk.CTkFont(size=12), text_color=_TEXT2,
            anchor="w", justify="left",
        ).pack(anchor="w", padx=12, pady=(1, 0), fill="x")
        self._scroll_bottom()

    def _log_batch_header(self, text: str):
        card = ctk.CTkFrame(self._chat, fg_color=_CARD, corner_radius=8,
                            border_width=1, border_color=_INDIGO_D)
        card.pack(fill="x", padx=12, pady=(10, 2))
        ctk.CTkLabel(card, text=text,
                     font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=_INDIGO_L, anchor="w").pack(
            anchor="w", padx=12, pady=7, fill="x")
        self._scroll_bottom()

    def _log_section(self, text: str):
        row = ctk.CTkFrame(self._chat, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(8, 1))
        ctk.CTkLabel(row, text=text,
                     font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=_TEXT1, anchor="w").pack(anchor="w")
        ctk.CTkFrame(self._chat, fg_color=_BORDER, height=1,
                     corner_radius=0).pack(fill="x", padx=12, pady=(1, 4))
        self._scroll_bottom()

    def _log_file(self, text: str):
        # Compact: "  ✍️  path/to/file.py"
        path_part = text.replace("✍️", "").strip()
        row = ctk.CTkFrame(self._chat, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=0)
        ctk.CTkLabel(row, text="  ✍", font=ctk.CTkFont(size=11),
                     text_color=_TEXT3).pack(side="left")
        ctk.CTkLabel(row, text=f"  {path_part}",
                     font=ctk.CTkFont(size=11),
                     text_color=_FILE_C, anchor="w").pack(side="left", fill="x")
        self._scroll_bottom()

    def _log_msg(self, text: str, fg: str, bg: str, border: str):
        card = ctk.CTkFrame(self._chat, fg_color=bg, corner_radius=6,
                            border_width=1, border_color=border)
        card.pack(fill="x", padx=12, pady=(3, 1))
        ctk.CTkLabel(card, text=f"  {text}",
                     font=ctk.CTkFont(size=12), text_color=fg,
                     anchor="w", justify="left").pack(
            anchor="w", padx=8, pady=5, fill="x")
        self._scroll_bottom()

    def _agent_bubble(self, text: str):
        self._clear_placeholder()
        outer = ctk.CTkFrame(self._chat, fg_color="transparent")
        outer.pack(fill="x", padx=12, pady=(10, 4))
        bubble = ctk.CTkFrame(outer, fg_color=_CARD, corner_radius=12,
                              border_width=1, border_color=_BORDER_B)
        bubble.pack(anchor="w", fill="x")
        ctk.CTkLabel(bubble, text="🤖  Code Agent",
                     font=ctk.CTkFont(size=10, weight="bold"),
                     text_color=_INDIGO_L).pack(anchor="w", padx=14, pady=(10, 2))
        ctk.CTkLabel(bubble, text=text, wraplength=700,
                     justify="left", font=ctk.CTkFont(size=13),
                     text_color=_TEXT1).pack(anchor="w", padx=14, pady=(0, 12))
        self._scroll_bottom()

    def _user_bubble(self, text: str):
        outer = ctk.CTkFrame(self._chat, fg_color="transparent")
        outer.pack(fill="x", padx=12, pady=(4, 10))
        bubble = ctk.CTkFrame(outer, fg_color=_USER_BG, corner_radius=12,
                              border_width=1, border_color="#2d5490")
        bubble.pack(anchor="e")
        ctk.CTkLabel(bubble, text="You",
                     font=ctk.CTkFont(size=10, weight="bold"),
                     text_color="#93c5fd").pack(anchor="e", padx=14, pady=(10, 2))
        ctk.CTkLabel(bubble, text=text, wraplength=560,
                     justify="right", font=ctk.CTkFont(size=13),
                     text_color="white").pack(anchor="e", padx=14, pady=(0, 12))
        self._scroll_bottom()

    def _scroll_bottom(self):
        self.after(80, lambda: self._chat._parent_canvas.yview_moveto(1.0))

    # ── State machine ─────────────────────────────────────────────────────────

    def _set_state(self, state: str, msg: str = ""):
        self._state = state
        self._secondary_btn.pack_forget()

        if state == "idle":
            self._main_btn.configure(
                text="⚡  Generate", fg_color=_INDIGO, hover_color=_INDIGO_D,
                state="normal", text_color=_TEXT1)
            self._status_center.configure(
                text="Ready · Select your architecture document to begin",
                text_color=_TEXT3)
            self._status_badge.configure(text="  ● IDLE  ", text_color=_TEXT3,
                                          fg_color=_BORDER)
            self._progress_lbl.configure(text="", text_color=_TEXT3)

        elif state == "analyzing":
            self._main_btn.configure(
                text="Analyzing…", state="disabled",
                fg_color=_BORDER, text_color=_TEXT3)
            self._status_center.configure(
                text="Analysing architecture…", text_color=_TEXT2)
            self._status_badge.configure(
                text="  ⬤ RUNNING  ", text_color=_CYAN,
                fg_color=_BORDER)

        elif state == "generating":
            self._main_btn.configure(
                text="🛑  Stop", state="normal",
                fg_color=_STOP_C, hover_color="#c53030", text_color=_TEXT1)
            self._secondary_btn.configure(
                text="⏸  Pause", text_color=_PAUSE_C,
                fg_color=_CARD, hover_color=_CARD_HI,
                border_color=_BORDER_B, state="normal",
                command=self._on_secondary_btn)
            self._secondary_btn.pack(side="right", padx=(6, 0))
            self._status_center.configure(
                text=msg or "Generating project files…", text_color=_TEXT2)
            self._status_badge.configure(
                text="  ⬤ GENERATING  ", text_color=_INDIGO_L, fg_color=_BORDER)

        elif state == "paused":
            self._main_btn.configure(
                text="▶  Continue", state="normal",
                fg_color=_SUCCESS, hover_color=_SUCCESS_D, text_color=_TEXT1)
            self._secondary_btn.configure(
                text="🛑  Stop", text_color=_STOP_C,
                fg_color=_CARD, hover_color=_CARD_HI,
                border_color=_BORDER_B, state="normal",
                command=self._on_secondary_btn)
            self._secondary_btn.pack(side="right", padx=(6, 0))
            self._status_center.configure(
                text="⏸  Paused — click Continue to resume", text_color=_PAUSE_C)
            self._status_badge.configure(
                text="  ⏸ PAUSED  ", text_color=_PAUSE_C, fg_color=_BORDER)

        elif state == "done":
            self._main_btn.configure(
                text="⚡  Generate Again", state="normal",
                fg_color=_INDIGO, hover_color=_INDIGO_D, text_color=_TEXT1)
            self._status_center.configure(
                text="✅  Generation complete!", text_color=_SUCCESS)
            self._status_badge.configure(
                text="  ✓ DONE  ", text_color=_SUCCESS, fg_color=_SUCCESS_B)

        elif state == "error":
            self._main_btn.configure(
                text="⚡  Retry", state="normal",
                fg_color=_INDIGO, hover_color=_INDIGO_D, text_color=_TEXT1)
            self._status_center.configure(
                text="Generation stopped · checkpoint saved if available",
                text_color=_TEXT3)
            self._status_badge.configure(
                text="  ● STOPPED  ", text_color=_ERROR, fg_color=_BORDER)

    # ── Event handlers ────────────────────────────────────────────────────────

    def _on_action_btn(self):
        if self._state == "generating":
            self._on_stop()
        elif self._state == "paused":
            self._on_continue()
        else:
            self._on_generate()

    def _on_secondary_btn(self):
        if self._state == "generating":
            self._on_pause()
        elif self._state == "paused":
            self._on_stop()

    def _on_generate(self):
        arch = self._arch_card.get()
        if not arch:
            self._status_center.configure(
                text="⚠  Select an architecture document first", text_color=_WARN)
            self._arch_card.configure(border_color=_WARN)
            self.after(2500, lambda: self._arch_card.configure(border_color=_BORDER))
            return
        output = self._output_card.get() or str(Path(arch).parent / "generated")
        self._output_card.set(output)
        views = self._views_card.get() or None

        ckpt_mgr = CheckpointManager(Path(output))
        if ckpt_mgr.exists():
            self._show_checkpoint_dialog(arch, views, output)
            return

        self._start_runner(arch, views, output, fresh_start=False)

    def _show_checkpoint_dialog(self, arch: str, views: Optional[str], output: str):
        dialog = ctk.CTkToplevel(self)
        dialog.title("Previous Run Found")
        dialog.geometry("460x230")
        dialog.resizable(False, False)
        dialog.configure(fg_color=_PANEL)
        dialog.grab_set()
        dialog.lift()
        dialog.focus()

        # Header
        hdr = ctk.CTkFrame(dialog, fg_color=_CARD, corner_radius=0, height=60)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        ctk.CTkLabel(hdr, text="🔄  Previous run found",
                     font=ctk.CTkFont(size=14, weight="bold"),
                     text_color=_TEXT1).pack(side="left", padx=20, pady=15)

        ctk.CTkLabel(
            dialog,
            text="A checkpoint was found in the output directory.\n\n"
                 "Resume continues from where it stopped.\n"
                 "Fresh Start clears all previous output and begins again.",
            font=ctk.CTkFont(size=12), text_color=_TEXT2, justify="left",
        ).pack(padx=24, pady=(16, 20))

        btns = ctk.CTkFrame(dialog, fg_color="transparent")
        btns.pack(pady=(0, 20))

        def _resume():
            dialog.destroy()
            self._start_runner(arch, views, output, fresh_start=False)

        def _fresh():
            dialog.destroy()
            if messagebox.askyesno(
                "Fresh Start",
                "All previously generated files in the output folder will be deleted.\n"
                "This cannot be undone. Continue?",
                icon="warning"):
                self._start_runner(arch, views, output, fresh_start=True)

        ctk.CTkButton(
            btns, text="▶  Resume", width=170, height=40,
            fg_color=_SUCCESS, hover_color=_SUCCESS_D,
            font=ctk.CTkFont(size=13, weight="bold"), corner_radius=10,
            command=_resume,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btns, text="🗑  Fresh Start", width=170, height=40,
            fg_color=_CARD, hover_color=_CARD_HI,
            border_width=1, border_color=_STOP_C,
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=_STOP_C, corner_radius=10,
            command=_fresh,
        ).pack(side="left")

    def _start_runner(self, arch: str, views: Optional[str],
                      output: str, fresh_start: bool):
        self._total_batches     = 0
        self._completed_batches = 0
        self._active_batch      = 0
        self._batch_dots.reset()
        self._progress_bar.set(0)
        self._progress_bar.configure(progress_color=_INDIGO)
        self._progress_lbl.configure(text="", text_color=_TEXT3)

        self._runner = AgentRunner(
            arch_path=Path(arch),
            views_path=Path(views) if views else None,
            output_dir=Path(output),
            log=lambda t: self.after(0, lambda t=t: self._activity(t)),
            done=lambda ok, m: self.after(0, lambda ok=ok, m=m: self._on_done(ok, m)),
            update_stats=lambda t, c: self.after(
                0, lambda t=t, c=c: self._update_stats(t, c)),
            on_pause=lambda: self.after(0, lambda: self._set_state("paused")),
            on_generating=lambda: self.after(
                0, lambda: self._set_state("generating", "Generating project files…")),
            fresh_start=fresh_start,
        )
        self.after(0, lambda: self._set_state("analyzing"))
        self._runner.start()

    def _update_stats(self, tokens: int, cost: float):
        self._stats_lbl_ref = (tokens, cost)
        # Tokens (relative to a 100K baseline for the bar)
        self._stat_tokens.update(f"{tokens:,}", min(tokens / 100_000, 1.0), _INDIGO_L)
        # Cost (relative to $0.80 budget)
        ratio = cost / 0.80
        color = _SUCCESS if ratio < 0.5 else _WARN if ratio < 0.8 else _STOP_C
        self._stat_cost.update(f"${cost:.4f}", min(ratio, 1.0), color)
        # Cache efficiency — approximate from token ratio
        # (Shown as "—" until we have real data)
        self._stat_cache.update("—", 0, _TEXT3)
        # Update top bar
        self._status_center.configure(
            text=f"Tokens: {tokens:,}  ·  Cost: ${cost:.4f}", text_color=_TEXT2)

    def _on_pause(self):
        if self._runner:
            self._runner.pause()
            self._secondary_btn.configure(state="disabled")
            self._activity("⏸ Pause requested — finishing current batch…")

    def _on_continue(self):
        if self._runner:
            self._runner.resume()
            self._set_state("generating", "Resuming generation…")
            self._activity("▶ Resuming generation…")

    def _on_stop(self):
        if self._runner:
            self._runner.stop()
            self._main_btn.configure(text="Stopping…", state="disabled",
                                      fg_color=_BORDER)
            self._secondary_btn.pack_forget()
            self._activity("🛑 Stop requested — finishing current batch…")

    def _on_send(self):
        answers = self._entry.get().strip()
        if not answers or not self._runner:
            return
        self._user_bubble(answers)
        self._entry.delete(0, "end")
        self.after(0, lambda: self._set_state("generating", "Generating project files…"))
        self._runner.provide_answers(answers)

    def _show_questions(self, questions: List[dict]):
        lines = ["I found gaps in the architecture — please answer all questions:\n"]
        for q in questions:
            lines.append(f"{q['id']}.  {q['question']}")
            for opt in q.get("options", []):
                lines.append(f"      {opt}")
            lines.append("")
        lines.append('Type your answers below  (e.g.  "1 - React, 2 - JWT, 3 - PostgreSQL")')
        self._agent_bubble("\n".join(lines))
        self._set_state("clarifying")

    def _on_done(self, ok: bool, msg: str):
        output = self._output_card.get()
        # Mark all batch dots complete
        if self._total_batches and ok:
            self._batch_dots.set_progress(self._total_batches, 0)
            self._progress_bar.set(1.0)

        if ok:
            self._agent_bubble(
                f"✅  Generation complete!\n\n{msg}\n\nOutput saved to:\n{output}")
            self._set_state("done")
        else:
            ckpt_mgr = CheckpointManager(Path(output)) if output else None
            if ckpt_mgr and ckpt_mgr.exists() and "Stopped" in msg:
                self._agent_bubble(
                    f"🛑  Generation stopped.\n\n{msg}\n\n"
                    "A checkpoint was saved — click Generate Again to resume,\n"
                    "or choose Fresh Start to begin from scratch.")
            else:
                self._agent_bubble(f"❌  {msg}")
            self._set_state("error")
