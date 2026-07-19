from __future__ import annotations

import customtkinter as ctk

from gui.assets import get_logo_image
from gui.pages.base_page_window import StaticPageWindow
from gui.widgets.link_label import LinkLabel


class AboutDeveloperWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "About Developer", geometry="520x460")

        logo = get_logo_image("icon_256.png", (80, 80))
        if logo is not None:
            ctk.CTkLabel(self.body, image=logo, text="").pack(pady=(4, 10))

        ctk.CTkLabel(self.body, text="Suyash Tripathi", font=ctk.CTkFont(size=18, weight="bold")).pack()
        ctk.CTkLabel(self.body, text="Software Engineer - JesterClub", text_color="#a0a0a0").pack(pady=(0, 12))

        self.add_paragraph(
            "I'm a software engineer working across Java, Go, and Python, with a "
            "particular interest in cybersecurity and computer networking. Job-Hunter "
            "started as a personal project to automate my own repetitive job-application "
            "grind on Naukri - after it kept saving me hours every week, I decided to "
            "clean it up and share it so it could do the same for other job seekers.",
        )
        self.add_paragraph(
            "JesterClub is the name I build and ship personal projects under. Job-Hunter "
            "is the first of them to go public.",
        )

        self.add_heading("Connect")
        LinkLabel(
            self.body, "linkedin.com/in/suyash-tripathi-3b2345239",
            "https://www.linkedin.com/in/suyash-tripathi-3b2345239",
        ).pack(anchor="w", pady=(0, 4))
        LinkLabel(self.body, "suyasht786@gmail.com", "mailto:suyasht786@gmail.com").pack(anchor="w")
