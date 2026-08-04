"""
ui/theme.py
──────────────────────────────────────────────────────────────────────────────
ThemeManager – single styling authority for LeetSync.

Rules enforced by this module:
  • No view may hardcode color, font, spacing, radius, or border tokens.
  • Views request tokens via ThemeManager.instance().color(name).
  • ThemeManager loads .qss templates from ui/styles/ and injects tokens.
  • Live theme switching: set_theme(name) updates QSS on the root widget
    and calls all registered refresh callbacks.

Supported themes:
  "dark"  → Catppuccin Mocha
  "light" → Catppuccin Latte
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Callable, Dict, List, Optional

from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtCore import QByteArray, QSize
from PySide6.QtWidgets import QApplication, QWidget

# ── Palette Definitions ────────────────────────────────────────────────────────

_DARK_PALETTE: Dict[str, str] = {
    "name":            "dark",
    # Base surfaces
    "bg":              "#1e1e2e",
    "sidebar_bg":      "#181825",
    "surface_1":       "#24243e",
    "surface_2":       "#313244",
    # Borders
    "border":          "#313244",
    "border_hi":       "#45475a",
    # Text
    "text":            "#cdd6f4",
    "muted":           "#a6adc8",
    "dark_text":       "#11111b",
    # Accent
    "primary":         "#89b4fa",
    "primary_hover":   "#7ba5eb",
    "primary_pressed": "#6d96dc",
    "secondary":       "#cba6f7",
    # Semantic
    "success":         "#a6e3a1",
    "success_hover":   "#96d391",
    "success_pressed": "#86c381",
    "warning":         "#f9e2af",
    "error":           "#f38ba8",
    "error_hover":     "#e37b98",
    # Difficulty
    "diff_easy":       "#a6e3a1",
    "diff_medium":     "#f9e2af",
    "diff_hard":       "#f38ba8",
    # Icon stroke – used for SVG icon colorization
    "icon_stroke":     "#cdd6f4",
    "icon_active":     "#89b4fa",
    "icon_muted":      "#a6adc8",
    # Difficulty badges – proper analogous palette (bg/fg pairs)
    "badge_easy_bg":   "#1a3a22",
    "badge_easy_fg":   "#6bd98b",
    "badge_med_bg":    "#3a2e12",
    "badge_med_fg":    "#f4c77a",
    "badge_hard_bg":   "#3a1818",
    "badge_hard_fg":   "#f28b8b",
}

_LIGHT_PALETTE: Dict[str, str] = {
    "name":            "light",
    # Base surfaces
    "bg":              "#eff1f5",
    "sidebar_bg":      "#e6e9ef",
    "surface_1":       "#dce0e8",
    "surface_2":       "#ccd0da",
    # Borders
    "border":          "#bcc0cc",
    "border_hi":       "#acb0be",
    # Text
    "text":            "#4c4f69",
    "muted":           "#6c6f85",
    "dark_text":       "#eff1f5",
    # Accent
    "primary":         "#1e66f5",
    "primary_hover":   "#1657d8",
    "primary_pressed": "#0e48ba",
    "secondary":       "#8839ef",
    # Semantic
    "success":         "#40a02b",
    "success_hover":   "#359024",
    "success_pressed": "#2a801d",
    "warning":         "#df8e1d",
    "error":           "#d20f39",
    "error_hover":     "#b80d30",
    # Difficulty
    "diff_easy":       "#40a02b",
    "diff_medium":     "#df8e1d",
    "diff_hard":       "#d20f39",
    # Icon stroke
    "icon_stroke":     "#4c4f69",
    "icon_active":     "#1e66f5",
    "icon_muted":      "#6c6f85",
    # Difficulty badges – proper analogous palette (bg/fg pairs)
    "badge_easy_bg":   "#dcfce7",
    "badge_easy_fg":   "#15803d",
    "badge_med_bg":    "#fef3c7",
    "badge_med_fg":    "#b45309",
    "badge_hard_bg":   "#fee2e2",
    "badge_hard_fg":   "#dc2626",
}

_PALETTES: Dict[str, Dict[str, str]] = {
    "dark":  _DARK_PALETTE,
    "light": _LIGHT_PALETTE,
}


# ── ThemeManager ──────────────────────────────────────────────────────────────

class ThemeManager:
    """
    Singleton theme authority.

    Usage
    ─────
        from ui.theme import theme

        # Get a color token
        color = theme.color("primary")

        # Get difficulty color
        color = theme.difficulty_color("Easy")

        # Apply theme to root widget (replaces its stylesheet)
        theme.apply(main_window)

        # Switch theme live
        theme.set_theme("light", root_widget=main_window)

        # Register a refresh callback (called on every theme change)
        theme.register(my_view._on_theme_changed)
    """

    _instance: Optional["ThemeManager"] = None

    def __new__(cls) -> "ThemeManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self._theme_name: str = "dark"
        self._palette: Dict[str, str] = _DARK_PALETTE
        self._callbacks: List[Callable[[], None]] = []
        self._qss_cache: Dict[str, str] = {}
        self._styles_dir = Path(__file__).parent / "styles"
        self._initialized = True

    # ── Public API ─────────────────────────────────────────────────────────

    def current_theme(self) -> str:
        """Returns the current theme name: 'dark' or 'light'."""
        return self._theme_name

    def color(self, token: str) -> str:
        """
        Returns the hex color string for the given token in the active theme.
        Falls back to a visible magenta (#ff00ff) if the token is unknown,
        so missing tokens are immediately visible during development.
        """
        result = self._palette.get(token)
        if result is None:
            logging.warning("ThemeManager: unknown token '%s'", token)
            return "#ff00ff"
        return result

    def difficulty_color(self, difficulty: str) -> str:
        """Returns the correct color for Easy / Medium / Hard difficulty."""
        mapping = {
            "Easy":   self._palette["diff_easy"],
            "Medium": self._palette["diff_medium"],
            "Hard":   self._palette["diff_hard"],
        }
        return mapping.get(difficulty, self._palette["muted"])

    def palette(self) -> Dict[str, str]:
        """Returns a copy of the full active palette."""
        return dict(self._palette)

    def set_theme(
        self,
        theme_name: str,
        root_widget: Optional[QWidget] = None,
    ) -> None:
        """
        Switches the active theme and applies the new stylesheet.

        Parameters
        ──────────
        theme_name   'dark' or 'light'
        root_widget  If provided, the new QSS is applied to this widget
                     (typically the MainWindow). If None, applies to
                     QApplication.instance() instead.
        """
        if theme_name not in _PALETTES:
            logging.warning("ThemeManager: unknown theme '%s'", theme_name)
            return

        self._theme_name = theme_name
        self._palette = _PALETTES[theme_name]

        qss = self._build_stylesheet(theme_name)

        target = root_widget or QApplication.instance()
        if target:
            target.setStyleSheet(qss)

        # Notify all registered views so they can refresh dynamic inline styles
        for callback in self._callbacks:
            try:
                callback()
            except Exception as exc:
                logging.warning("ThemeManager: callback error: %s", exc)

    def apply(self, widget: QWidget) -> None:
        """Applies the current theme stylesheet to the given widget."""
        qss = self._build_stylesheet(self._theme_name)
        widget.setStyleSheet(qss)

    def register(self, callback: Callable[[], None]) -> None:
        """
        Registers a zero-argument callable that is invoked whenever the
        theme changes.  Views use this to update inline-styled widgets
        (e.g., difficulty badge colors) that cannot be handled by global QSS.
        """
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def unregister(self, callback: Callable[[], None]) -> None:
        """Removes a previously registered callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def make_icon(self, name: str, size: int = 20) -> QIcon:
        """
        Loads an SVG icon from assets/icons/ and returns a QIcon.
        The SVG is rendered as-is; icons use `stroke="currentColor"`
        which Qt renders using the widget's foreground color.
        """
        icon_path = Path("assets") / "icons" / f"{name}.svg"
        if not icon_path.exists():
            logging.warning("ThemeManager: icon not found: %s", icon_path)
            return QIcon()
        return QIcon(str(icon_path))

    def make_colored_icon(self, name: str, color_token: str, size: int = 20) -> QIcon:
        """
        Loads an SVG icon and colorizes it by replacing 'currentColor'
        with the resolved palette color.  Returns a QIcon.
        """
        icon_path = Path("assets") / "icons" / f"{name}.svg"
        if not icon_path.exists():
            logging.warning("ThemeManager: icon not found: %s", icon_path)
            return QIcon()

        color = self.color(color_token)
        try:
            with open(icon_path, "r", encoding="utf-8") as f:
                svg_data = f.read()
            # Replace stroke="currentColor" with the resolved color
            svg_data = svg_data.replace("currentColor", color)
            renderer = QSvgRenderer(QByteArray(svg_data.encode("utf-8")))
            pixmap = QPixmap(QSize(size, size))
            pixmap.fill(QColor(0, 0, 0, 0))  # transparent
            from PySide6.QtGui import QPainter
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            return QIcon(pixmap)
        except Exception as exc:
            logging.warning("ThemeManager: icon colorize failed for %s: %s", name, exc)
            return QIcon(str(icon_path))

    # ── Internal ───────────────────────────────────────────────────────────

    def _build_stylesheet(self, theme_name: str) -> str:
        """
        Loads the .qss template for the given theme name, injects all
        palette tokens via str.format_map(), and returns the final QSS.

        Results are cached after the first load to avoid repeated I/O.
        Cache is invalidated whenever set_theme() is called (in case of
        hot-reload scenarios).
        """
        if theme_name in self._qss_cache:
            return self._qss_cache[theme_name]

        qss_file = self._styles_dir / f"{theme_name}.qss"
        if not qss_file.exists():
            logging.error("ThemeManager: QSS file not found: %s", qss_file)
            return ""

        try:
            template = qss_file.read_text(encoding="utf-8")
            palette = _PALETTES[theme_name]
            qss = template.format_map(palette)
            self._qss_cache[theme_name] = qss
            return qss
        except KeyError as exc:
            logging.error("ThemeManager: missing token in QSS template: %s", exc)
            return ""
        except Exception as exc:
            logging.error("ThemeManager: QSS build failed: %s", exc)
            return ""

    def _invalidate_cache(self) -> None:
        """Clears the QSS cache (called after palette changes)."""
        self._qss_cache.clear()


# ── Module-level singleton ─────────────────────────────────────────────────────

#: The application-wide ThemeManager instance.
#: Import and use:  ``from ui.theme import theme``
theme = ThemeManager()
