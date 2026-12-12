import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Dict, Optional


class FileTree(tk.Frame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, bg="#1e293b", **kwargs)
        self._root: Optional[Path] = None
        self._detected: set = set()
        self._build()

    def _build(self) -> None:
        # Header
        hdr = tk.Frame(self, bg="#1e293b", height=28)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(
            hdr, text="  EXPLORER",
            bg="#1e293b", fg="#64748b",
            font=("Consolas", 9, "bold"),
        ).pack(side="left", pady=4)

        # Style treeview to match dark theme
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Dark.Treeview",
            background="#1e293b",
            foreground="#94a3b8",
            fieldbackground="#1e293b",
            borderwidth=0,
            font=("Consolas", 11),
            rowheight=24,
        )
        style.configure("Dark.Treeview.Heading",
                         background="#0f172a", foreground="#475569", relief="flat")
        style.map(
            "Dark.Treeview",
            background=[("selected", "#1e3a5f")],
            foreground=[("selected", "#e2e8f0")],
        )

        container = tk.Frame(self, bg="#1e293b")
        container.pack(fill="both", expand=True)

        self._tree = ttk.Treeview(container, style="Dark.Treeview",
                                   show="tree", selectmode="browse")
        sb = tk.Scrollbar(container, command=self._tree.yview)
        self._tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._tree.pack(side="left", fill="both", expand=True)

        # Colour tags
        self._tree.tag_configure("arch",      foreground="#fbbf24")  # gold — detected docs
        self._tree.tag_configure("generated", foreground="#86efac")  # green — output dir
        self._tree.tag_configure("folder",    foreground="#93c5fd")  # blue  — folders
        self._tree.tag_configure("md",        foreground="#c4b5fd")  # purple — md files

    # ── Public API ─────────────────────────────────────────────────────────

    def load(self, folder: Path, detected: Optional[Dict] = None) -> None:
        self._root = folder
        self._detected = {
            str(p) for p in (detected or {}).values() if p is not None
        }
        self._tree.delete(*self._tree.get_children())
        self._insert_dir(folder, "")

    def refresh(self) -> None:
        if self._root:
            self.load(self._root)

    # ── Internal ───────────────────────────────────────────────────────────

    def _insert_dir(self, path: Path, parent: str) -> None:
        name = path.name or str(path)
        if name == "generated":
            icon, tag = "✨", "generated"
        else:
            icon, tag = "📁", "folder"
        node = self._tree.insert(
            parent, "end",
            iid=str(path),
            text=f"  {icon}  {name}",
            tags=(tag,),
            open=(parent == ""),   # expand root level only
        )
        self._populate(path, node)

    def _populate(self, folder: Path, parent: str) -> None:
        try:
            entries = sorted(
                folder.iterdir(),
                key=lambda p: (p.is_file(), p.name.lower()),
            )
        except PermissionError:
            return
        for entry in entries:
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                self._insert_dir(entry, parent)
            else:
                is_detected = str(entry) in self._detected
                if entry.suffix.lower() == ".md":
                    icon = "📋"
                    tag = ("arch",) if is_detected else ("md",)
                else:
                    icon = "📄"
                    tag = ("arch",) if is_detected else ()
                mark = "⭐ " if is_detected else "   "
                self._tree.insert(
                    parent, "end",
                    iid=str(entry),
                    text=f"{mark}{icon}  {entry.name}",
                    tags=tag,
                )
