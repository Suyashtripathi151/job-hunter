from __future__ import annotations

import customtkinter as ctk

from gui.assets import get_logo_image
from gui.pages.base_page_window import StaticPageWindow


class BuyMeACoffeeWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "Buy Me a Coffee", geometry="440x420")

        logo = get_logo_image("icon_256.png", (72, 72))
        if logo is not None:
            ctk.CTkLabel(self.body, image=logo, text="").pack(pady=(4, 10))

        self.add_paragraph(
            "If Job-Hunter has saved you time, consider chipping in for a coffee - it "
            "keeps JesterClub caffeinated and building.",
        )
        self.add_placeholder_notice("Placeholder — payment integration isn't wired up yet.")

        self.status_label = ctk.CTkLabel(self.body, text="", text_color="#e0a000")
        self.status_label.pack(pady=(4, 8))

        amounts = ctk.CTkFrame(self.body, fg_color="transparent")
        amounts.pack(pady=4)
        for amount in ("$5", "$10", "$20"):
            ctk.CTkButton(
                amounts, text=amount, width=80,
                command=lambda a=amount: self._on_donate(a),
            ).pack(side="left", padx=6)

    def _on_donate(self, amount: str) -> None:
        self.status_label.configure(text=f"Payment integration coming soon (selected {amount}).")
