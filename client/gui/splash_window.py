"""Brief branded splash shown at startup, before the licensing/login and
browser-setup gates run. Same "owns its own mainloop, .run() returns"
shape as browser_setup_window.py."""

from __future__ import annotations

import customtkinter as ctk

from config.config_manager import config
from gui.assets import get_logo_image, set_window_icon

SPLASH_DURATION_MS = 1200


class SplashWindow(ctk.CTk):
    def __init__(self, duration_ms: int = SPLASH_DURATION_MS):
        super().__init__()
        self.duration_ms = duration_ms

        ctk.set_appearance_mode(config.get("app.theme", "dark"))
        self.overrideredirect(True)
        self.geometry("360x240")
        self.eval("tk::PlaceWindow . center")
        set_window_icon(self)

        frame = ctk.CTkFrame(self, corner_radius=12)
        frame.pack(fill="both", expand=True, padx=2, pady=2)

        logo = get_logo_image("icon_256.png", (96, 96))
        if logo is not None:
            ctk.CTkLabel(frame, image=logo, text="").pack(pady=(30, 10))

        ctk.CTkLabel(frame, text="Job-Hunter", font=ctk.CTkFont(size=20, weight="bold")).pack()
        ctk.CTkLabel(frame, text="Loading...", text_color="#a0a0a0").pack(pady=(4, 0))

    def run(self) -> None:
        self.after(self.duration_ms, self.destroy)
        self.mainloop()
