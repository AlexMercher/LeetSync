"""
ui/bootstrap.py
──────────────────────────────────────────────────────────────────────────────
Application theme bootstrap point.

This is the ONLY place in the codebase that reads the saved theme from
SettingsManager and applies it to the root window before the event loop
starts. No view may own this responsibility.

Called once from MainWindow.__init__() after all widgets are constructed.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QWidget

from ui.theme import theme

if TYPE_CHECKING:
    from core.settings_manager import SettingsManager


def apply_saved_theme(settings_manager: "SettingsManager", root_widget: QWidget) -> None:
    """
    Reads the persisted theme name from SettingsManager and applies it to the
    root widget (MainWindow) via ThemeManager.

    Parameters
    ──────────
    settings_manager  Live SettingsManager instance (already loaded).
    root_widget       The QMainWindow that owns the global QSS.

    Design invariants
    ─────────────────
    • Must be called AFTER all child widgets are constructed so the QSS
      cascade reaches every page immediately.
    • Falls back to "dark" if the saved value is absent or invalid.
    • Idempotent: calling it twice with the same theme is a no-op for
      the visible stylesheet (ThemeManager re-applies the same QSS).
    """
    saved_theme = settings_manager.get("ui", "theme") or "dark"
    if saved_theme not in ("dark", "light"):
        logging.warning(
            "bootstrap: unknown saved theme '%s', falling back to 'dark'",
            saved_theme,
        )
        saved_theme = "dark"

    theme.set_theme(saved_theme, root_widget=root_widget)
    logging.debug("bootstrap: applied theme '%s'", saved_theme)
