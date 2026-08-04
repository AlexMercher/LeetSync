"""
views/history_view.py
──────────────────────────────────────────────────────────────────────────────
Phase 13 – Production History page (Phase 14: UI refactored).

Architecture
────────────
  • Receives DatabaseManager via DI — never instantiates it.
  • showEvent() calls refresh() — enabling future live refreshes.
  • refresh() calls database_manager.recent_history() → List[HistoryEntry].
  • All styling via global QSS (object names) or ThemeManager.color()
    for dynamic values (difficulty badge colors).
  • Registers _on_theme_changed() with ThemeManager for live refresh.
"""
from __future__ import annotations

import logging
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.database_manager import DatabaseManager
from core.domain import HistoryEntry
from ui.theme import theme
from ui.components import (
    make_count_badge,
    make_difficulty_badge,
    make_divider,
    make_language_badge,
    make_mono_label,
    make_muted_label,
    make_page_subtitle,
    make_page_title,
    refresh_difficulty_badge,
)


class HistoryView(QWidget):
    """
    History page – displays the last 10 successful synchronisations.

    The view owns no data.  refresh() fetches HistoryEntry objects from
    DatabaseManager and builds the card list; the view is otherwise passive.
    """

    def __init__(self, database_manager: DatabaseManager) -> None:
        super().__init__()
        self.database_manager: DatabaseManager = database_manager

        # Track all difficulty badges for theme refresh
        self._difficulty_badges: list[tuple[QLabel, str]] = []

        self._setup_ui()
        theme.register(self._on_theme_changed)

    # ── UI construction ──────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)

        self._container = QWidget()
        self._content = QVBoxLayout(self._container)
        self._content.setContentsMargins(28, 28, 28, 28)
        self._content.setSpacing(12)
        scroll.setWidget(self._container)

        # ── Header ──────────────────────────────────────────────────────
        header_row = QHBoxLayout()
        header_row.setSpacing(12)

        header_row.addWidget(make_page_title("History"))
        header_row.addStretch()

        self._count_label = make_count_badge("No submissions yet")
        header_row.addWidget(self._count_label)
        self._content.addLayout(header_row)

        self._content.addWidget(
            make_page_subtitle(
                "Your last 10 successful GitHub synchronisations, newest first."
            )
        )
        self._content.addWidget(make_divider())

        # ── Card container (rebuilt on every refresh) ────────────────────
        self._cards_widget = QWidget()
        self._cards_layout = QVBoxLayout(self._cards_widget)
        self._cards_layout.setContentsMargins(0, 0, 0, 0)
        self._cards_layout.setSpacing(10)
        self._content.addWidget(self._cards_widget)
        self._content.addStretch()

    # ── Public API ────────────────────────────────────────────────────────

    def refresh(self) -> None:
        """
        Fetches the latest history and rebuilds the card list.
        Safe to call at any time.
        """
        if not self.database_manager:
            return
        try:
            entries: List[HistoryEntry] = self.database_manager.recent_history()
        except Exception as exc:
            logging.error("HistoryView.refresh error: %s", exc)
            entries = []
        self._rebuild_cards(entries)

    # ── Qt events ─────────────────────────────────────────────────────────

    def showEvent(self, event) -> None:
        """Refresh whenever the page becomes visible."""
        super().showEvent(event)
        self.refresh()

    # ── Theme handling ─────────────────────────────────────────────────────

    def _on_theme_changed(self) -> None:
        """Re-applies all dynamic inline styles after a theme switch."""
        for badge, difficulty in self._difficulty_badges:
            refresh_difficulty_badge(badge, difficulty)

    # ── Internal helpers ──────────────────────────────────────────────────

    def _rebuild_cards(self, entries: List[HistoryEntry]) -> None:
        """Clears and rebuilds the submission card list."""
        self._difficulty_badges.clear()

        while self._cards_layout.count():
            item = self._cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not entries:
            self._count_label.setText("No submissions")
            empty = make_muted_label(
                "No synchronisations recorded yet.\n"
                "Create a solution and sync it to GitHub to see your history here."
            )
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(
                f"font-size: 14px; color: {theme.color('muted')}; padding: 48px 0px;"
            )
            self._cards_layout.addWidget(empty)
            return

        count = len(entries)
        self._count_label.setText(
            f"{count} submission{'s' if count != 1 else ''}"
        )

        for entry in entries:
            card = self._make_card(entry)
            self._cards_layout.addWidget(card)

    def _make_card(self, entry: HistoryEntry) -> QWidget:
        """Builds a single history card widget from a HistoryEntry."""
        card = QWidget()
        card.setObjectName("card")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        outer = QHBoxLayout(card)
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(14)

        # ── Left: difficulty badge ───────────────────────────────────────
        badge = make_difficulty_badge(entry.difficulty or "—")
        self._difficulty_badges.append((badge, entry.difficulty or ""))
        outer.addWidget(badge)

        # ── Centre: problem info ─────────────────────────────────────────
        centre = QVBoxLayout()
        centre.setSpacing(4)

        # Title row
        title_row = QHBoxLayout()
        title_row.setSpacing(8)

        num_lbl = QLabel(f"#{entry.problem_number}")
        num_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {theme.color('primary')};"
        )
        title_row.addWidget(num_lbl)

        title_lbl = QLabel(entry.problem_title)
        title_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {theme.color('text')};"
        )
        title_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        title_row.addWidget(title_lbl, 1)

        lang_badge = make_language_badge(entry.language)
        title_row.addWidget(lang_badge)
        centre.addLayout(title_row)

        # Commit row
        commit_row = QHBoxLayout()
        commit_row.setSpacing(10)

        short_hash = entry.commit_hash[:8] if entry.commit_hash else "—"
        hash_lbl = make_mono_label(f"{short_hash}")
        commit_row.addWidget(hash_lbl)

        branch_lbl = make_mono_label(entry.branch or "—")
        commit_row.addWidget(branch_lbl)

        if entry.commit_message:
            msg_lbl = QLabel(entry.commit_message)
            msg_lbl.setStyleSheet(
                f"font-size: 11px; color: {theme.color('muted')}; font-style: italic;"
            )
            msg_lbl.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            commit_row.addWidget(msg_lbl, 1)

        centre.addLayout(commit_row)
        outer.addLayout(centre, 1)

        # ── Right: timestamp ─────────────────────────────────────────────
        time_lbl = QLabel(self._format_time(entry.submission_time))
        time_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        time_lbl.setObjectName("muted_label")
        outer.addWidget(time_lbl)

        return card

    @staticmethod
    def _format_time(iso_str: str) -> str:
        """Converts ISO-8601 UTC string to a short readable format."""
        if not iso_str:
            return "—"
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
            local = dt.astimezone()
            return local.strftime("%b %d, %Y  %H:%M")
        except Exception:
            return iso_str[:16] if len(iso_str) >= 16 else iso_str
