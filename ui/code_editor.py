"""
ui/code_editor.py
──────────────────────────────────────────────────────────────────────────────
CodeEditor – a reusable, self-contained code editing widget.

Design principles
─────────────────
  • CodeEditor(QPlainTextEdit) owns ALL editor-specific behaviour.
  • NewSolutionView only composes this widget — it never implements
    editor logic itself.
  • Every future editor feature (syntax highlighting, line numbers,
    bracket matching, search) must be added HERE, not in any view.

Features in Phase 15
─────────────────────
  • Monospace font, configurable tab width (default 4 spaces)
  • Tab key → spaces conversion
  • Auto-indentation: carries forward leading whitespace on Enter
  • Current-line highlight (read-only background accent)
  • Undo / Redo (Qt built-in via QTextDocument)
  • Copy / Cut / Paste / Select All (Qt built-in)
  • Word-wrap OFF by default (configurable)
  • Clean/dirty document state with explicit mark_clean()
  • Unicode-safe (Qt internally uses UTF-16; reads/writes as str)
  • Line endings: normalized to LF on load, written as-is by caller

Architecture hooks for future phases
──────────────────────────────────────
  • paintEvent is not overridden – line-number gutter can be added via
    the standard QPlainTextEdit + QWidget side-by-side pattern.
  • No syntax highlighting rules are installed yet; QSyntaxHighlighter
    can be attached externally by calling highlighter.setDocument(editor.document()).
  • Theme changes are signalled by ThemeManager.register() so the
    current-line highlight color updates live.

Styling
───────
  The base QPlainTextEdit style comes from the global QSS sheet.
  The current-line extra-selection uses ThemeManager tokens so it
  automatically respects the active theme.
"""
from __future__ import annotations

import logging
from typing import List

from PySide6.QtCore import Qt, QEvent, QSize
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from ui.theme import theme


class CodeEditor(QPlainTextEdit):
    """
    Production code editor widget.

    Instantiate via ``make_code_editor()`` in ``ui.components`` or directly.

    Public API
    ──────────
        editor.set_content(text)       Load text without marking modified
        editor.mark_clean()            Reset modified flag to False
        editor.is_modified() -> bool   True if content changed since last clean
        editor.tab_width               Property: spaces per Tab (default 4)
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        tab_width: int = 4,
    ) -> None:
        super().__init__(parent)

        self._tab_width: int = tab_width
        self._setup_editor()

        # Subscribe to theme changes for live current-line highlight refresh
        theme.register(self._on_theme_changed)

        # Initial highlight pass
        self.cursorPositionChanged.connect(self._highlight_current_line)
        self._highlight_current_line()

    # ── Public API ─────────────────────────────────────────────────────────

    @property
    def tab_width(self) -> int:
        """Number of spaces inserted per Tab key press."""
        return self._tab_width

    @tab_width.setter
    def tab_width(self, value: int) -> None:
        self._tab_width = max(1, value)
        self._apply_tab_stop()

    def set_content(self, text: str) -> None:
        """
        Load text into the editor WITHOUT marking the document modified.

        Normalizes line endings to LF so the document is consistent
        regardless of platform origin (e.g. CRLF from Windows templates).
        Undo history is cleared so Ctrl+Z cannot undo the initial load.
        """
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        # Block signals to suppress textChanged during programmatic load
        self.blockSignals(True)
        self.setPlainText(normalized)
        self.document().setModified(False)
        self.blockSignals(False)
        # Restore cursor-position highlight without dirtying document
        self._highlight_current_line()

    def mark_clean(self) -> None:
        """
        Marks the current document state as 'clean' (unmodified).

        Call after:
          • Successful Create Solution  → user can keep editing; future
            changes will re-trigger the unsaved-changes guard.
          • Successful Sync             → document content is committed.
        """
        self.document().setModified(False)

    def is_modified(self) -> bool:
        """
        Returns True if the document has been modified since the last
        ``set_content()`` or ``mark_clean()`` call.

        Uses Qt's authoritative QTextDocument.isModified() flag — this is
        more reliable than string comparison because it tracks structural
        edits (e.g. format changes) as well as text changes.
        """
        return self.document().isModified()

    # ── Qt overrides ───────────────────────────────────────────────────────

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """
        Intercepts key events to implement:
          • Tab    → insert N spaces (no literal tab characters)
          • Enter  → auto-indent (carry forward leading whitespace)

        All other keys are forwarded to QPlainTextEdit for default handling
        (including Ctrl+Z Undo, Ctrl+Y/Shift+Ctrl+Z Redo, Ctrl+C/V/X, etc.)
        """
        key = event.key()
        modifiers = event.modifiers()

        # ── Tab → spaces ───────────────────────────────────────────────
        if key == Qt.Key.Key_Tab and modifiers == Qt.KeyboardModifier.NoModifier:
            cursor = self.textCursor()
            if cursor.hasSelection():
                # Indent all selected lines
                self._indent_selection(cursor, indent=True)
            else:
                cursor.insertText(" " * self._tab_width)
            return

        # ── Shift+Tab → dedent ─────────────────────────────────────────
        if key == Qt.Key.Key_Backtab:
            cursor = self.textCursor()
            self._indent_selection(cursor, indent=False)
            return

        # ── Enter → auto-indent ────────────────────────────────────────
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cursor = self.textCursor()
            current_line = cursor.block().text()
            leading_spaces = len(current_line) - len(current_line.lstrip(" "))
            # Insert newline then duplicate leading whitespace
            cursor.insertText("\n" + " " * leading_spaces)
            self.setTextCursor(cursor)
            return

        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        """Unregister theme callback when the editor is destroyed."""
        theme.unregister(self._on_theme_changed)
        super().closeEvent(event)

    # ── Setup ──────────────────────────────────────────────────────────────

    def _setup_editor(self) -> None:
        """Applies all editor-specific configuration."""
        # Monospace font — cascade through common installed families
        font = QFont()
        # Try each in priority order; Qt uses the first family it can find
        font.setFamilies([
            "JetBrains Mono",
            "Cascadia Code",
            "Cascadia Mono",
            "Fira Code",
            "Consolas",
            "Courier New",
        ])
        font.setFixedPitch(True)
        font.setPointSize(12)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)

        # Disable word wrap — code should scroll horizontally
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        # Tab stop (visual only; Tab key inserts spaces via keyPressEvent)
        self._apply_tab_stop()

        # Height: editor is the visual centrepiece of the page
        self.setMinimumHeight(400)
        self.setMaximumHeight(700)

        # Allow undo/redo (Qt default is True, but explicit for clarity)
        self.setUndoRedoEnabled(True)

        # Object name drives the specialised #code_editor QSS block
        self.setObjectName("code_editor")


    def _apply_tab_stop(self) -> None:
        """Sets QPlainTextEdit's visual tab stop to match self._tab_width."""
        fm = self.fontMetrics()
        # tabStopDistance takes pixels; approximate space width × tab_width
        space_px = fm.horizontalAdvance(" ")
        self.setTabStopDistance(space_px * self._tab_width)

    # ── Current-line highlight ─────────────────────────────────────────────

    def _highlight_current_line(self) -> None:
        """
        Paints a subtle background tint on the line under the cursor.

        Uses QPlainTextEdit.ExtraSelections — zero performance cost for
        read-only decorations; no text content or cursor is altered.
        """
        if self.isReadOnly():
            return

        selection = QTextEdit.ExtraSelection()
        line_color = QColor(theme.color("surface_2"))
        selection.format.setBackground(line_color)
        selection.format.setProperty(
            QTextCharFormat.Property.FullWidthSelection, True
        )
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        self.setExtraSelections([selection])

    # ── Indent / Dedent helpers ────────────────────────────────────────────

    def _indent_selection(self, cursor: QTextCursor, indent: bool) -> None:
        """
        Indents or dedents every line in the current selection.

        indent=True  → prepend N spaces to each selected line
        indent=False → remove up to N spaces from start of each selected line
        """
        start_pos = cursor.selectionStart()
        end_pos   = cursor.selectionEnd()

        cursor.setPosition(start_pos)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)

        cursor.beginEditBlock()
        while True:
            if indent:
                cursor.insertText(" " * self._tab_width)
            else:
                # Remove up to tab_width leading spaces
                line_text = cursor.block().text()
                spaces = min(
                    self._tab_width,
                    len(line_text) - len(line_text.lstrip(" ")),
                )
                if spaces:
                    cursor.movePosition(
                        QTextCursor.MoveOperation.Right,
                        QTextCursor.MoveMode.KeepAnchor,
                        spaces,
                    )
                    cursor.removeSelectedText()

            if cursor.position() >= end_pos:
                break
            if not cursor.movePosition(QTextCursor.MoveOperation.NextBlock):
                break

        cursor.endEditBlock()

    # ── Theme callback ─────────────────────────────────────────────────────

    def _on_theme_changed(self) -> None:
        """Re-applies the current-line highlight with updated theme colors."""
        self._highlight_current_line()
