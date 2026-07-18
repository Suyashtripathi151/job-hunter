from __future__ import annotations

import customtkinter as ctk

from gui.pages.base_page_window import StaticPageWindow
from gui.widgets.link_label import LinkLabel


class ContactWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "Contact Us", geometry="480x420")

        self.add_placeholder_notice("Placeholder contact details — replace with real ones before release.")

        self.add_heading("Email")
        LinkLabel(self.body, "support@jesterclub.dev", "mailto:support@jesterclub.dev").pack(
            anchor="w", pady=(0, 8),
        )

        self.add_heading("Phone")
        ctk.CTkLabel(self.body, text="+1 (555) 010-1234", anchor="w").pack(anchor="w", pady=(0, 8))

        self.add_heading("Website")
        LinkLabel(self.body, "www.jesterclub.dev", "https://www.jesterclub.dev").pack(anchor="w", pady=(0, 8))

        self.add_heading("Social")
        socials = ctk.CTkFrame(self.body, fg_color="transparent")
        socials.pack(fill="x", pady=(0, 8))
        LinkLabel(socials, "Twitter / X", "https://x.com/jesterclub").pack(anchor="w", pady=2)
        LinkLabel(socials, "LinkedIn", "https://www.linkedin.com/company/jesterclub").pack(anchor="w", pady=2)
        LinkLabel(socials, "GitHub", "https://github.com/jesterclub").pack(anchor="w", pady=2)
