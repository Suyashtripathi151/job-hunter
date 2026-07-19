from __future__ import annotations

import customtkinter as ctk

from gui.pages.base_page_window import StaticPageWindow
from gui.widgets.link_label import LinkLabel


class ContactWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "Contact Us", geometry="480x420")

        self.add_paragraph("Job-Hunter is built and maintained by Suyash Tripathi. Reach out any time:")

        self.add_heading("Email")
        LinkLabel(self.body, "suyasht786@gmail.com", "mailto:suyasht786@gmail.com").pack(
            anchor="w", pady=(0, 8),
        )

        self.add_heading("Phone")
        ctk.CTkLabel(self.body, text="+91 6388810758", anchor="w").pack(anchor="w", pady=(0, 8))

        self.add_heading("LinkedIn")
        LinkLabel(
            self.body, "linkedin.com/in/suyash-tripathi-3b2345239",
            "https://www.linkedin.com/in/suyash-tripathi-3b2345239",
        ).pack(anchor="w", pady=(0, 8))
