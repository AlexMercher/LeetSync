"""
views/statistics_view.py
──────────────────────────────────────────────────────────────────────────────
Phase 13 – Production Statistics page (Phase 14: UI refactored).

Architecture
────────────
  • Receives DatabaseManager via DI.
  • showEvent() calls refresh() — future live refresh ready.
  • refresh() → statistics_snapshot() → StatisticsSnapshot.  Zero SQL here.
  • Language distribution uses tuple[LanguageStatistics, ...].
  • All styling via global QSS or ThemeManager.color().
  • Registers _on_theme_changed() for live theme refresh.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.database_manager import DatabaseManager
from core.domain import LanguageStatistics, StatisticsSnapshot
from ui.theme import theme
from ui.components import (
    make_card,
    make_card_title,
    make_count_badge,
    make_divider,
    make_mini_progress_bar,
    make_muted_label,
    make_page_subtitle,
    make_page_title,
    make_section_card,
    make_section_header,
    make_stat_card,
    refresh_stat_card_accent,
    update_stat_card,
)


class StatisticsView(QWidget):
    """
    Statistics page – aggregate submission metrics.

    The view owns no data.  refresh() fetches a StatisticsSnapshot from
    DatabaseManager and populates pre-built labels; the view is passive.
    """

    def __init__(self, database_manager: DatabaseManager) -> None:
        super().__init__()
        self.database_manager: DatabaseManager = database_manager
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

        container = QWidget()
        self._content = QVBoxLayout(container)
        self._content.setContentsMargins(28, 28, 28, 28)
        self._content.setSpacing(20)
        scroll.setWidget(container)

        # ── Header ──────────────────────────────────────────────────────
        self._content.addWidget(make_page_title("Statistics"))
        self._content.addWidget(
            make_page_subtitle(
                "Aggregate statistics derived from your submission history."
            )
        )
        self._content.addWidget(make_divider())

        # ── Row 1: Big summary cards ─────────────────────────────────────
        row1 = QHBoxLayout()
        row1.setSpacing(12)

        self._total_card  = make_stat_card("Total Submissions", "0", "primary")
        self._easy_card   = make_stat_card("Easy",   "0", "success")
        self._medium_card = make_stat_card("Medium", "0", "warning")
        self._hard_card   = make_stat_card("Hard",   "0", "error")

        for card in (self._total_card, self._easy_card, self._medium_card, self._hard_card):
            row1.addWidget(card, 1)
        self._content.addLayout(row1)

        # ── Row 2: Language distribution + Last submission ────────────────
        row2 = QHBoxLayout()
        row2.setSpacing(12)

        # Language distribution card
        self._lang_card = make_section_card("Language Distribution")
        self._lang_list_layout = QVBoxLayout()
        self._lang_list_layout.setSpacing(8)
        self._lang_card.layout().addLayout(self._lang_list_layout)
        row2.addWidget(self._lang_card, 2)

        # Last submission card
        self._last_card = make_section_card("Last Submission")
        self._last_label = QLabel("—")
        self._last_label.setWordWrap(True)
        self._last_label.setStyleSheet(
            f"font-size: 13px; color: {theme.color('text')}; padding: 4px 0px;"
        )
        self._last_card.layout().addWidget(self._last_label)
        self._last_card.layout().addStretch()
        row2.addWidget(self._last_card, 1)

        self._content.addLayout(row2)
        self._content.addStretch()

    # ── Public API ─────────────────────────────────────────────────────────

    def refresh(self) -> None:
        """
        Fetches a StatisticsSnapshot and populates all labels.
        Safe to call at any time.
        """
        if not self.database_manager:
            return
        try:
            snap: StatisticsSnapshot = self.database_manager.statistics_snapshot()
        except Exception as exc:
            logging.error("StatisticsView.refresh error: %s", exc)
            return
        self._apply_snapshot(snap)

    # ── Qt events ─────────────────────────────────────────────────────────

    def showEvent(self, event) -> None:
        """Refresh whenever the page becomes visible."""
        super().showEvent(event)
        self.refresh()

    # ── Theme handling ─────────────────────────────────────────────────────

    def _on_theme_changed(self) -> None:
        """Re-applies all dynamic inline styles after a theme switch."""
        for card in (self._total_card, self._easy_card, self._medium_card, self._hard_card):
            refresh_stat_card_accent(card)
        self._last_label.setStyleSheet(
            f"font-size: 13px; color: {theme.color('text')}; padding: 4px 0px;"
        )
        # Rebuild lang rows to pick up new theme colors
        self.refresh()

    # ── Internal helpers ──────────────────────────────────────────────────

    def _apply_snapshot(self, snap: StatisticsSnapshot) -> None:
        """Pushes snapshot data into pre-built widgets."""
        update_stat_card(self._total_card,  str(snap.total_submissions))
        update_stat_card(self._easy_card,   str(snap.easy))
        update_stat_card(self._medium_card, str(snap.medium))
        update_stat_card(self._hard_card,   str(snap.hard))

        # Rebuild language rows
        while self._lang_list_layout.count():
            item = self._lang_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not snap.languages:
            empty = make_muted_label("No data yet")
            self._lang_list_layout.addWidget(empty)
        else:
            max_count = max((ls.count for ls in snap.languages), default=1)
            for lang_stat in snap.languages:
                row = self._make_lang_row(lang_stat, max_count)
                self._lang_list_layout.addWidget(row)

        # Last submission
        if snap.last_submission:
            self._last_label.setText(self._format_time(snap.last_submission))
        else:
            self._last_label.setText("No submissions yet")

    def _make_lang_row(
        self, lang_stat: LanguageStatistics, max_count: int
    ) -> QWidget:
        """Builds a language-count row with a mini progress bar."""
        row_widget = QWidget()
        layout = QVBoxLayout(row_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Label + count
        top = QHBoxLayout()
        top.setSpacing(8)

        lang_lbl = QLabel(lang_stat.language.title())
        lang_lbl.setStyleSheet(
            f"font-size: 13px; color: {theme.color('text')};"
        )
        top.addWidget(lang_lbl, 1)

        count_lbl = QLabel(str(lang_stat.count))
        count_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        count_lbl.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {theme.color('primary')};"
        )
        top.addWidget(count_lbl)
        layout.addLayout(top)

        # Mini progress bar
        bar = make_mini_progress_bar(
            value=lang_stat.count,
            maximum=max(max_count, 1),
        )
        layout.addWidget(bar)

        return row_widget

    @staticmethod
    def _format_time(iso_str: str) -> str:
        """Converts ISO-8601 UTC string to a readable format."""
        if not iso_str:
            return "—"
        try:
            from datetime import datetime
            dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
            local = dt.astimezone()
            return local.strftime("%B %d, %Y at %H:%M")
        except Exception:
            return iso_str[:16] if len(iso_str) >= 16 else iso_str
