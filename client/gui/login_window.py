"""Blocking login window shown before the main app when the user has no
valid session. Network calls run on a worker thread so the window stays
responsive; results are marshalled back via after().

The Server field makes the backend address a per-install, in-UI setting
rather than something baked into the build - the same installer works
against any deployment; whoever hands a user their login also tells
them the server address once, and it's remembered after that."""

from __future__ import annotations

import threading

import customtkinter as ctk

from api.client import ApiClient
from api.errors import ApiAuthError, ApiError, ApiLicenseError, ApiUnreachable
from config.config_manager import config
from gui.assets import get_logo_image, set_window_icon
from utils.logger import get_logger

logger = get_logger(__name__)


class LoginWindow(ctk.CTk):
    """Run with `.run()` - returns True once logged in, False if the
    user closed the window without logging in."""

    def __init__(self, api: ApiClient, message: str = ""):
        super().__init__()
        self.api = api
        self.success = False

        ctk.set_appearance_mode(config.get("app.theme", "dark"))
        self.title("Job-Hunter — Sign In")
        self.geometry("440x500")
        self.resizable(False, False)
        set_window_icon(self)

        frame = ctk.CTkFrame(self, corner_radius=12)
        frame.pack(fill="both", expand=True, padx=24, pady=24)

        logo = get_logo_image("icon_256.png", (64, 64))
        if logo is not None:
            ctk.CTkLabel(frame, image=logo, text="").pack(pady=(20, 4))

        ctk.CTkLabel(frame, text="Job-Hunter", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(0, 2))
        ctk.CTkLabel(frame, text="Sign in with your Job-Hunter account", text_color="#a0a0a0").pack(pady=(0, 14))

        ctk.CTkLabel(frame, text="Server", text_color="#a0a0a0", anchor="w").pack(fill="x", padx=4)
        self.server_entry = ctk.CTkEntry(
            frame, placeholder_text="https://api.yourcompany.com", width=300,
        )
        if self.api.base_url:
            self.server_entry.insert(0, self.api.base_url)
        self.server_entry.pack(pady=(2, 12))

        ctk.CTkLabel(frame, text="Email", text_color="#a0a0a0", anchor="w").pack(fill="x", padx=4)
        self.email_entry = ctk.CTkEntry(frame, placeholder_text="you@example.com", width=300)
        self.email_entry.pack(pady=(2, 8))

        ctk.CTkLabel(frame, text="Password", text_color="#a0a0a0", anchor="w").pack(fill="x", padx=4)
        self.password_entry = ctk.CTkEntry(frame, placeholder_text="Password", show="*", width=300)
        self.password_entry.pack(pady=(2, 6))
        self.password_entry.bind("<Return>", lambda _e: self._on_login())

        self.status_label = ctk.CTkLabel(frame, text=message, text_color="#e0a000", wraplength=340, justify="left")
        self.status_label.pack(pady=(8, 0))

        self.login_button = ctk.CTkButton(frame, text="Sign In", width=300, command=self._on_login)
        self.login_button.pack(pady=14)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def run(self) -> bool:
        (self.email_entry if self.api.base_url else self.server_entry).focus()
        self.mainloop()
        return self.success

    def _on_login(self) -> None:
        server_url = self.server_entry.get().strip()
        email = self.email_entry.get().strip()
        password = self.password_entry.get()

        try:
            self.api.set_base_url(server_url)
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return

        if not email or not password:
            self._set_status("Enter your email and password.", error=True)
            return

        self.login_button.configure(state="disabled", text="Signing in...")
        self._set_status("")
        threading.Thread(target=self._login_worker, args=(email, password), daemon=True).start()

    def _login_worker(self, email: str, password: str) -> None:
        try:
            bundle = self.api.login(email, password)
        except ApiAuthError:
            self.after(0, self._login_failed, "Incorrect email or password.")
        except ApiLicenseError as exc:
            self.after(0, self._login_failed, str(exc))
        except ApiUnreachable:
            self.after(0, self._login_failed,
                      "Cannot reach that server. Check the address and your connection, then try again.")
        except ApiError as exc:
            self.after(0, self._login_failed, f"Login failed: {exc}")
        except Exception as exc:  # never leave the button stuck
            logger.exception("Unexpected login failure")
            self.after(0, self._login_failed, f"Unexpected error: {exc}")
        else:
            license_payload = bundle.get("license") or {}
            if not license_payload.get("active"):
                # Login succeeded but the subscription can't operate;
                # let the user in so they can see why in Settings.
                logger.warning("Logged in with inactive license: %s", license_payload.get("status"))
            self.after(0, self._login_succeeded)

    def _login_failed(self, message: str) -> None:
        self.login_button.configure(state="normal", text="Sign In")
        self._set_status(message, error=True)

    def _login_succeeded(self) -> None:
        self.success = True
        self.destroy()

    def _set_status(self, message: str, error: bool = False) -> None:
        self.status_label.configure(text=message, text_color="#e05050" if error else "#e0a000")

    def _on_close(self) -> None:
        self.success = False
        self.destroy()
