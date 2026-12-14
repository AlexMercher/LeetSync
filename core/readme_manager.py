"""
readme_manager.py
────────────────────────────────────────────────────────────────────────────
ReadmeManager is the sole authority over Markdown generation for LeetSync.

Responsibilities
  • Markdown generation via a structured template builder
  • Difficulty badge helpers
  • Markdown structural validation
  • Conversion to the ReadmeDocument domain object

NOT responsible for
  • Writing files  (→ SolutionManager)
  • Filesystem paths (→ WorkspaceManager)
  • Network requests  (→ MetadataManager)
  • Git operations    (→ RepositoryManager)

Dependency chain (DAG – no cycles)
  UI → ReadmeManager → (no manager dependencies)
  UI → SolutionManager.write_readme(ReadmeDocument)
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Optional

from core.metadata_manager import ProblemMetadata
from core.solution_manager import LANGUAGE_DISPLAY_NAMES, ProblemInfo, SolutionNotes

# ── Version tag embedded in every generated README ──────────────────────────
_LEETSYNC_VERSION = "1.0.0"


# ─────────────────────────────────────────────────────────────────────────────
# Domain objects – frozen (immutable) per Phase 10 mandate
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class ReadmeDocument:
    """
    Immutable document returned by ReadmeManager.generate().

    ReadmeDocument is a pure value object: it carries generated Markdown
    and metadata about that generation.  It never interacts with the
    filesystem.
    """
    title:        str          # e.g. "1. Two Sum"
    markdown:     str          # complete Markdown text
    generated_at: str          # ISO-8601 UTC timestamp string
    version:      str          # LeetSync version that produced this document


@dataclass(frozen=True)
class ReadmeGenerationResult:
    """
    Returned by every ReadmeManager public method.

    Follows the same ProvisionResult / SolutionCreationResult / MetadataResult
    convention established in earlier phases.
    """
    success:  bool
    message:  str
    document: Optional[ReadmeDocument] = None
    error:    Optional[Exception] = None


# ─────────────────────────────────────────────────────────────────────────────
# Badge helpers – centralised, never duplicated
# ─────────────────────────────────────────────────────────────────────────────

_DIFFICULTY_BADGE_COLORS = {
    "Easy":   "brightgreen",
    "Medium": "yellow",
    "Hard":   "red",
}

_DIFFICULTY_BADGE_LABELS = {
    "Easy":   "Easy",
    "Medium": "Medium",
    "Hard":   "Hard",
}


def _difficulty_badge(difficulty: str) -> str:
    """
    Returns a shields.io Markdown badge for the given difficulty.

    Example output::

        ![Difficulty](https://img.shields.io/badge/Difficulty-Easy-brightgreen)
    """
    color = _DIFFICULTY_BADGE_COLORS.get(difficulty, "lightgrey")
    label = _DIFFICULTY_BADGE_LABELS.get(difficulty, difficulty)
    url = f"https://img.shields.io/badge/Difficulty-{label}-{color}"
    return f"![Difficulty]({url})"


def _language_badge(language_key: str) -> str:
    """
    Returns a shields.io Markdown badge for the programming language.

    Example output::

        ![Language](https://img.shields.io/badge/Language-Python-blue)
    """
    display = LANGUAGE_DISPLAY_NAMES.get(language_key, language_key)
    # URL-encode spaces (e.g. "C++" → "C%2B%2B")
    encoded = display.replace("+", "%2B").replace("#", "%23").replace(" ", "%20")
    url = f"https://img.shields.io/badge/Language-{encoded}-blue"
    return f"![Language]({url})"


# ─────────────────────────────────────────────────────────────────────────────
# Manager
# ─────────────────────────────────────────────────────────────────────────────

class ReadmeManager:
    """
    Generates Markdown README documents for LeetCode solutions.

    Has zero manager dependencies – it consumes only domain objects
    (ProblemMetadata, ProblemInfo) and produces ReadmeDocument values.
    This makes it independently unit-testable with no mocking required.
    """

    # ── Public API ───────────────────────────────────────────────────────────

    def generate(
        self,
        metadata: ProblemMetadata,
        info: ProblemInfo,
        explanation: Optional[str] = None,
        notes: Optional[SolutionNotes] = None,
        existing_markdown: Optional[str] = None,
    ) -> ReadmeGenerationResult:
        """
        Generates a complete README document for a solution.

        Parameters
        ----------
        metadata : ProblemMetadata
            Fetched from LeetCode via MetadataManager.
        info : ProblemInfo
            User-selected options (language, etc.).
        explanation : str, optional
            User-authored Markdown solution explanation.
        notes : SolutionNotes, optional
            User-authored Markdown personal learning notes.

        Returns
        -------
        ReadmeGenerationResult
            Contains a ReadmeDocument on success, or error details on failure.
        """
        validation_error = self._validate_inputs(metadata, info)
        if validation_error:
            return ReadmeGenerationResult(
                success=False,
                message=validation_error,
                error=ValueError(validation_error),
            )

        try:
            markdown = self._build_markdown(metadata, info, explanation, notes, existing_markdown)
            title = self._build_title(metadata)

            validation_msg = self._validate_markdown(markdown)
            if validation_msg:
                return ReadmeGenerationResult(
                    success=False,
                    message=f"Generated Markdown failed validation: {validation_msg}",
                    error=RuntimeError(validation_msg),
                )

            document = ReadmeDocument(
                title=title,
                markdown=markdown,
                generated_at=datetime.now(timezone.utc).isoformat(),
                version=_LEETSYNC_VERSION,
            )

            logging.info(
                "README generated: %s  language=%s  difficulty=%s",
                title,
                info.language,
                metadata.difficulty,
            )

            return ReadmeGenerationResult(
                success=True,
                message="README generated successfully.",
                document=document,
            )

        except Exception as exc:
            logging.error("README generation failed: %s", exc)
            return ReadmeGenerationResult(
                success=False,
                message=f"README generation failed: {exc}",
                error=exc,
            )

    # ── Validation ────────────────────────────────────────────────────────────

    def _validate_inputs(
        self,
        metadata: Optional[ProblemMetadata],
        info: Optional[ProblemInfo],
    ) -> Optional[str]:
        """
        Validates inputs before any Markdown is generated.

        Returns an error message string on failure, or None on success.
        """
        if metadata is None:
            return "ProblemMetadata is required."
        if info is None:
            return "ProblemInfo is required."
        if not metadata.problem_title or not metadata.problem_title.strip():
            return "Problem title is empty."
        if not metadata.url or not metadata.url.strip():
            return "Problem URL is missing."
        if not info.language or not info.language.strip():
            return "Language is missing."
        if info.problem_number <= 0:
            return f"Invalid problem number: {info.problem_number}."
        return None

    def _validate_markdown(self, markdown: str) -> Optional[str]:
        """
        Structural validation of the generated Markdown.

        Checks for the presence of mandatory sections.
        Returns an error description on failure, or None on success.
        """
        if not markdown or not markdown.strip():
            return "Generated Markdown is empty."
        if "## Problem" not in markdown:
            return "Missing '## Problem' section."
        if "## Language" not in markdown:
            return "Missing '## Language' section."
        if "## Solution" not in markdown and "## Explanation" not in markdown:
            return "Missing '## Solution' or '## Explanation' section."
        if "Generated by LeetSync" not in markdown:
            return "Missing LeetSync footer."
        return None

    # ── Template builder ──────────────────────────────────────────────────────

    def _build_title(self, metadata: ProblemMetadata) -> str:
        """Returns the H1 title for the README."""
        return f"{metadata.problem_number}. {metadata.problem_title}"

    def _extract_language_blocks(self, existing_markdown: Optional[str]) -> Dict[str, str]:
        """Extracts per-language managed blocks written by Chrome extension or desktop."""
        if not existing_markdown:
            return {}
        pattern = re.compile(
            r"<!-- LEETSYNC:LANG:([a-z0-9_-]+):START -->.*?<!-- LEETSYNC:LANG:\1:END -->",
            re.DOTALL,
        )
        return {m.group(1): m.group(0) for m in pattern.finditer(existing_markdown)}

    def _extract_unmanaged_user_block(self, existing_markdown: Optional[str]) -> str:
        """Preserves optional <!-- LEETSYNC:USER:START -->...<!-- LEETSYNC:USER:END --> user content."""
        if not existing_markdown:
            return ""
        m = re.search(
            r"<!-- LEETSYNC:USER:START -->.*?<!-- LEETSYNC:USER:END -->",
            existing_markdown,
            re.DOTALL,
        )
        return m.group(0) if m else ""

    def _build_markdown(
        self,
        metadata: ProblemMetadata,
        info: ProblemInfo,
        explanation: Optional[str] = None,
        notes: Optional[SolutionNotes] = None,
        existing_markdown: Optional[str] = None,
    ) -> str:
        """
        Assembles the complete Markdown document from discrete section builders.
        Preserves other-language explanation blocks and unmanaged user sections when present.
        """
        preserved_blocks = self._extract_language_blocks(existing_markdown)
        other_langs = {k: v for k, v in preserved_blocks.items() if k != info.language}
        user_block = self._extract_unmanaged_user_block(existing_markdown)

        if other_langs:
            display = LANGUAGE_DISPLAY_NAMES.get(info.language, info.language)
            body = explanation.strip() if explanation and explanation.strip() else "*(Add your solution explanation here.)*"
            current_block = (
                f"<!-- LEETSYNC:LANG:{info.language}:START -->\n"
                f"### {display}\n\n"
                f"{body}\n"
                f"<!-- LEETSYNC:LANG:{info.language}:END -->"
            )
            all_blocks = {**other_langs, info.language: current_block}
            ordered_langs = sorted(all_blocks.keys())
            explanation_section = "## Explanation\n\n" + "\n\n".join(all_blocks[k] for k in ordered_langs)
            badges_section = "  ".join([_difficulty_badge(metadata.difficulty)] + [_language_badge(k) for k in ordered_langs])
            language_section = "## Language\n\n" + ", ".join(LANGUAGE_DISPLAY_NAMES.get(k, k) for k in ordered_langs)
        else:
            explanation_section = self._section_explanation(explanation)
            badges_section = self._section_badges(metadata, info)
            language_section = self._section_language(info)

        sections = [
            self._section_header(metadata),
            badges_section,
            self._section_problem(metadata),
            language_section,
            explanation_section,
            self._section_notes(notes),   # None/empty → omitted
            user_block,
            self._section_footer(),
        ]
        # Join non-empty sections with a horizontal rule separator
        return "\n\n---\n\n".join(s for s in sections if s)

    # ── Section builders ──────────────────────────────────────────────────────

    def _section_header(self, metadata: ProblemMetadata) -> str:
        """Produces the H1 title block."""
        return f"# {self._build_title(metadata)}"

    def _section_badges(
        self,
        metadata: ProblemMetadata,
        info: ProblemInfo,
    ) -> str:
        """Produces the badge row."""
        diff_badge = _difficulty_badge(metadata.difficulty)
        lang_badge = _language_badge(info.language)
        return f"{diff_badge}  {lang_badge}"

    def _section_problem(self, metadata: ProblemMetadata) -> str:
        """Produces the ## Problem section with the canonical LeetCode URL."""
        return f"## Problem\n\n{metadata.url}"

    def _section_language(self, info: ProblemInfo) -> str:
        """Produces the ## Language section."""
        display = LANGUAGE_DISPLAY_NAMES.get(info.language, info.language)
        return f"## Language\n\n{display}"

    def _section_explanation(self, explanation: Optional[str]) -> str:
        """Produces the ## Explanation section."""
        if explanation and explanation.strip():
            return f"## Explanation\n\n{explanation.strip()}"
        return "## Solution\n\n*(Add your solution explanation here.)*"

    def _section_notes(self, notes: Optional[SolutionNotes]) -> str:
        """
        Produces the ``## My Notes`` section only when notes are non-empty.

        User Markdown is included verbatim – LeetSync never reformats or
        escapes the content.  An empty notes object or None returns an
        empty string, causing the section to be omitted from the document.
        """
        if not notes or not notes.content.strip():
            return ""  # section omitted – no empty heading generated
        return f"## My Notes\n\n{notes.content.rstrip()}"

    def _section_footer(self) -> str:
        """
        Produces the LeetSync footer with version and generation timestamp.

        The timestamp is deliberately placed here (not in ReadmeDocument)
        so the footer text is part of the validated Markdown body.
        """
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        return (
            f"---\n\n"
            f"*Generated by LeetSync v{_LEETSYNC_VERSION} — {now}*"
        )
