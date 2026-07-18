"""One-time "downloading browser components" window, shown at first
launch when Playwright's bundled Chromium hasn't been downloaded yet
(installers don't bundle it - see automation/browser_bootstrap.py).
Runs the download on a worker thread so the window stays responsive."""

from __future__ import annotations

import threading

import customtkinter as ctk

from automation.browser_bootstrap import install_chromium
from config.config_manager import config
from gui.assets import get_logo_image, set_window_icon
from utils.logger import get_logger

logger = get_logger(__name__)


class BrowserSetupWindow(ctk.CTk):
    """Run with `.run()` - returns True once the browser is ready, False
    if the user closed the window without completing setup."""

    def __init__(self):
        super().__init__()
        self.success = False

        ctk.set_appearance_mode(config.get("app.theme", "dark"))
        self.title("Job-Hunter — First-Time Setup")
        self.geometry("440x280")
        self.resizable(False, False)
        set_window_icon(self)

        frame = ctk.CTkFrame(self, corner_radius=12)
        frame.pack(fill="both", expand=True, padx=24, pady=24)

        logo = get_logo_image("icon_256.png", (48, 48))
        if logo is not None:
            ctk.CTkLabel(frame, image=logo, text="").pack(pady=(16, 4))

        ctk.CTkLabel(frame, text="Setting up Job-Hunter", font=ctk.CTkFont(size=18, weight="bold")).pack(pady=(0, 6))
        self.status_label = ctk.CTkLabel(
            frame, text="Downloading browser components (one-time, ~150 MB)...",
            wraplength=360, justify="left",
        )
        self.status_label.pack(pady=(0, 14))

        self.progress = ctk.CTkProgressBar(frame, width=340, mode="indeterminate")
        self.progress.pack(pady=6)
        self.progress.start()

        self.retry_button = ctk.CTkButton(frame, text="Retry", command=self._start, width=140)
        # Hidden until a failure occurs.

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def run(self) -> bool:
        self.after(200, self._start)
        self.mainloop()
        return self.success

    def _start(self) -> None:
        self.retry_button.pack_forget()
        self.progress.pack(pady=6)
        self.progress.start()
        self.status_label.configure(text="Downloading browser components (one-time, ~150 MB)...",
                                    text_color=("gray10", "gray90"))
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        ok, message = install_chromium()
        self.after(0, self._finished, ok, message)

    def _finished(self, ok: bool, message: str) -> None:
        self.progress.stop()
        if ok:
            self.success = True
            self.destroy()
            return
        self.progress.pack_forget()
        self.status_label.configure(text=message, text_color="#e05050")
        self.retry_button.pack(pady=6)

    def _on_close(self) -> None:
        self.success = False
        self.destroy()
