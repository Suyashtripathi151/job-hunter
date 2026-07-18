from __future__ import annotations

from gui.pages.base_page_window import StaticPageWindow

_PLACEHOLDER_SECTIONS = [
    ("1. What We Collect",
     "Job-Hunter stores your profile, resume, and job-search preferences locally on your "
     "device, and syncs account/subscription data with the JesterClub backend so your "
     "license can be validated across devices."),
    ("2. How We Use It",
     "Data you provide is used only to operate the Software - filling out applications on "
     "your behalf and managing your subscription. We do not sell your data."),
    ("3. Third Parties",
     "Job-Hunter automates interactions with third-party job sites (e.g. Naukri) using your "
     "own credentials; those sites' own privacy policies apply to your use of them."),
    ("4. Data Retention",
     "Local application data stays on your device until you delete it. Account data is "
     "retained for as long as your account is active."),
    ("5. Your Choices",
     "You can export or delete your local data at any time from Settings, and request "
     "account deletion by contacting us."),
]


class PrivacyWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "Privacy Policy", geometry="560x480")

        self.add_placeholder_notice(
            "Placeholder privacy content — replace with a real Privacy Policy before release.",
        )
        self.add_paragraph("Last updated: 2026-07-18", muted=True)

        for heading, body in _PLACEHOLDER_SECTIONS:
            self.add_heading(heading)
            self.add_paragraph(body)
