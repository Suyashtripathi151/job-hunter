"""
Small factory helpers to keep the tab modules focused on layout/behavior
instead of repeating CustomTkinter boilerplate for label+widget pairs.
"""

from __future__ import annotations

import customtkinter as ctk

LABEL_WIDTH = 190
ENTRY_WIDTH = 300


def section_label(parent, text: str, row: int, column: int = 0, columnspan: int = 2) -> ctk.CTkLabel:
    label = ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(size=15, weight="bold"))
    label.grid(row=row, column=column, columnspan=columnspan, sticky="w", padx=10, pady=(18, 6))
    return label


def labeled_entry(
    parent, label_text: str, row: int, column: int = 0, width: int = ENTRY_WIDTH,
    placeholder: str = "", show: str | None = None,
) -> ctk.CTkEntry:
    label = ctk.CTkLabel(parent, text=label_text, width=LABEL_WIDTH, anchor="w")
    label.grid(row=row, column=column, sticky="w", padx=(10, 6), pady=6)
    entry = ctk.CTkEntry(parent, width=width, placeholder_text=placeholder, show=show)
    entry.grid(row=row, column=column + 1, sticky="w", padx=(0, 10), pady=6)
    return entry


def labeled_textbox(parent, label_text: str, row: int, column: int = 0, height: int = 90) -> ctk.CTkTextbox:
    label = ctk.CTkLabel(parent, text=label_text, width=LABEL_WIDTH, anchor="nw")
    label.grid(row=row, column=column, sticky="nw", padx=(10, 6), pady=6)
    box = ctk.CTkTextbox(parent, width=ENTRY_WIDTH, height=height)
    box.grid(row=row, column=column + 1, sticky="w", padx=(0, 10), pady=6)
    return box


def labeled_combo(
    parent, label_text: str, row: int, values: list[str], variable: ctk.StringVar, column: int = 0,
    width: int = ENTRY_WIDTH,
) -> ctk.CTkOptionMenu:
    label = ctk.CTkLabel(parent, text=label_text, width=LABEL_WIDTH, anchor="w")
    label.grid(row=row, column=column, sticky="w", padx=(10, 6), pady=6)
    combo = ctk.CTkOptionMenu(parent, values=values, variable=variable, width=width)
    combo.grid(row=row, column=column + 1, sticky="w", padx=(0, 10), pady=6)
    return combo


def labeled_checkbox(parent, label_text: str, row: int, variable: ctk.BooleanVar, column: int = 0) -> ctk.CTkCheckBox:
    checkbox = ctk.CTkCheckBox(parent, text=label_text, variable=variable)
    checkbox.grid(row=row, column=column, columnspan=2, sticky="w", padx=10, pady=6)
    return checkbox


def labeled_slider(
    parent, label_text: str, row: int, from_: float, to: float, variable: ctk.DoubleVar,
    column: int = 0, steps: int | None = None,
) -> ctk.CTkSlider:
    label = ctk.CTkLabel(parent, text=label_text, width=LABEL_WIDTH, anchor="w")
    label.grid(row=row, column=column, sticky="w", padx=(10, 6), pady=6)
    slider = ctk.CTkSlider(parent, from_=from_, to=to, variable=variable, number_of_steps=steps, width=ENTRY_WIDTH)
    slider.grid(row=row, column=column + 1, sticky="w", padx=(0, 10), pady=6)
    return slider


def action_button(parent, text: str, command, row: int, column: int = 0, columnspan: int = 1,
                   fg_color: str | None = None) -> ctk.CTkButton:
    kwargs = {}
    if fg_color:
        kwargs["fg_color"] = fg_color
    button = ctk.CTkButton(parent, text=text, command=command, **kwargs)
    button.grid(row=row, column=column, columnspan=columnspan, sticky="w", padx=10, pady=12)
    return button
