from __future__ import annotations

from gui.pages.base_page_window import StaticPageWindow

_PLACEHOLDER_SECTIONS = [
    ("1. Acceptance of Terms",
     "By installing or using Job-Hunter (\"the Software\"), you agree to be bound by these "
     "Terms & Conditions. If you do not agree, do not use the Software."),
    ("2. License",
     "JesterClub grants you a limited, non-exclusive, non-transferable license to use the "
     "Software for your own personal job-search activities, subject to your active "
     "subscription plan."),
    ("3. Acceptable Use",
     "You agree not to use the Software to violate the terms of service of any third-party "
     "site it interacts with, and to use it in compliance with applicable law."),
    ("4. No Warranty",
     "The Software is provided \"as is\", without warranty of any kind. JesterClub does not "
     "guarantee uninterrupted operation or particular job-application outcomes."),
    ("5. Limitation of Liability",
     "JesterClub is not liable for any indirect, incidental, or consequential damages "
     "arising from your use of the Software."),
    ("6. Changes to These Terms",
     "JesterClub may update these Terms from time to time; continued use of the Software "
     "after changes constitutes acceptance of the revised Terms."),
]


class TermsWindow(StaticPageWindow):
    def __init__(self, master):
        super().__init__(master, "Terms & Conditions", geometry="560x520")

        self.add_placeholder_notice(
            "Placeholder legal text — replace with real Terms & Conditions before release.",
        )
        self.add_paragraph("Last updated: 2026-07-18", muted=True)

        for heading, body in _PLACEHOLDER_SECTIONS:
            self.add_heading(heading)
            self.add_paragraph(body)
