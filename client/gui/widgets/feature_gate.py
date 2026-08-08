"""Plan-based feature gating for tab controls.

The server attaches an `effective_features` dict to every license payload
(see job-hunter-server's app/services/license_service.py::effective_features),
cached client-side at api.session.license["features"] on login/get_me()/
get_license() (api/session_store.py). This module is the one place that
reads that dict to decide whether a control should be usable, and the one
place that renders the "not in your plan" message - so every gated
feature looks and behaves the same way.
"""

from __future__ import annotations

import customtkinter as ctk

UPGRADE_MESSAGES = {
    "scheduler": "Scheduler isn't included in your plan. Upgrade your plan to use it.",
}
DEFAULT_UPGRADE_MESSAGE = "This feature isn't included in your plan. Upgrade your plan to use it."


def feature_enabled(app, feature: str, default: bool = True) -> bool:
    api = getattr(app, "api", None)
    if api is None:
        return default
    return api.session.license.get("features", {}).get(feature, default)


def apply_feature_gate(app, feature: str, widgets, banner_row, message_label: ctk.CTkLabel) -> None:
    """Disable `widgets` and show `banner_row` (a frame gridded by the
    caller, containing `message_label` plus e.g. an "Upgrade Plan" button)
    when `feature` isn't in the user's plan; otherwise re-enable and hide
    it. `banner_row` must already be gridded by the caller so this only
    needs to toggle visibility via grid_remove()/grid()."""
    enabled = feature_enabled(app, feature)
    for widget in widgets:
        widget.configure(state="normal" if enabled else "disabled")
    if enabled:
        banner_row.grid_remove()
    else:
        message_label.configure(text=UPGRADE_MESSAGES.get(feature, DEFAULT_UPGRADE_MESSAGE))
        banner_row.grid()
