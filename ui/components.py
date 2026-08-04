"""
ui/components.py
──────────────────────────────────────────────────────────────────────────────
Reusable UI component factory functions for LeetSync.

Rules:
  • Every function here returns a configured Qt widget.
  • NO styling is hardcoded inside factories – all styling
    comes from the global QSS (via object names / properties)
    or from ThemeManager.color() for dynamic inline values.
  • Views MUST import from this module instead of duplicating
    widget construction.
"""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui.theme import theme


# ── Buttons ────────────────────────────────────────────────────────────────────

def make_primary_btn(text: str, tooltip: str = "") -> QPushButton:
    """
    A filled primary-accent action button.
    Styled by QSS rule:  QPushButton[role="primary"]
    """
    btn = QPushButton(text)
    btn.setProperty("role", "primary")
    btn.setMinimumHeight(40)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def make_success_btn(text: str, tooltip: str = "") -> QPushButton:
    """
    A filled green success button (e.g., 'Create Solution').
    Styled by QSS rule:  QPushButton[role="success"]
    """
    btn = QPushButton(text)
    btn.setProperty("role", "success")
    btn.setMinimumHeight(44)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def make_secondary_btn(text: str, tooltip: str = "") -> QPushButton:
    """
    A default (surface) button for secondary actions.
    Uses the base QPushButton QSS (no custom property needed).
    """
    btn = QPushButton(text)
    btn.setMinimumHeight(38)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def make_ghost_btn(text: str, tooltip: str = "") -> QPushButton:
    """
    A transparent ghost button for low-priority actions.
    Styled by QSS rule:  QPushButton[role="ghost"]
    """
    btn = QPushButton(text)
    btn.setProperty("role", "ghost")
    btn.setMinimumHeight(36)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def make_danger_btn(text: str, tooltip: str = "") -> QPushButton:
    """
    A filled danger/error-colored button for destructive actions.
    Styled by QSS rule:  QPushButton[role="danger"]
    """
    btn = QPushButton(text)
    btn.setProperty("role", "danger")
    btn.setMinimumHeight(38)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def make_pill_btn(text: str, tooltip: str = "") -> QPushButton:
    """
    A rounded pill-shaped toggle button (e.g., language selector).
    Styled by QSS rule:  QPushButton[role="pill"]
    Active state:        QPushButton[role="pill"][active="true"]
    """
    btn = QPushButton(text)
    btn.setProperty("role", "pill")
    btn.setProperty("active", "false")
    btn.setCheckable(True)
    btn.setMinimumHeight(34)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def set_pill_active(btn: QPushButton, active: bool) -> None:
    """Updates a pill button's active property and forces QSS re-evaluation."""
    btn.setProperty("active", "true" if active else "false")
    btn.setChecked(active)
    _refresh_style(btn)


# ── Cards ──────────────────────────────────────────────────────────────────────

def make_card() -> QWidget:
    """
    A standard surface card.  Object name 'card' → styled by QSS.
    Returns an unstyled container; caller adds a layout.
    """
    card = QWidget()
    card.setObjectName("card")
    return card


def make_elevated_card() -> QWidget:
    """
    An elevated card with a more prominent border.
    Object name 'card_elevated' → styled by QSS.
    """
    card = QWidget()
    card.setObjectName("card_elevated")
    return card


def make_stat_card(label_text: str, value_text: str, accent_token: str) -> QWidget:
    """
    A large numeric stat card with an accent-colored value.

    Parameters
    ──────────
    label_text   The small descriptive label (e.g., 'Total Submissions')
    value_text   The initial numeric value (e.g., '0')
    accent_token ThemeManager color token for the value (e.g., 'primary')

    Returns a QWidget with a ``_value_label`` attribute for later updates.
    """
    card = QWidget()
    card.setObjectName("stat_card")
    card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    card.setMinimumHeight(110)

    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(6)

    lbl = QLabel(label_text)
    lbl.setObjectName("section_header")
    layout.addWidget(lbl)

    accent = theme.color(accent_token)
    val = QLabel(value_text)
    val.setObjectName("stat_value_label")
    val.setStyleSheet(f"color: {accent};")
    layout.addWidget(val)
    layout.addStretch()

    # Attach reference for programmatic updates
    card._value_label = val
    card._accent_token = accent_token
    return card


def update_stat_card(card: QWidget, value: str) -> None:
    """Updates the numeric value on a stat card."""
    if hasattr(card, "_value_label"):
        card._value_label.setText(value)


def refresh_stat_card_accent(card: QWidget) -> None:
    """Re-applies the accent color after a theme change."""
    if hasattr(card, "_value_label") and hasattr(card, "_accent_token"):
        card._value_label.setStyleSheet(
            f"color: {theme.color(card._accent_token)};"
        )


# ── Labels ─────────────────────────────────────────────────────────────────────

def make_page_title(text: str) -> QLabel:
    """Large H1 page title. Styled by QSS #page_title."""
    lbl = QLabel(text)
    lbl.setObjectName("page_title")
    return lbl


def make_page_subtitle(text: str) -> QLabel:
    """Secondary subtitle under page title. Styled by QSS #page_subtitle."""
    lbl = QLabel(text)
    lbl.setObjectName("page_subtitle")
    lbl.setWordWrap(True)
    return lbl


def make_card_title(text: str) -> QLabel:
    """Card section heading. Styled by QSS #card_title."""
    lbl = QLabel(text)
    lbl.setObjectName("card_title")
    return lbl


def make_section_header(text: str) -> QLabel:
    """Small all-caps section label. Styled by QSS #section_header."""
    lbl = QLabel(text.upper())
    lbl.setObjectName("section_header")
    return lbl


def make_muted_label(text: str) -> QLabel:
    """Dimmed secondary label. Styled by QSS #muted_label."""
    lbl = QLabel(text)
    lbl.setObjectName("muted_label")
    lbl.setWordWrap(True)
    return lbl


def make_mono_label(text: str) -> QLabel:
    """Monospace label for hashes, slugs, paths. Styled by QSS #mono_label."""
    lbl = QLabel(text)
    lbl.setObjectName("mono_label")
    return lbl


def make_count_badge(text: str) -> QLabel:
    """Small pill badge for counts. Styled by QSS #count_badge_label."""
    lbl = QLabel(text)
    lbl.setObjectName("count_badge_label")
    return lbl


def make_divider() -> QFrame:
    """A 1px horizontal rule. Styled by QSS #divider."""
    line = QFrame()
    line.setObjectName("divider")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    return line


# ── Badges ─────────────────────────────────────────────────────────────────────

def make_difficulty_badge(difficulty: str) -> QLabel:
    """
    A colored pill badge for difficulty (Easy / Medium / Hard).

    Uses dedicated badge_easy_bg/fg, badge_med_bg/fg, badge_hard_bg/fg
    palette tokens — proper analogous color pairs, not transparency tricks.
    Updates live on theme change via refresh_difficulty_badge().
    """
    badge = QLabel(difficulty or "—")
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setMinimumWidth(72)
    badge.setFixedHeight(24)
    _apply_difficulty_badge_style(badge, difficulty)
    return badge


def refresh_difficulty_badge(badge: QLabel, difficulty: str) -> None:
    """Re-applies difficulty badge colors after a theme change."""
    _apply_difficulty_badge_style(badge, difficulty)


def _apply_difficulty_badge_style(badge: QLabel, difficulty: str) -> None:
    """
    Internal helper — applies ThemeManager badge tokens.

    Uses dedicated bg/fg pairs so the badge always reads clearly in both
    dark and light themes without relying on alpha-transparency hacks.
    """
    d = (difficulty or "").strip()
    if d == "Easy":
        bg = theme.color("badge_easy_bg")
        fg = theme.color("badge_easy_fg")
    elif d == "Medium":
        bg = theme.color("badge_med_bg")
        fg = theme.color("badge_med_fg")
    elif d == "Hard":
        bg = theme.color("badge_hard_bg")
        fg = theme.color("badge_hard_fg")
    else:
        bg = theme.color("surface_2")
        fg = theme.color("muted")

    badge.setStyleSheet(
        f"background-color: {bg};"
        f"color: {fg};"
        f"border: 1px solid {fg}40;"
        f"border-radius: 6px;"
        f"font-size: 11px;"
        f"font-weight: 700;"
        f"padding: 3px 10px;"
        f"letter-spacing: 0.3px;"
    )



def make_language_badge(language: str) -> QLabel:
    """A small muted badge showing the programming language."""
    badge = QLabel(language.title() if language else "—")
    badge.setObjectName("count_badge_label")
    return badge


def make_status_badge(text: str, kind: str = "info") -> QLabel:
    """
    A colored inline status badge.

    kind: 'info' | 'success' | 'warning' | 'error'
    """
    badge = QLabel(text)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    _apply_status_badge_style(badge, kind)
    badge._kind = kind
    return badge


def refresh_status_badge(badge: QLabel) -> None:
    """Re-applies status badge colors after a theme change."""
    kind = getattr(badge, "_kind", "info")
    _apply_status_badge_style(badge, kind)


def _apply_status_badge_style(badge: QLabel, kind: str) -> None:
    token_map = {
        "info":    "primary",
        "success": "success",
        "warning": "warning",
        "error":   "error",
    }
    token = token_map.get(kind, "primary")
    color = theme.color(token)
    badge.setStyleSheet(
        f"background-color: {color}22;"
        f"color: {color};"
        f"border: 1px solid {color}66;"
        f"border-radius: 4px;"
        f"font-size: 11px;"
        f"font-weight: 700;"
        f"padding: 2px 8px;"
    )


# ── Status Banners ─────────────────────────────────────────────────────────────

def make_status_banner(kind: str = "info") -> QWidget:
    """
    A full-width status banner widget.

    kind: 'success' | 'error' | 'warning' | 'info'
    Object name:  banner_<kind>  → styled by global QSS.

    Returns a QWidget with a QHBoxLayout. Add content via layout.
    Caller accesses layout via banner.layout().
    """
    banner = QWidget()
    banner.setObjectName(f"banner_{kind}")
    layout = QHBoxLayout(banner)
    layout.setContentsMargins(14, 10, 14, 10)
    layout.setSpacing(8)
    return banner


def make_status_banner_with_label(
    text: str,
    kind: str = "info",
) -> tuple[QWidget, QLabel]:
    """
    Returns (banner_widget, text_label) ready to add to a layout.
    The text label's color is set from ThemeManager tokens.
    """
    banner = make_status_banner(kind)
    token_map = {
        "success": "success",
        "error":   "error",
        "warning": "warning",
        "info":    "primary",
    }
    color = theme.color(token_map.get(kind, "primary"))
    lbl = QLabel(text)
    lbl.setStyleSheet(f"font-size: 13px; color: {color}; font-weight: 600;")
    lbl.setWordWrap(True)
    lbl._kind = kind
    banner.layout().addWidget(lbl)
    return banner, lbl


def refresh_banner_label(lbl: QLabel) -> None:
    """Re-applies the banner label color after a theme change."""
    kind = getattr(lbl, "_kind", "info")
    token_map = {
        "success": "success",
        "error":   "error",
        "warning": "warning",
        "info":    "primary",
    }
    color = theme.color(token_map.get(kind, "primary"))
    lbl.setStyleSheet(f"font-size: 13px; color: {color}; font-weight: 600;")


# ── Progress Bar ───────────────────────────────────────────────────────────────

def make_mini_progress_bar(value: int = 0, maximum: int = 100) -> QProgressBar:
    """
    A compact horizontal progress bar.
    Styled globally by QProgressBar QSS.
    """
    bar = QProgressBar()
    bar.setRange(0, maximum)
    bar.setValue(value)
    bar.setFixedHeight(6)
    bar.setTextVisible(False)
    return bar


# ── Icon Button Helper ─────────────────────────────────────────────────────────

def make_icon_btn(
    icon_name: str,
    tooltip: str = "",
    icon_size: int = 18,
) -> QPushButton:
    """
    A square icon-only button.
    The icon is loaded via ThemeManager which handles colorization.
    """
    btn = QPushButton()
    icon = theme.make_icon(icon_name)
    btn.setIcon(icon)
    btn.setIconSize(QSize(icon_size, icon_size))
    btn.setFixedSize(QSize(36, 36))
    if tooltip:
        btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


# ── Section Card (card with title + separator) ─────────────────────────────────

def make_section_card(title: str) -> QWidget:
    """
    A surface card with an uppercase section label and a 1px divider.
    Returns QWidget; add content to its layout.
    """
    card = make_card()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(10)

    title_lbl = make_card_title(title)
    layout.addWidget(title_lbl)
    layout.addWidget(make_divider())

    return card


# ── Utility ────────────────────────────────────────────────────────────────────

def _refresh_style(widget: QWidget) -> None:
    """Forces Qt to re-evaluate property-based QSS rules on a widget."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)


# ── Code Editor ────────────────────────────────────────────────────────────────

def make_code_editor(tab_width: int = 4) -> "QPlainTextEdit":
    """
    Returns a fully configured CodeEditor instance.

    The returned widget is a ``CodeEditor`` (QPlainTextEdit subclass) that owns
    all editor-specific behaviour: Tab→spaces, auto-indent, current-line
    highlight, clean/dirty document state, and theme integration.

    Import the class directly for type annotations::

        from ui.code_editor import CodeEditor

    Parameters
    ──────────
    tab_width   Number of spaces per Tab press (default 4).
    """
    from ui.code_editor import CodeEditor
    return CodeEditor(tab_width=tab_width)


def make_editor_toolbar(editor: "QPlainTextEdit") -> QWidget:
    """
    Creates a compact toolbar strip wired to the given editor.

    Buttons are connected to the editor's built-in Qt actions (Undo, Redo,
    Cut, Copy, Paste, Select All) so no additional wiring is needed in views.

    The returned widget exposes the following attributes for programmatic
    access if needed::

        toolbar.undo_btn
        toolbar.redo_btn
        toolbar.cut_btn
        toolbar.copy_btn
        toolbar.paste_btn
        toolbar.select_all_btn

    Parameters
    ──────────
    editor   A QPlainTextEdit (or CodeEditor) instance to wire to.
    """
    from PySide6.QtWidgets import QApplication

    toolbar = QWidget()
    toolbar.setObjectName("editor_toolbar")
    layout = QHBoxLayout(toolbar)
    layout.setContentsMargins(0, 0, 0, 4)
    layout.setSpacing(4)

    def _make_tb_btn(label: str, tooltip: str) -> QPushButton:
        btn = QPushButton(label)
        btn.setToolTip(tooltip)
        btn.setFixedHeight(28)
        btn.setProperty("role", "ghost")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet("font-size: 11px; padding: 0 8px; min-width: 36px;")
        return btn

    undo_btn       = _make_tb_btn("⎌ Undo",  "Undo last edit  (Ctrl+Z)")
    redo_btn       = _make_tb_btn("↷ Redo",  "Redo  (Ctrl+Y / Ctrl+Shift+Z)")
    cut_btn        = _make_tb_btn("✂ Cut",   "Cut selection  (Ctrl+X)")
    copy_btn       = _make_tb_btn("⎘ Copy",  "Copy selection  (Ctrl+C)")
    paste_btn      = _make_tb_btn("⎘ Paste", "Paste  (Ctrl+V)")
    select_all_btn = _make_tb_btn("⊡ All",   "Select all  (Ctrl+A)")

    # Wire to editor's built-in Qt actions
    undo_btn.clicked.connect(editor.undo)
    redo_btn.clicked.connect(editor.redo)
    cut_btn.clicked.connect(editor.cut)
    copy_btn.clicked.connect(editor.copy)
    paste_btn.clicked.connect(editor.paste)
    select_all_btn.clicked.connect(editor.selectAll)

    for btn in (undo_btn, redo_btn, cut_btn, copy_btn, paste_btn, select_all_btn):
        layout.addWidget(btn)
    layout.addStretch()

    # Expose for callers
    toolbar.undo_btn       = undo_btn
    toolbar.redo_btn       = redo_btn
    toolbar.cut_btn        = cut_btn
    toolbar.copy_btn       = copy_btn
    toolbar.paste_btn      = paste_btn
    toolbar.select_all_btn = select_all_btn

    return toolbar


def make_info_banner(text: str) -> QLabel:
    """
    A compact inline informational label using the muted palette color.
    Useful for helper text that doesn't warrant a full status banner.
    Styled by QSS #muted_label.
    """
    lbl = QLabel(text)
    lbl.setObjectName("muted_label")
    lbl.setWordWrap(True)
    return lbl
