"""Plan tab: shows the signed-in user's current subscription plan and
usage, plus the other plans they can request to switch into. Upgrade
requests go to the server for an admin to approve/reject (see
api/client.py's list_plans/request_plan_upgrade/get_my_upgrade_request
and job-hunter-server's app/api/v1/plans.py) - this tab never changes
the plan itself, only asks for the change."""

from __future__ import annotations

import threading
from tkinter import messagebox

import customtkinter as ctk

from api.errors import ApiError, ApiHttpError

REQUEST_ERROR_MESSAGES = {
    "already_on_plan": "You're already on that plan.",
    "request_already_pending": "You already have a pending upgrade request. Wait for it to be reviewed.",
    "plan_not_found": "That plan is no longer available.",
}


class PlanTab(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app

        self.scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll.pack(fill="both", expand=True)

        self.current_card = ctk.CTkFrame(self.scroll, corner_radius=10)
        self.current_card.pack(fill="x", padx=14, pady=(14, 8))
        self.current_title = ctk.CTkLabel(
            self.current_card, text="Your Plan", font=ctk.CTkFont(size=16, weight="bold"),
        )
        self.current_title.pack(anchor="w", padx=16, pady=(14, 2))
        self.current_body = ctk.CTkLabel(
            self.current_card, text="Loading...", justify="left", anchor="w", text_color="#a0a0a0",
        )
        self.current_body.pack(anchor="w", padx=16, pady=(0, 14))

        self.request_banner = ctk.CTkLabel(
            self.scroll, text="", justify="left", anchor="w", wraplength=760, text_color="#e0a000",
        )
        # Packed only when a pending/decided request exists - see load().

        self.plans_header = ctk.CTkLabel(
            self.scroll, text="Available Plans", font=ctk.CTkFont(size=16, weight="bold"),
        )
        self.plans_header.pack(anchor="w", padx=14, pady=(10, 6))

        self.plans_container = ctk.CTkFrame(self.scroll, fg_color="transparent")
        self.plans_container.pack(fill="x", padx=14)

        self.load()

    # ------------------------------------------------------------------ #

    def load(self) -> None:
        api = getattr(self.app, "api", None)
        if api is None or not api.enabled:
            self.current_body.configure(text="No server configured.")
            return
        self.current_body.configure(text="Loading...")
        threading.Thread(target=self._load_worker, args=(api,), daemon=True).start()

    def _load_worker(self, api) -> None:
        try:
            me = api.get_me()
            plans = api.list_plans()
            pending_request = api.get_my_upgrade_request()
        except Exception as exc:
            self.after(0, lambda: self.current_body.configure(text=f"Could not load plan info: {exc}"))
            return
        self.after(0, self._render, me, plans, pending_request)

    def _render(self, me: dict, plans: list[dict], pending_request: dict | None) -> None:
        lic = me.get("license") or {}
        usage = me.get("usage") or {}
        limits = lic.get("limits") or {}
        current_plan_name = lic.get("plan")
        status = "Active" if lic.get("active") else f"NOT ACTIVE ({lic.get('status', 'unknown')})"
        expires = lic.get("expires_at") or "never"
        self.current_body.configure(text=(
            f"Plan: {current_plan_name or '-'}    Status: {status}    Expires: {expires}\n"
            f"Applications today: {usage.get('applications_today', 0)} / "
            f"{limits.get('max_applications_per_day', '-')}\n"
            f"AI requests today: {usage.get('ai_today', 0)} / {limits.get('max_ai_requests_per_day', '-')}"
            f"    This month: {usage.get('ai_month', 0)} / {limits.get('max_ai_requests_per_month', '-')}"
        ))

        self._render_request_banner(pending_request)

        for child in self.plans_container.winfo_children():
            child.destroy()
        has_pending = bool(pending_request and pending_request.get("status") == "pending")
        for plan in plans:
            self._build_plan_card(plan, current_plan_name, has_pending)

    def _render_request_banner(self, request: dict | None) -> None:
        self.request_banner.pack_forget()
        if not request:
            return
        status = request.get("status")
        plan_name = request.get("requested_plan", "?")
        if status == "pending":
            text = f"Upgrade request pending: {plan_name} - waiting for admin review."
            color = "#e0a000"
        elif status == "approved":
            text = f"Your last upgrade request ({plan_name}) was approved."
            color = "#3fae5a"
        elif status == "rejected":
            text = f"Your last upgrade request ({plan_name}) was rejected."
            color = "#e05050"
        else:
            return
        self.request_banner.configure(text=text, text_color=color)
        self.request_banner.pack(anchor="w", padx=18, pady=(0, 6), before=self.plans_header)

    def _build_plan_card(self, plan: dict, current_plan_name: str | None, has_pending: bool) -> None:
        is_current = plan.get("name") == current_plan_name
        card = ctk.CTkFrame(self.plans_container, corner_radius=10)
        card.pack(fill="x", pady=6)

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(12, 2))
        ctk.CTkLabel(header, text=plan.get("name", "?"), font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")
        if is_current:
            ctk.CTkLabel(header, text="Current Plan", text_color="#3fae5a").pack(side="left", padx=(10, 0))

        if plan.get("description"):
            ctk.CTkLabel(
                card, text=plan["description"], text_color="#a0a0a0", anchor="w", wraplength=600,
            ).pack(anchor="w", padx=16)

        features = ", ".join(k for k, v in (plan.get("features") or {}).items() if v) or "-"
        ctk.CTkLabel(
            card, anchor="w", text_color="#a0a0a0", justify="left", text=(
                f"Applications/day: {plan.get('max_applications_per_day', '-')}    "
                f"AI/day: {plan.get('max_ai_requests_per_day', '-')}    "
                f"AI/month: {plan.get('max_ai_requests_per_month', '-')}\n"
                f"Features: {features}"
            ),
        ).pack(anchor="w", padx=16, pady=(2, 10))

        if not is_current:
            button = ctk.CTkButton(
                card, text="Request Upgrade", width=160,
                command=lambda p=plan: self._request_upgrade(p),
            )
            button.configure(state="disabled" if has_pending else "normal")
            button.pack(anchor="w", padx=16, pady=(0, 12))

    # ------------------------------------------------------------------ #

    def _request_upgrade(self, plan: dict) -> None:
        if not messagebox.askyesno(
            "Request Upgrade", f"Request to switch to the \"{plan.get('name')}\" plan? "
                               "An admin will review and approve or reject this request.",
        ):
            return
        api = getattr(self.app, "api", None)
        if api is None:
            return
        threading.Thread(target=self._upgrade_worker, args=(api, plan), daemon=True).start()

    def _upgrade_worker(self, api, plan: dict) -> None:
        try:
            api.request_plan_upgrade(plan["id"])
        except ApiHttpError as exc:
            code = (exc.detail or {}).get("error", "")
            message = REQUEST_ERROR_MESSAGES.get(code, f"Could not submit request: {exc}")
            self.after(0, lambda: messagebox.showerror("Request Upgrade", message))
            return
        except ApiError as exc:
            self.after(0, lambda: messagebox.showerror("Request Upgrade", f"Could not submit request: {exc}"))
            return
        self.after(0, lambda: messagebox.showinfo(
            "Request Sent", f"Your request to switch to \"{plan.get('name')}\" has been sent for review.",
        ))
        self.after(0, self.load)
