import tkinter as tk
from datetime import datetime

# Tag → foreground colour
_TAG_COLORS = {
    "info":    "#e2e8f0",
    "success": "#4ade80",
    "error":   "#f87171",
    "warn":    "#fbbf24",
    "file":    "#60a5fa",
    "cost":    "#c084fc",
    "dim":     "#475569",
    "ts":      "#334155",
}

# Message prefix → tag
_PREFIX_TAG = {
    "✅": "success",
    "❌": "error",
    "⚠️": "warn",
    "✍️": "file",
    "💰": "cost",
}


def _tag_for(msg: str) -> str:
    for prefix, tag in _PREFIX_TAG.items():
        if msg.startswith(prefix):
            return tag
    return "info"


class ActivityFeed(tk.Frame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, bg="#0f172a", **kwargs)
        self._build()

    def _build(self) -> None:
        # Header bar
        hdr = tk.Frame(self, bg="#1e293b", height=28)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(
            hdr, text="  AGENT ACTIVITY",
            bg="#1e293b", fg="#64748b",
            font=("Consolas", 9, "bold"),
        ).pack(side="left", pady=4)
        tk.Button(
            hdr, text="Clear  ",
            bg="#1e293b", fg="#475569", activebackground="#1e293b",
            activeforeground="#94a3b8", relief="flat",
            font=("Consolas", 9), cursor="hand2",
            command=self.clear,
        ).pack(side="right")

        # Text area + scrollbar
        container = tk.Frame(self, bg="#0f172a")
        container.pack(fill="both", expand=True)

        self._text = tk.Text(
            container,
            bg="#0f172a", fg="#e2e8f0",
            font=("Consolas", 11),
            state="disabled", wrap="word",
            padx=14, pady=10,
            relief="flat",
            selectbackground="#1e3a5f",
            cursor="arrow",
            spacing3=2,
        )
        sb = tk.Scrollbar(container, command=self._text.yview)
        self._text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._text.pack(side="left", fill="both", expand=True)

        for name, color in _TAG_COLORS.items():
            self._text.tag_configure(name, foreground=color)
        self._text.tag_configure("ts", foreground=_TAG_COLORS["ts"],
                                  font=("Consolas", 9))

    # ── Public API ─────────────────────────────────────────────────────────

    def log(self, message: str) -> None:
        if not message:
            self._append("\n", "dim")
            return
        tag = _tag_for(message)
        ts = datetime.now().strftime("%H:%M:%S")
        self._text.configure(state="normal")
        self._text.insert("end", f"[{ts}] ", "ts")
        self._text.insert("end", message + "\n", tag)
        self._text.configure(state="disabled")
        self._text.see("end")

    def clear(self) -> None:
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.configure(state="disabled")

    def welcome(self) -> None:
        self.log("🚀 Code Agent ready.")
        self.log("   Open a folder containing architecture docs, then click ▶ Generate.")
        self.log("")

    # ── Internal ───────────────────────────────────────────────────────────

    def _append(self, text: str, tag: str = "info") -> None:
        self._text.configure(state="normal")
        self._text.insert("end", text, tag)
        self._text.configure(state="disabled")
        self._text.see("end")
