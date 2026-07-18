from __future__ import annotations

import customtkinter as ctk

from gui.assets import get_logo_image
from gui.pages.base_page_window import StaticPageWindow


class AboutDeveloperWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "About Developer", geometry="520x460")

        logo = get_logo_image("icon_256.png", (80, 80))
        if logo is not None:
            ctk.CTkLabel(self.body, image=logo, text="").pack(pady=(4, 10))

        ctk.CTkLabel(self.body, text="JesterClub", font=ctk.CTkFont(size=18, weight="bold")).pack()

        self.add_placeholder_notice(
            "Placeholder bio — replace with the real developer/company introduction before release.",
        )
        self.add_paragraph(
            "JesterClub is an independent software studio building small, focused tools "
            "that remove tedious manual work from everyday tasks. Job-Hunter is our first "
            "public product, born out of the frustration of filling out the same job "
            "application form for the hundredth time.",
        )
        self.add_paragraph(
            "We're a small team who cares about shipping things that actually work, and "
            "about being upfront when something is still a placeholder (like this page).",
        )
