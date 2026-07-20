"""Branded header bar shown above the main tabview: logo/wordmark on the
left, a "More" menu on the right for the informational pages (About,
Contact, legal, support) that don't belong as work tabs."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

import customtkinter as ctk

from gui.assets import get_logo_image
from gui.theme import BRAND_TEXT_MUTED
from utils.version import APP_VERSION

MenuCallbacks = dict[str, Callable[[], None]]


class HeaderBar(ctk.CTkFrame):
    def __init__(self, master, callbacks: MenuCallbacks, user: dict | None = None, **kwargs):
        super().__init__(master, corner_radius=0, height=56, fg_color=("#e5e5e5", "#161616"), **kwargs)
        self.grid_propagate(False)
        self.callbacks = callbacks

        self.columnconfigure(0, weight=1)

        brand = ctk.CTkFrame(self, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w", padx=16, pady=8)

        logo = get_logo_image("icon_64.png", (36, 36))
        if logo is not None:
            ctk.CTkLabel(brand, image=logo, text="").pack(side="left", padx=(0, 10))

        text_col = ctk.CTkFrame(brand, fg_color="transparent")
        text_col.pack(side="left")
        ctk.CTkLabel(text_col, text="Job-Hunter", font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(
            text_col, text=f"by JesterClub  ·  v{APP_VERSION}", font=ctk.CTkFont(size=11),
            text_color=BRAND_TEXT_MUTED,
        ).pack(anchor="w")

        user = user or {}
        display_name = user.get("full_name") or user.get("email") or ""
        if display_name:
            ctk.CTkLabel(
                self, text=f"Welcome, {display_name}", font=ctk.CTkFont(size=13),
            ).grid(row=0, column=1, sticky="e", padx=(16, 16), pady=8)

        self.more_button = ctk.CTkButton(
            self, text="More ▾", width=90, command=self._show_more_menu,
        )
        self.more_button.grid(row=0, column=2, sticky="e", padx=(0, 16), pady=8)

    def _show_more_menu(self) -> None:
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="About", command=self.callbacks["about"])
        menu.add_command(label="About Developer", command=self.callbacks["about_developer"])
        menu.add_command(label="Contact Us", command=self.callbacks["contact"])
        menu.add_command(label="Terms & Conditions", command=self.callbacks["terms"])
        menu.add_command(label="Privacy Policy", command=self.callbacks["privacy"])
        menu.add_separator()
        menu.add_command(label="☕ Buy Me a Coffee", command=self.callbacks["buy_me_a_coffee"])

        x = self.more_button.winfo_rootx()
        y = self.more_button.winfo_rooty() + self.more_button.winfo_height()
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()
