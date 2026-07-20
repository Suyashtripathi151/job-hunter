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
from api.errors import ApiAuthError, ApiEmailNotVerifiedError, ApiError, ApiLicenseError, ApiUnreachable
from config.config_manager import config
from gui.assets import get_logo_image, set_window_icon
from gui.signup_window import SignupWindow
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
        self.geometry("440x540")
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

        # Controls whether the session (not the password - that's never
        # stored) survives to the next launch. Checked by default to
        # match the app's long-standing stay-logged-in behavior.
        self.remember_me_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(frame, text="Remember me", variable=self.remember_me_var).pack(
            anchor="w", padx=4, pady=(0, 4),
        )

        self.status_label = ctk.CTkLabel(frame, text=message, text_color="#e0a000", wraplength=340, justify="left")
        self.status_label.pack(pady=(8, 0))

        self.login_button = ctk.CTkButton(frame, text="Sign In", width=300, command=self._on_login)
        self.login_button.pack(pady=14)

        self.resend_button = ctk.CTkButton(
            frame, text="Resend verification email", width=300, fg_color="transparent",
            border_width=1, command=self._on_resend_verification,
        )
        # Packed only after a login attempt reports an unverified email.

        create_account_row = ctk.CTkFrame(frame, fg_color="transparent")
        create_account_row.pack(pady=(4, 0))
        ctk.CTkLabel(create_account_row, text="New here?", text_color="#a0a0a0").pack(side="left")
        ctk.CTkButton(
            create_account_row, text="Create account", width=0, fg_color="transparent",
            hover=False, text_color=("#3a7ebf", "#5fa8ff"), command=self._on_create_account,
        ).pack(side="left", padx=(4, 0))

        # The initial geometry() above is just a starting guess; actual
        # content height varies with OS font/DPI scaling, so it's common
        # for the last row or two (e.g. "Create account") to get clipped
        # below the window edge. Re-measure after layout and grow the
        # window to fit before locking it non-resizable.
        self.update_idletasks()
        width = max(440, frame.winfo_reqwidth() + 48)
        height = max(540, frame.winfo_reqheight() + 48)
        self.geometry(f"{width}x{height}")
        self.resizable(False, False)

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

        self.resend_button.pack_forget()
        self.login_button.configure(state="disabled", text="Signing in...")
        self._set_status("")
        self.api.session.set_remember_me(self.remember_me_var.get())
        threading.Thread(target=self._login_worker, args=(email, password), daemon=True).start()

    def _login_worker(self, email: str, password: str) -> None:
        try:
            bundle = self.api.login(email, password)
        except ApiEmailNotVerifiedError:
            self.after(0, self._login_failed,
                      "Verify your email before signing in - check your inbox for the link we sent.", email)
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

    def _login_failed(self, message: str, unverified_email: str = "") -> None:
        self.login_button.configure(state="normal", text="Sign In")
        self._set_status(message, error=True)
        if unverified_email:
            self._pending_resend_email = unverified_email
            self.resend_button.pack(pady=(0, 6))

    def _login_succeeded(self) -> None:
        self.success = True
        self.destroy()

    def _set_status(self, message: str, error: bool = False) -> None:
        self.status_label.configure(text=message, text_color="#e05050" if error else "#e0a000")

    def _on_resend_verification(self) -> None:
        email = getattr(self, "_pending_resend_email", "") or self.email_entry.get().strip()
        if not email:
            return
        self.resend_button.configure(state="disabled", text="Sending...")
        threading.Thread(target=self._resend_worker, args=(email,), daemon=True).start()

    def _resend_worker(self, email: str) -> None:
        try:
            self.api.resend_verification(email)
        except Exception:
            logger.exception("Resend verification failed")
        # Always show the same neutral confirmation - the endpoint itself
        # doesn't reveal whether the account exists, so neither should we.
        self.after(0, self._resend_done)

    def _resend_done(self) -> None:
        self.resend_button.configure(state="normal", text="Resend verification email")
        self._set_status("If that account exists, a new verification email is on its way.")

    def _on_create_account(self) -> None:
        signup = SignupWindow(self, self.api, server_url=self.server_entry.get().strip())
        signup.grab_set()
        self.wait_window(signup)
        if signup.created_email:
            self.email_entry.delete(0, "end")
            self.email_entry.insert(0, signup.created_email)
            self.password_entry.delete(0, "end")
            self._set_status(f"Account created. Check {signup.created_email} for a verification link, then sign in.")

    def _on_close(self) -> None:
        self.success = False
        self.destroy()
