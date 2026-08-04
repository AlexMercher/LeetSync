"""
template_manager.py
────────────────────────────────────────────────────────────────────────────
TemplateManager is the sole authority over language-specific solution
starter templates.

Responsibilities
  • Language-to-template mapping (centralised)
  • Template selection by language key
  • Template validation

NOT responsible for
  • Filesystem operations  (→ SolutionManager)
  • README generation      (→ ReadmeManager)
  • Network requests        (→ MetadataManager)
  • Git operations          (→ RepositoryManager)
  • Path resolution         (→ WorkspaceManager)

Zero manager dependencies – independently unit-testable with no mocking.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from core.solution_manager import LANGUAGE_DISPLAY_NAMES, ProblemInfo

# ─────────────────────────────────────────────────────────────────────────────
# Centralised template registry
# ─────────────────────────────────────────────────────────────────────────────
# Each value is the full text content of the starter file (trailing newline
# included so editors do not warn about missing final newline).

_SOLUTION_TEMPLATES: Dict[str, str] = {
    "python": (
        "class Solution:\n"
        "    pass\n"
    ),
    "cpp": (
        "class Solution {\n"
        "public:\n"
        "\n"
        "};\n"
    ),
    "java": (
        "class Solution {\n"
        "\n"
        "}\n"
    ),
    "javascript": (
        "var solution = function() {\n"
        "\n"
        "};\n"
    ),
    "csharp": (
        "public class Solution\n"
        "{\n"
        "\n"
        "}\n"
    ),
}


# ─────────────────────────────────────────────────────────────────────────────
# Domain objects
# ─────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SolutionTemplate:
    """
    Immutable carrier for a generated solution template.

    ``language_key`` is the canonical key (e.g. ``"python"``).
    ``content``      is the complete template text ready to be written.
    ``display_name`` is the human-readable language name (e.g. ``"Python"``).
    """
    language_key:  str
    content:       str
    display_name:  str


@dataclass(frozen=True)
class TemplateResult:
    """
    Returned by TemplateManager.get_template().

    Follows the same result-dataclass convention used throughout LeetSync.
    """
    success:   bool
    message:   str
    template:  Optional[SolutionTemplate] = None
    error:     Optional[Exception] = None


# ─────────────────────────────────────────────────────────────────────────────
# Manager
# ─────────────────────────────────────────────────────────────────────────────

class TemplateManager:
    """
    Returns language-appropriate solution starter templates.

    TemplateManager owns the single canonical copy of every starter template.
    No other manager or view may define or inline solution template strings.
    If the template for a language changes, only this class needs updating.
    """

    # ── Public API ───────────────────────────────────────────────────────────

    def get_template(self, language_key: str) -> TemplateResult:
        """
        Returns the starter template for the given language key.

        Parameters
        ----------
        language_key : str
            Canonical language identifier (e.g. ``"python"``, ``"cpp"``).

        Returns
        -------
        TemplateResult
            Contains a ``SolutionTemplate`` on success, or error details
            on failure.
        """
        if not language_key or not language_key.strip():
            return TemplateResult(
                success=False,
                message="Language key must not be empty.",
                error=ValueError("Empty language key."),
            )

        content = _SOLUTION_TEMPLATES.get(language_key)
        if content is None:
            supported = list(_SOLUTION_TEMPLATES.keys())
            return TemplateResult(
                success=False,
                message=(
                    f"No template found for language {language_key!r}. "
                    f"Supported: {supported}"
                ),
                error=KeyError(language_key),
            )

        display = LANGUAGE_DISPLAY_NAMES.get(language_key, language_key)
        template = SolutionTemplate(
            language_key=language_key,
            content=content,
            display_name=display,
        )
        return TemplateResult(
            success=True,
            message=f"Template retrieved for {display}.",
            template=template,
        )

    def get_template_for_problem(self, problem_info: ProblemInfo) -> TemplateResult:
        """
        Convenience method that resolves the language from a ``ProblemInfo``
        and delegates to ``get_template()``.
        """
        return self.get_template(problem_info.language)

    @staticmethod
    def supported_languages() -> Dict[str, str]:
        """
        Returns a mapping of language key → display name for all languages
        that have a registered template.
        """
        return {k: LANGUAGE_DISPLAY_NAMES.get(k, k) for k in _SOLUTION_TEMPLATES}

    # ── Validation ────────────────────────────────────────────────────────────

    def is_language_supported(self, language_key: str) -> bool:
        """Returns True if a template exists for the given language key."""
        return language_key in _SOLUTION_TEMPLATES

    def validate_template_content(self, content: str) -> bool:
        """
        Minimal structural validation: template must be non-empty.

        Subclasses or future phases may extend this with syntax checks.
        """
        return bool(content and content.strip())
