"""Modal "Create account" dialog opened from LoginWindow. Submits a
signup request and, on success, hands the created email back to the
caller so the login form can be prefilled - the account still needs
email verification before it can actually sign in, so this window
never logs the user in itself."""

from __future__ import annotations

import threading

import customtkinter as ctk

from api.client import ApiClient
from api.errors import ApiError, ApiHttpError, ApiUnreachable
from gui.assets import set_window_icon
from utils.logger import get_logger

logger = get_logger(__name__)


class SignupWindow(ctk.CTkToplevel):
    def __init__(self, parent: ctk.CTk, api: ApiClient, server_url: str = ""):
        super().__init__(parent)
        self.api = api
        self.server_url = server_url
        self.created_email = ""

        self.title("Job-Hunter — Create Account")
        self.geometry("400x460")
        self.transient(parent)
        set_window_icon(self)

        frame = ctk.CTkFrame(self, corner_radius=12)
        frame.pack(fill="both", expand=True, padx=20, pady=20)

        ctk.CTkLabel(frame, text="Create your account", font=ctk.CTkFont(size=18, weight="bold")).pack(pady=(16, 2))
        ctk.CTkLabel(
            frame, text="We'll email you a link to verify your address before you can sign in.",
            text_color="#a0a0a0", wraplength=320, justify="left",
        ).pack(pady=(0, 14))

        ctk.CTkLabel(frame, text="Full name", text_color="#a0a0a0", anchor="w").pack(fill="x", padx=4)
        self.name_entry = ctk.CTkEntry(frame, placeholder_text="Jane Doe", width=280)
        self.name_entry.pack(pady=(2, 8))

        ctk.CTkLabel(frame, text="Email", text_color="#a0a0a0", anchor="w").pack(fill="x", padx=4)
        self.email_entry = ctk.CTkEntry(frame, placeholder_text="you@example.com", width=280)
        self.email_entry.pack(pady=(2, 8))

        ctk.CTkLabel(frame, text="Password", text_color="#a0a0a0", anchor="w").pack(fill="x", padx=4)
        self.password_entry = ctk.CTkEntry(frame, placeholder_text="At least 8 characters", show="*", width=280)
        self.password_entry.pack(pady=(2, 8))

        ctk.CTkLabel(frame, text="Confirm password", text_color="#a0a0a0", anchor="w").pack(fill="x", padx=4)
        self.confirm_entry = ctk.CTkEntry(frame, placeholder_text="Repeat password", show="*", width=280)
        self.confirm_entry.pack(pady=(2, 6))
        self.confirm_entry.bind("<Return>", lambda _e: self._on_submit())

        self.status_label = ctk.CTkLabel(frame, text="", text_color="#e05050", wraplength=320, justify="left")
        self.status_label.pack(pady=(8, 0))

        self.submit_button = ctk.CTkButton(frame, text="Create Account", width=280, command=self._on_submit)
        self.submit_button.pack(pady=14)

        # Re-measure after layout (DPI/font scaling can make content taller
        # than the initial guess) so the submit button never ends up
        # clipped below the window edge, then lock the corrected size.
        self.update_idletasks()
        width = max(400, frame.winfo_reqwidth() + 40)
        height = max(460, frame.winfo_reqheight() + 40)
        self.geometry(f"{width}x{height}")
        self.resizable(False, False)

        self.name_entry.focus()
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def _on_submit(self) -> None:
        if self.server_url:
            try:
                self.api.set_base_url(self.server_url)
            except ValueError as exc:
                self._set_status(str(exc))
                return
        elif not self.api.base_url:
            self._set_status("Enter the server address on the sign-in screen first.")
            return

        full_name = self.name_entry.get().strip()
        email = self.email_entry.get().strip()
        password = self.password_entry.get()
        confirm = self.confirm_entry.get()

        if not email or not password:
            self._set_status("Enter your email and a password.")
            return
        if len(password) < 8:
            self._set_status("Password must be at least 8 characters.")
            return
        if password != confirm:
            self._set_status("Passwords don't match.")
            return

        self.submit_button.configure(state="disabled", text="Creating account...")
        self._set_status("")
        threading.Thread(target=self._signup_worker, args=(email, password, full_name), daemon=True).start()

    def _signup_worker(self, email: str, password: str, full_name: str) -> None:
        try:
            self.api.signup(email, password, full_name)
        except ApiHttpError as exc:
            if exc.status == 409:
                self.after(0, self._signup_failed, "An account with that email already exists.")
            else:
                self.after(0, self._signup_failed, f"Could not create account: {exc}")
        except ApiUnreachable:
            self.after(0, self._signup_failed,
                      "Cannot reach that server. Check the address and your connection, then try again.")
        except ApiError as exc:
            self.after(0, self._signup_failed, f"Could not create account: {exc}")
        except Exception as exc:  # never leave the button stuck
            logger.exception("Unexpected signup failure")
            self.after(0, self._signup_failed, f"Unexpected error: {exc}")
        else:
            self.after(0, self._signup_succeeded, email)

    def _signup_failed(self, message: str) -> None:
        self.submit_button.configure(state="normal", text="Create Account")
        self._set_status(message)

    def _signup_succeeded(self, email: str) -> None:
        self.created_email = email
        self.destroy()

    def _set_status(self, message: str) -> None:
        self.status_label.configure(text=message)
