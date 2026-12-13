from __future__ import annotations
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import List, Optional

import customtkinter as ctk

import config
from api import MODEL
from runner import AgentRunner

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

_BG      = "#0f172a"
_PANEL   = "#1e293b"
_BORDER  = "#334155"
_ACCENT  = "#2563eb"
_TEXT    = "#e2e8f0"
_MUTED   = "#64748b"
_SUCCESS = "#4ade80"
_ERROR   = "#f87171"
_WARN    = "#fbbf24"
_COST    = "#c084fc"
_FILE    = "#60a5fa"
_USER_BG = "#1d4ed8"
_STOP    = "#dc2626"


class MainWindow(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Code Agent")
        self.geometry("980x740")
        self.minsize(820, 600)
        self.configure(fg_color=_BG)
        self._runner: Optional[AgentRunner] = None
        self._state = "idle"
        self._placeholder_shown = True
        self._build()

    # ── Layout ────────────────────────────────────────────────────────────────

    def _build(self):
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self._build_top_bar()
        self._build_chat()
        self._build_input_bar()
        self._build_bottom_panel()

    def _build_top_bar(self):
        bar = ctk.CTkFrame(self, fg_color=_PANEL, height=50, corner_radius=0)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            bar, text="  ⚡ Code Agent",
            font=ctk.CTkFont(size=16, weight="bold"), text_color=_TEXT,
        ).grid(row=0, column=0, padx=16, sticky="w")

        self._stats_lbl = ctk.CTkLabel(
            bar, text="", font=ctk.CTkFont(size=11), text_color=_MUTED,
        )
        self._stats_lbl.grid(row=0, column=1)

        ctk.CTkButton(
            bar, text="⚙  API Key", width=100, height=32,
            fg_color=_BORDER, hover_color="#475569",
            font=ctk.CTkFont(size=12),
            command=self._open_settings,
        ).grid(row=0, column=2, padx=16)

    def _build_chat(self):
        header = ctk.CTkFrame(self, fg_color=_BG, height=28, corner_radius=0)
        header.grid(row=1, column=0, sticky="new")
        ctk.CTkLabel(
            header, text="  💬  Agent Chat",
            font=ctk.CTkFont(size=11, weight="bold"), text_color=_MUTED,
        ).pack(side="left", padx=12, pady=4)

        self._chat = ctk.CTkScrollableFrame(self, fg_color=_BG, corner_radius=0)
        self._chat.grid(row=1, column=0, sticky="nsew", pady=(28, 0))
        self._chat.grid_columnconfigure(0, weight=1)

        self._placeholder = ctk.CTkLabel(
            self._chat,
            text="👇  Select your architecture files below and click\n⚡  Analyze & Generate",
            font=ctk.CTkFont(size=14), text_color=_MUTED,
        )
        self._placeholder.pack(pady=100)

    def _build_input_bar(self):
        self._input_frame = ctk.CTkFrame(self, fg_color=_PANEL, height=54, corner_radius=0)
        self._input_frame.grid(row=2, column=0, sticky="ew")
        self._input_frame.grid_columnconfigure(0, weight=1)
        self._input_frame.grid_remove()

        self._entry = ctk.CTkEntry(
            self._input_frame,
            placeholder_text='Answer all questions above (e.g. "1, 2, 3" or "1 - React, 2 - JWT") · Enter to send',
            height=36, font=ctk.CTkFont(size=13),
            fg_color=_BG, border_color=_BORDER,
        )
        self._entry.grid(row=0, column=0, padx=(14, 8), pady=9, sticky="ew")
        self._entry.bind("<Return>", lambda _: self._on_send())

        ctk.CTkButton(
            self._input_frame, text="Send →", width=90, height=36,
            fg_color=_ACCENT, hover_color="#1d4ed8",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._on_send,
        ).grid(row=0, column=1, padx=(0, 14), pady=9)

    def _build_bottom_panel(self):
        p = ctk.CTkFrame(self, fg_color=_PANEL, corner_radius=0)
        p.grid(row=3, column=0, sticky="ew")
        p.grid_columnconfigure(1, weight=2)
        p.grid_columnconfigure(4, weight=1)
        p.grid_columnconfigure(7, weight=1)

        ctk.CTkFrame(p, fg_color=_BORDER, height=1, corner_radius=0).grid(
            row=0, column=0, columnspan=9, sticky="ew")

        # Row 1: Arch Doc (full width)
        ctk.CTkLabel(p, text="Arch Doc:", text_color=_TEXT,
                     font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=1, column=0, padx=(14, 4), pady=(10, 4), sticky="w")
        self._arch_var = tk.StringVar()
        ctk.CTkEntry(p, textvariable=self._arch_var, height=30,
                     font=ctk.CTkFont(size=11), fg_color=_BG, border_color=_BORDER,
                     placeholder_text="Select architecture document (.md) …",
                     state="readonly").grid(
            row=1, column=1, columnspan=7, padx=4, pady=(10, 4), sticky="ew")
        ctk.CTkButton(p, text="Browse", width=70, height=30,
                      fg_color=_BORDER, hover_color="#475569",
                      font=ctk.CTkFont(size=11), command=self._pick_arch).grid(
            row=1, column=8, padx=(4, 14), pady=(10, 4))

        # Row 2: Views + Output + action button
        ctk.CTkLabel(p, text="Views:", text_color=_MUTED,
                     font=ctk.CTkFont(size=12)).grid(
            row=2, column=0, padx=(14, 4), pady=(4, 10), sticky="w")
        self._views_var = tk.StringVar()
        ctk.CTkEntry(p, textvariable=self._views_var, height=30,
                     font=ctk.CTkFont(size=11), fg_color=_BG, border_color=_BORDER,
                     placeholder_text="UML / views file (optional) …",
                     state="readonly").grid(
            row=2, column=1, columnspan=2, padx=4, pady=(4, 10), sticky="ew")
        ctk.CTkButton(p, text="Browse", width=70, height=30,
                      fg_color=_BORDER, hover_color="#475569",
                      font=ctk.CTkFont(size=11), command=self._pick_views).grid(
            row=2, column=3, padx=(4, 10), pady=(4, 10))

        ctk.CTkLabel(p, text="Output:", text_color=_MUTED,
                     font=ctk.CTkFont(size=12)).grid(
            row=2, column=4, padx=(4, 4), pady=(4, 10), sticky="w")
        self._output_var = tk.StringVar()
        ctk.CTkEntry(p, textvariable=self._output_var, height=30,
                     font=ctk.CTkFont(size=11), fg_color=_BG, border_color=_BORDER,
                     placeholder_text="Output folder …",
                     state="readonly").grid(
            row=2, column=5, columnspan=2, padx=4, pady=(4, 10), sticky="ew")
        ctk.CTkButton(p, text="Browse", width=70, height=30,
                      fg_color=_BORDER, hover_color="#475569",
                      font=ctk.CTkFont(size=11), command=self._pick_output).grid(
            row=2, column=7, padx=(4, 10), pady=(4, 10))

        self._gen_btn = ctk.CTkButton(
            p, text="⚡  Analyze & Generate", width=200, height=34,
            fg_color=_ACCENT, hover_color="#1d4ed8",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._on_action_btn,
        )
        self._gen_btn.grid(row=2, column=8, padx=(0, 14), pady=(4, 10))

        self._status_lbl = ctk.CTkLabel(
            p, text="", font=ctk.CTkFont(size=11), text_color=_MUTED)
        self._status_lbl.grid(row=3, column=0, columnspan=9, padx=14, pady=(0, 4), sticky="w")

    # ── File pickers ──────────────────────────────────────────────────────────

    def _pick_arch(self):
        p = filedialog.askopenfilename(
            title="Architecture Document",
            filetypes=[("Markdown", "*.md"), ("All files", "*.*")],
        )
        if p:
            self._arch_var.set(p)
            if not self._output_var.get():
                self._output_var.set(str(Path(p).parent / "generated"))

    def _pick_views(self):
        p = filedialog.askopenfilename(
            title="UML / Views File",
            filetypes=[("Markdown/PlantUML", "*.md *.puml"), ("All files", "*.*")],
        )
        if p:
            self._views_var.set(p)

    def _pick_output(self):
        p = filedialog.askdirectory(title="Output Directory")
        if p:
            self._output_var.set(p)

    # ── Settings ──────────────────────────────────────────────────────────────

    def _open_settings(self):
        from gui.dialogs import SettingsDialog
        SettingsDialog(self)

    # ── Chat rendering ────────────────────────────────────────────────────────

    def _clear_placeholder(self):
        if self._placeholder_shown:
            self._placeholder_shown = False
            try:
                self._placeholder.pack_forget()
            except Exception:
                pass

    def _agent_bubble(self, text: str):
        self._clear_placeholder()
        outer = ctk.CTkFrame(self._chat, fg_color="transparent")
        outer.pack(fill="x", padx=14, pady=(6, 2))
        bubble = ctk.CTkFrame(outer, fg_color=_PANEL, corner_radius=12)
        bubble.pack(anchor="w", fill="x")
        ctk.CTkLabel(bubble, text="🤖  Code Agent",
                     font=ctk.CTkFont(size=10, weight="bold"),
                     text_color=_MUTED).pack(anchor="w", padx=12, pady=(8, 1))
        ctk.CTkLabel(bubble, text=text, wraplength=800,
                     justify="left", font=ctk.CTkFont(size=13),
                     text_color=_TEXT).pack(anchor="w", padx=12, pady=(0, 10))
        self._scroll_bottom()

    def _user_bubble(self, text: str):
        outer = ctk.CTkFrame(self._chat, fg_color="transparent")
        outer.pack(fill="x", padx=14, pady=(2, 6))
        bubble = ctk.CTkFrame(outer, fg_color=_USER_BG, corner_radius=12)
        bubble.pack(anchor="e")
        ctk.CTkLabel(bubble, text="You",
                     font=ctk.CTkFont(size=10, weight="bold"),
                     text_color="#93c5fd").pack(anchor="e", padx=12, pady=(8, 1))
        ctk.CTkLabel(bubble, text=text, wraplength=620,
                     justify="right", font=ctk.CTkFont(size=13),
                     text_color="white").pack(anchor="e", padx=12, pady=(0, 10))
        self._scroll_bottom()

    def _activity(self, text: str, color: str = _TEXT):
        self._clear_placeholder()
        ctk.CTkLabel(
            self._chat, text=f"  {text}",
            text_color=color, anchor="w", justify="left",
            font=ctk.CTkFont(size=12),
        ).pack(anchor="w", padx=8, pady=1, fill="x")
        self._scroll_bottom()

    def _scroll_bottom(self):
        self.after(80, lambda: self._chat._parent_canvas.yview_moveto(1.0))

    @staticmethod
    def _line_color(text: str) -> str:
        t = text.lower()
        if any(x in t for x in ("✅", "done", "success", "fixed")):   return _SUCCESS
        if any(x in t for x in ("❌", "error", "failed")):             return _ERROR
        if any(x in t for x in ("⚠️", "warning", "missing", "skip")): return _WARN
        if any(x in t for x in ("💰", "cost", "$")):                   return _COST
        if any(x in t for x in ("✍️",)):                               return _FILE
        return _TEXT

    # ── State machine ─────────────────────────────────────────────────────────

    def _set_state(self, state: str, msg: str = ""):
        self._state = state
        self._status_lbl.configure(text=msg, text_color=_MUTED)
        if state == "idle":
            self._gen_btn.configure(text="⚡  Analyze & Generate", state="normal", fg_color=_ACCENT)
            self._input_frame.grid_remove()
        elif state == "analyzing":
            self._gen_btn.configure(text="Analyzing…", state="disabled", fg_color=_BORDER)
            self._input_frame.grid_remove()
        elif state == "clarifying":
            self._gen_btn.configure(text="Waiting for answers…", state="disabled", fg_color=_BORDER)
            self._input_frame.grid()
            self._entry.focus()
        elif state == "generating":
            # Button becomes a STOP button during generation
            self._gen_btn.configure(text="🛑  Stop", state="normal", fg_color=_STOP,
                                    hover_color="#b91c1c")
            self._input_frame.grid_remove()
        elif state == "done":
            self._gen_btn.configure(text="⚡  Generate Again", state="normal",
                                    fg_color="#16a34a", hover_color="#15803d")
            self._input_frame.grid_remove()
        elif state == "error":
            self._gen_btn.configure(text="⚡  Retry", state="normal",
                                    fg_color=_ACCENT, hover_color="#1d4ed8")
            self._input_frame.grid_remove()

    # ── Event handlers ────────────────────────────────────────────────────────

    def _on_action_btn(self):
        """Generate button doubles as Stop during generation."""
        if self._state == "generating":
            self._on_stop()
        else:
            self._on_generate()

    def _on_generate(self):
        arch = self._arch_var.get().strip()
        if not arch:
            self._status_lbl.configure(
                text="⚠  Select an architecture document first.", text_color=_WARN)
            return
        output = self._output_var.get().strip() or str(Path(arch).parent / "generated")
        self._output_var.set(output)
        views = self._views_var.get().strip() or None

        self._runner = AgentRunner(
            arch_path=Path(arch),
            views_path=Path(views) if views else None,
            output_dir=Path(output),
            log=lambda t: self.after(0, lambda t=t: self._activity(t, self._line_color(t))),
            done=lambda ok, m: self.after(0, lambda ok=ok, m=m: self._on_done(ok, m)),
            update_stats=lambda t, c: self.after(
                0, lambda t=t, c=c: self._stats_lbl.configure(
                    text=f"  Tokens: {t:,}  ·  Cost: ${c:.4f}  ·  {MODEL}"
                )
            ),
            ask_questions=lambda qs: self.after(0, lambda qs=qs: self._show_questions(qs)),
        )
        self.after(0, lambda: self._set_state("analyzing"))
        self._runner.start()

    def _on_stop(self):
        if self._runner:
            self._runner.stop()
            self._gen_btn.configure(text="Stopping…", state="disabled", fg_color=_BORDER)
            self._activity("🛑 Stop requested — finishing current batch…", _WARN)

    def _on_send(self):
        answers = self._entry.get().strip()
        if not answers or not self._runner:
            return
        self._user_bubble(answers)
        self._entry.delete(0, "end")
        self.after(0, lambda: self._set_state("generating", "Generating project…"))
        self._runner.provide_answers(answers)

    def _show_questions(self, questions: List[dict]):
        lines = ["I found gaps in the architecture. Answer all questions at once:\n"]
        for q in questions:
            lines.append(f"{q['id']}. {q['question']}")
            for opt in q.get("options", []):
                lines.append(f"   {opt}")
            lines.append("")
        lines.append('Type your answers below  (e.g.  "1, 2"   or   "1 - React with Vite, 2 - JWT")')
        self._agent_bubble("\n".join(lines))
        self._set_state("clarifying")

    def _on_done(self, ok: bool, msg: str):
        output = self._output_var.get()
        if ok:
            self._agent_bubble(
                f"✅  Generation complete!\n\n{msg}\n\nOutput saved to:\n{output}"
            )
            self._set_state("done")
        else:
            self._agent_bubble(f"❌  {msg}")
            self._set_state("error")
