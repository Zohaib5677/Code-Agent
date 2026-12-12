import customtkinter as ctk
import config


class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Settings — Code Agent")
        self.geometry("580x320")
        self.resizable(False, False)
        self.grab_set()
        self.after(50, self.lift)
        self._build()

    def _build(self) -> None:
        ctk.CTkLabel(
            self, text="DeepSeek API Key",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).pack(pady=(24, 4))
        ctk.CTkLabel(
            self,
            text="Stored locally at  ~/.codeagent/config.json  — never sent anywhere else.",
            text_color="#64748b",
            font=ctk.CTkFont(size=11),
        ).pack()

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=14)

        self._key_var = ctk.StringVar(value=config.get("api_key"))
        self._entry = ctk.CTkEntry(
            row, textvariable=self._key_var,
            show="•", height=38, font=ctk.CTkFont(size=12),
        )
        self._entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._show_btn = ctk.CTkButton(
            row, text="Show", width=70, height=38,
            fg_color="#1e293b", hover_color="#334155",
            command=self._toggle_show,
        )
        self._show_btn.pack(side="left")

        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(pady=4)

        ctk.CTkButton(
            btn_row, text="Test Connection", width=150, height=36,
            fg_color="#0f172a", border_width=1, border_color="#334155",
            hover_color="#1e293b",
            command=self._test,
        ).pack(side="left", padx=5)
        ctk.CTkButton(
            btn_row, text="Save", width=100, height=36,
            fg_color="#2563eb", hover_color="#1d4ed8",
            command=self._save,
        ).pack(side="left", padx=5)
        ctk.CTkButton(
            btn_row, text="Cancel", width=100, height=36,
            fg_color="#374151", hover_color="#4b5563",
            command=self.destroy,
        ).pack(side="left", padx=5)

        self._status = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=11))
        self._status.pack(pady=6)

    def _toggle_show(self) -> None:
        if self._entry.cget("show") == "•":
            self._entry.configure(show="")
            self._show_btn.configure(text="Hide")
        else:
            self._entry.configure(show="•")
            self._show_btn.configure(text="Show")

    def _test(self) -> None:
        from api import DeepSeekClient
        key = self._key_var.get().strip()
        if not key:
            self._set_status("Enter an API key first.", "#fbbf24")
            return
        self._set_status("Testing connection…", "#64748b")
        self.update()
        try:
            ok, detail = DeepSeekClient(key).test()
            if ok:
                self._set_status("✅  Connection successful!", "#4ade80")
            else:
                # Trim long error messages but show the key part
                short = detail[:120] if len(detail) > 120 else detail
                self._set_status(f"❌  {short}", "#f87171")
        except Exception as exc:
            self._set_status(f"❌  {exc}", "#f87171")

    def _save(self) -> None:
        key = self._key_var.get().strip()
        config.set("api_key", key)
        self._set_status("✅  Saved!", "#4ade80")
        self.after(900, self.destroy)

    def _set_status(self, msg: str, color: str) -> None:
        self._status.configure(text=msg, text_color=color)
