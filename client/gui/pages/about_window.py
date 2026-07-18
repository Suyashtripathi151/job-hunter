from __future__ import annotations

import customtkinter as ctk

from gui.assets import get_logo_image
from gui.pages.base_page_window import StaticPageWindow
from gui.theme import BRAND_TEXT_MUTED
from utils.version import APP_VERSION


class AboutWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "About", geometry="520x460")

        logo = get_logo_image("icon_256.png", (96, 96))
        if logo is not None:
            ctk.CTkLabel(self.body, image=logo, text="").pack(pady=(4, 10))

        ctk.CTkLabel(self.body, text="Job-Hunter", font=ctk.CTkFont(size=20, weight="bold")).pack()
        ctk.CTkLabel(
            self.body, text=f"Version {APP_VERSION}", text_color=BRAND_TEXT_MUTED,
        ).pack(pady=(2, 16))

        self.add_paragraph(
            "Job-Hunter automates the repetitive parts of applying to jobs on Naukri - "
            "searching, filtering, and filling out application forms - so you can spend "
            "your time on the applications that actually need a human touch.",
        )
        self.add_paragraph("Developed and maintained by JesterClub.", muted=True)

        ctk.CTkButton(
            self.body, text="About the Developer", command=lambda: master.open_about_developer(),
        ).pack(pady=(8, 0))
