from __future__ import annotations

import urllib.parse

import customtkinter as ctk

from gui.assets import get_logo_image
from gui.pages.base_page_window import StaticPageWindow

UPI_ID = "suyasht786@oksbi"
PAYEE_NAME = "Suyash Tripathi"


class BuyMeACoffeeWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "Buy Me a Coffee", geometry="440x420")

        logo = get_logo_image("icon_256.png", (72, 72))
        if logo is not None:
            ctk.CTkLabel(self.body, image=logo, text="").pack(pady=(4, 10))

        self.add_paragraph(
            "If Job-Hunter has saved you time, consider chipping in for a coffee - it "
            "keeps me caffeinated and building. Pay via UPI using the ID below from any "
            "UPI app (GPay, PhonePe, Paytm, ...).",
        )

        self.add_heading("UPI ID")
        upi_row = ctk.CTkFrame(self.body, fg_color="transparent")
        upi_row.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(upi_row, text=UPI_ID, font=ctk.CTkFont(size=15, weight="bold")).pack(side="left")
        ctk.CTkButton(upi_row, text="Copy", width=70, command=self._copy_upi_id).pack(side="right")

        self.status_label = ctk.CTkLabel(self.body, text="", text_color="#4caf50")
        self.status_label.pack(pady=(4, 8), anchor="w")

        amounts = ctk.CTkFrame(self.body, fg_color="transparent")
        amounts.pack(pady=4, anchor="w")
        ctk.CTkLabel(amounts, text="Copy a payment link for:", text_color="#a0a0a0").pack(anchor="w", pady=(0, 4))
        buttons = ctk.CTkFrame(amounts, fg_color="transparent")
        buttons.pack(anchor="w")
        for amount in (50, 100, 200):
            ctk.CTkButton(
                buttons, text=f"₹{amount}", width=80,
                command=lambda a=amount: self._copy_upi_link(a),
            ).pack(side="left", padx=(0, 6))

    def _copy_upi_id(self) -> None:
        self._copy(UPI_ID, "UPI ID copied to clipboard.")

    def _copy_upi_link(self, amount: int) -> None:
        params = {"pa": UPI_ID, "pn": PAYEE_NAME, "am": str(amount), "cu": "INR"}
        link = "upi://pay?" + urllib.parse.urlencode(params)
        self._copy(link, f"₹{amount} payment link copied - open it on your phone in a UPI app.")

    def _copy(self, text: str, message: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_label.configure(text=message)
