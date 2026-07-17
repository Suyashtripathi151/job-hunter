"""Blocking login window shown before the main app when the user has no
valid session. Network calls run on a worker thread so the window stays
responsive; results are marshalled back via after()."""

from __future__ import annotations

import threading

import customtkinter as ctk

from api.client import ApiClient
from api.errors import ApiAuthError, ApiError, ApiLicenseError, ApiUnreachable
from config.config_manager import config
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
        self.title("Job Hunter - Sign In")
        self.geometry("420x400")
        self.resizable(False, False)

        frame = ctk.CTkFrame(self, corner_radius=12)
        frame.pack(fill="both", expand=True, padx=24, pady=24)

        ctk.CTkLabel(frame, text="Job Hunter", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(24, 2))
        ctk.CTkLabel(frame, text="Sign in with your Job Hunter account", text_color="#a0a0a0").pack(pady=(0, 14))

        self.email_entry = ctk.CTkEntry(frame, placeholder_text="Email", width=300)
        self.email_entry.pack(pady=6)
        self.password_entry = ctk.CTkEntry(frame, placeholder_text="Password", show="*", width=300)
        self.password_entry.pack(pady=6)
        self.password_entry.bind("<Return>", lambda _e: self._on_login())

        self.status_label = ctk.CTkLabel(frame, text=message, text_color="#e0a000", wraplength=300)
        self.status_label.pack(pady=(8, 0))

        self.login_button = ctk.CTkButton(frame, text="Sign In", width=300, command=self._on_login)
        self.login_button.pack(pady=14)

        server_label = str(config.get("server.base_url", ""))
        ctk.CTkLabel(frame, text=f"Server: {server_label}", text_color="#707070",
                     font=ctk.CTkFont(size=11)).pack(side="bottom", pady=(0, 10))

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def run(self) -> bool:
        self.email_entry.focus()
        self.mainloop()
        return self.success

    def _on_login(self) -> None:
        email = self.email_entry.get().strip()
        password = self.password_entry.get()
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
            self.after(0, self._login_failed, "Cannot reach the server. Check your connection and try again.")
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
