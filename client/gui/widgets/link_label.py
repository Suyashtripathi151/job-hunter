"""Clickable hyperlink-styled label, for Contact Us / About / footer links."""

from __future__ import annotations

import webbrowser

import customtkinter as ctk

from gui.theme import BRAND_BLUE


class LinkLabel(ctk.CTkLabel):
    def __init__(self, master, text: str, url: str, **kwargs):
        super().__init__(
            master, text=text, text_color=BRAND_BLUE, cursor="hand2",
            font=ctk.CTkFont(underline=True), **kwargs,
        )
        self.url = url
        self.bind("<Button-1>", lambda _e: webbrowser.open(self.url))
