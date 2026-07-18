"""Common chrome for the informational popup pages opened from the header
bar's "More" menu (About, Contact Us, Terms & Conditions, ...). Subclasses
just populate self.body via the add_* helpers below."""

from __future__ import annotations

import customtkinter as ctk

from gui.assets import get_logo_image, set_window_icon
from gui.theme import BRAND_TEXT_MUTED


class StaticPageWindow(ctk.CTkToplevel):
    def __init__(self, master, page_title: str, geometry: str = "560x520"):
        super().__init__(master)
        self.title(f"Job-Hunter — {page_title}")
        self.geometry(geometry)
        self.minsize(420, 320)
        set_window_icon(self)
        self.transient(master)

        # Leaves room for the body's own padding + scrollbar so wrapped
        # paragraphs don't overrun the visible window (window width is
        # the part before "x" in `geometry`).
        window_width = int(geometry.split("x")[0])
        self._wraplength = max(240, window_width - 100)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(20, 4))
        logo = get_logo_image("icon_64.png", (28, 28))
        if logo is not None:
            ctk.CTkLabel(header, image=logo, text="").pack(side="left", padx=(0, 8))
        ctk.CTkLabel(header, text=page_title, font=ctk.CTkFont(size=18, weight="bold")).pack(side="left")

        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=20, pady=(4, 12))

        ctk.CTkButton(self, text="Close", width=100, command=self.destroy).pack(pady=(0, 16))

    def add_heading(self, text: str) -> ctk.CTkLabel:
        label = ctk.CTkLabel(self.body, text=text, font=ctk.CTkFont(size=15, weight="bold"), anchor="w")
        label.pack(fill="x", pady=(14, 4))
        return label

    def add_paragraph(self, text: str, muted: bool = False) -> ctk.CTkLabel:
        label = ctk.CTkLabel(
            self.body, text=text, anchor="w", justify="left", wraplength=self._wraplength,
            text_color=BRAND_TEXT_MUTED if muted else None,
        )
        label.pack(fill="x", pady=(0, 8))
        return label

    def add_placeholder_notice(self, text: str = "Placeholder content — replace before release.") -> ctk.CTkLabel:
        label = ctk.CTkLabel(
            self.body, text=text, anchor="w", justify="left", wraplength=self._wraplength,
            text_color="#e0a000", font=ctk.CTkFont(size=12, weight="bold"),
        )
        label.pack(fill="x", pady=(0, 10))
        return label
