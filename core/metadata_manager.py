"""
metadata_manager.py
────────────────────────────────────────────────────────────────────────────
MetadataManager is the sole owner of all external LeetCode communication.

It is responsible for:
  - URL construction and normalisation
  - HTTP requests (via requests library)
  - HTML parsing (via BeautifulSoup4 + lxml)
  - Metadata extraction
  - Conversion to strongly typed domain objects

Nothing else in the application touches HTML, JSON from LeetCode, HTTP
responses, or BeautifulSoup objects.  The boundary is enforced by the
return types: always ProblemMetadata / MetadataResult.
"""
import logging
import re
from dataclasses import dataclass
from typing import Optional

import requests
from bs4 import BeautifulSoup

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

_LEETCODE_BASE = "https://leetcode.com"
_PROBLEM_URL_TEMPLATE = "{base}/problems/{slug}/"
_GRAPHQL_URL = "https://leetcode.com/graphql"

# GraphQL query to fetch problem metadata
_GRAPHQL_QUERY = """
query getQuestionDetail($titleSlug: String!) {
  question(titleSlug: $titleSlug) {
    questionFrontendId
    title
    titleSlug
    difficulty
  }
}
"""

_REQUEST_TIMEOUT = 10  # seconds
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
_HEADERS = {
    "User-Agent": _USER_AGENT,
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://leetcode.com/",
}

# ─────────────────────────────────────────────────────────────────────────────
# Domain objects
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class ProblemMetadata:
    """
    Strongly typed representation of a LeetCode problem's metadata.

    Views and other managers consume this object only – they never see raw
    HTTP responses, JSON, or BeautifulSoup trees.
    """
    problem_number: int
    problem_slug:   str
    problem_title:  str
    difficulty:     str          # "Easy" | "Medium" | "Hard"
    url:            str


@dataclass
class MetadataResult:
    """
    Returned by every MetadataManager lookup method.

    Follows the same ProvisionResult / SolutionCreationResult convention
    established in earlier phases.
    """
    success:  bool
    message:  str
    metadata: Optional[ProblemMetadata] = None
    error:    Optional[Exception] = None


# ─────────────────────────────────────────────────────────────────────────────
# Manager
# ─────────────────────────────────────────────────────────────────────────────

class MetadataManager:
    """
    Owns all external LeetCode communication.

    The manager supports two input modes:
      1. Problem number  →  resolves slug via LeetCode's number-redirect,
                            then fetches metadata via GraphQL.
      2. LeetCode URL    →  extracts slug from URL, then fetches via GraphQL.

    No other component may construct LeetCode URLs or parse LeetCode HTML.
    """

    # ── Public API ───────────────────────────────────────────────────────────

    def fetch_by_number(self, problem_number: int) -> MetadataResult:
        """
        Fetches metadata for a LeetCode problem by its front-end problem number.

        Resolves the canonical slug via LeetCode's problems-list GraphQL
        endpoint, then retrieves full metadata.
        """
        if not isinstance(problem_number, int) or problem_number <= 0:
            return MetadataResult(
                success=False,
                message=f"Invalid problem number: {problem_number!r}. "
                        "Must be a positive integer.",
                error=ValueError("Invalid problem number."),
            )

        slug = self._resolve_slug_by_number(problem_number)
        if slug is None:
            return MetadataResult(
                success=False,
                message=f"Problem #{problem_number} not found on LeetCode. "
                        "Check your internet connection or verify the number.",
                error=LookupError(f"Slug not found for problem #{problem_number}"),
            )

        return self._fetch_by_slug(slug)

    def fetch_by_url(self, url: str) -> MetadataResult:
        """
        Fetches metadata for a LeetCode problem given its canonical URL.

        Example: ``https://leetcode.com/problems/two-sum/``
        """
        slug = self._extract_slug_from_url(url)
        if slug is None:
            return MetadataResult(
                success=False,
                message=f"Could not extract a valid LeetCode problem slug from: {url!r}. "
                        "Expected format: https://leetcode.com/problems/<slug>/",
                error=ValueError(f"Unrecognised LeetCode URL: {url!r}"),
            )

        return self._fetch_by_slug(slug)

    def detect_and_fetch(self, raw_input: str) -> MetadataResult:
        """
        Auto-detects whether the input is a problem number or a URL and
        dispatches to the appropriate fetch method.

        This is the primary entry point for the UI.
        """
        raw = raw_input.strip()

        if raw.isdigit():
            return self.fetch_by_number(int(raw))

        if self._looks_like_url(raw):
            return self.fetch_by_url(raw)

        return MetadataResult(
            success=False,
            message=f"Input {raw!r} is neither a valid problem number nor a "
                    "recognised LeetCode URL.",
            error=ValueError("Unrecognised input."),
        )

    # ── URL helpers ──────────────────────────────────────────────────────────

    def build_problem_url(self, slug: str) -> str:
        """Returns the canonical LeetCode URL for a given problem slug."""
        return _PROBLEM_URL_TEMPLATE.format(base=_LEETCODE_BASE, slug=slug)

    def _looks_like_url(self, text: str) -> bool:
        return text.startswith("http://") or text.startswith("https://")

    def _extract_slug_from_url(self, url: str) -> Optional[str]:
        """
        Extracts the problem slug from a LeetCode URL.

        Only accepts URLs on exactly ``leetcode.com`` (not substrings like
        ``not-leetcode.com``).

        Supported patterns:
          https://leetcode.com/problems/<slug>/
          https://leetcode.com/problems/<slug>/description/
        """
        try:
            from urllib.parse import urlparse
            parsed = urlparse(url)
            # Strict domain check – hostname must be exactly leetcode.com
            if parsed.hostname not in ("leetcode.com", "www.leetcode.com"):
                return None
            parts = [p for p in parsed.path.split("/") if p]
            # Expect path like /problems/<slug>[/...]
            if len(parts) >= 2 and parts[0] == "problems":
                slug = parts[1].lower()
                # Basic slug sanity – same rule as SolutionManager
                if re.match(r'^[a-z0-9][a-z0-9\-]*$', slug):
                    return slug
            return None
        except Exception:
            return None

    # ── Slug resolver ────────────────────────────────────────────────────────

    def _resolve_slug_by_number(self, problem_number: int) -> Optional[str]:
        """
        Uses LeetCode's GraphQL API to resolve a problem number to its slug.

        Falls back to None if the network is unavailable or the problem
        does not exist.
        """
        query = """
        query problemsetQuestionList($skip: Int!, $limit: Int!, $filters: QuestionListFilterInput) {
          problemsetQuestionList: questionList(
            categorySlug: ""
            limit: $limit
            skip: $skip
            filters: $filters
          ) {
            questions: data {
              frontendQuestionId: questionFrontendId
              titleSlug
            }
          }
        }
        """
        # We search in a narrow window around the number to limit payload size.
        skip = max(0, problem_number - 1)
        variables = {
            "skip": skip,
            "limit": 5,
            "filters": {},
        }

        try:
            response = requests.post(
                _GRAPHQL_URL,
                json={"query": query, "variables": variables},
                headers=_HEADERS,
                timeout=_REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            data = response.json()
            questions = (
                data.get("data", {})
                    .get("problemsetQuestionList", {})
                    .get("questions", [])
            )
            for q in questions:
                fid = q.get("frontendQuestionId", "")
                if str(fid) == str(problem_number):
                    return q.get("titleSlug")
            return None

        except requests.exceptions.ConnectionError as exc:
            logging.error("Network unavailable while resolving slug for #%d: %s", problem_number, exc)
            return None
        except requests.exceptions.Timeout as exc:
            logging.error("Timeout resolving slug for #%d: %s", problem_number, exc)
            return None
        except requests.exceptions.HTTPError as exc:
            logging.error("HTTP error resolving slug for #%d: %s", problem_number, exc)
            return None
        except (KeyError, ValueError) as exc:
            logging.error("Unexpected response structure resolving #%d: %s", problem_number, exc)
            return None

    # ── GraphQL metadata fetch ───────────────────────────────────────────────

    def _fetch_by_slug(self, slug: str) -> MetadataResult:
        """
        Fetches full problem metadata from LeetCode's GraphQL endpoint
        using the problem's slug.

        Returns a MetadataResult containing a ProblemMetadata on success.
        """
        variables = {"titleSlug": slug}

        try:
            response = requests.post(
                _GRAPHQL_URL,
                json={"query": _GRAPHQL_QUERY, "variables": variables},
                headers=_HEADERS,
                timeout=_REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            data = response.json()

        except requests.exceptions.ConnectionError as exc:
            logging.error("Network unavailable fetching metadata for %r: %s", slug, exc)
            return MetadataResult(
                success=False,
                message="Network unavailable. Check your internet connection and try again.",
                error=exc,
            )
        except requests.exceptions.Timeout as exc:
            logging.error("Timeout fetching metadata for %r: %s", slug, exc)
            return MetadataResult(
                success=False,
                message="The request to LeetCode timed out. Try again shortly.",
                error=exc,
            )
        except requests.exceptions.HTTPError as exc:
            status = exc.response.status_code if exc.response else "?"
            if status == 404:
                return MetadataResult(
                    success=False,
                    message=f"Problem {slug!r} not found on LeetCode (404).",
                    error=exc,
                )
            if status == 429:
                return MetadataResult(
                    success=False,
                    message="LeetCode rate-limited this request. Wait a moment and try again.",
                    error=exc,
                )
            logging.error("HTTP %s fetching metadata for %r: %s", status, slug, exc)
            return MetadataResult(
                success=False,
                message=f"LeetCode returned HTTP {status}. Try again later.",
                error=exc,
            )

        # ── Parse GraphQL response ────────────────────────────────────────
        try:
            question = data["data"]["question"]
            if question is None:
                return MetadataResult(
                    success=False,
                    message=f"Problem {slug!r} was not found on LeetCode.",
                    error=LookupError(f"question is null for slug {slug!r}"),
                )

            problem_number_raw = question.get("questionFrontendId", "")
            if not problem_number_raw or not str(problem_number_raw).isdigit():
                raise ValueError(f"Unexpected questionFrontendId: {problem_number_raw!r}")

            metadata = ProblemMetadata(
                problem_number=int(problem_number_raw),
                problem_slug=question.get("titleSlug", slug),
                problem_title=question.get("title", "Unknown"),
                difficulty=question.get("difficulty", "Unknown"),
                url=self.build_problem_url(slug),
            )

            logging.info(
                "Fetched metadata: #%d %s (%s)",
                metadata.problem_number,
                metadata.problem_title,
                metadata.difficulty,
            )

            return MetadataResult(
                success=True,
                message="Metadata fetched successfully.",
                metadata=metadata,
            )

        except (KeyError, TypeError, ValueError) as exc:
            logging.error("Failed to parse LeetCode GraphQL response for %r: %s", slug, exc)
            return MetadataResult(
                success=False,
                message="LeetCode returned an unexpected response format. "
                        "The site may have changed its API.",
                error=exc,
            )


# ─────────────────────────────────────────────────────────────────────────────
# Phase 16 – Manual metadata entry
# ─────────────────────────────────────────────────────────────────────────────

_VALID_DIFFICULTIES = frozenset({"Easy", "Medium", "Hard"})


@dataclass(frozen=True)
class ManualMetadataEntry:
    """
    Value object for manually entered problem metadata.

    This is the INPUT type for validate_manual_entry().  After validation,
    it is converted into a ProblemMetadata — the exact same type returned by
    GraphQL.  The remainder of the pipeline sees only ProblemMetadata and
    cannot distinguish the source.

    ``url`` is optional; if absent the canonical LeetCode URL is constructed
    from problem_slug.
    """
    problem_number: int
    problem_title:  str
    problem_slug:   str
    difficulty:     str    # must be "Easy" | "Medium" | "Hard"
    url:            str = ""


def validate_manual_entry(entry: ManualMetadataEntry) -> MetadataResult:
    """
    Validates a ManualMetadataEntry and converts it to a ProblemMetadata.

    Returns MetadataResult(success=True, metadata=ProblemMetadata(...)) on
    success so that it is type-identical to what GraphQL fetch returns.

    After this function, the pipeline has a ProblemMetadata and no longer
    knows whether metadata came from GraphQL or manual entry — zero branching.
    """
    errors: list[str] = []

    if not isinstance(entry.problem_number, int) or entry.problem_number <= 0:
        errors.append(f"Invalid problem number: {entry.problem_number!r}")

    if not entry.problem_title or not entry.problem_title.strip():
        errors.append("Problem title cannot be empty.")

    if not entry.problem_slug or not entry.problem_slug.strip():
        errors.append("Problem slug cannot be empty.")
    elif not re.match(r'^[a-z0-9][a-z0-9\-]*$', entry.problem_slug.strip()):
        errors.append(
            f"Invalid slug {entry.problem_slug!r}. "
            "Expected lowercase letters, digits, and hyphens only."
        )

    if entry.difficulty not in _VALID_DIFFICULTIES:
        errors.append(
            f"Invalid difficulty {entry.difficulty!r}. "
            f"Must be one of: {', '.join(sorted(_VALID_DIFFICULTIES))}"
        )

    if errors:
        return MetadataResult(
            success=False,
            message="; ".join(errors),
            error=ValueError("; ".join(errors)),
        )

    # Normalize URL — construct canonical URL if not provided
    slug = entry.problem_slug.strip()
    url  = entry.url.strip() if entry.url.strip() else (
        _PROBLEM_URL_TEMPLATE.format(base=_LEETCODE_BASE, slug=slug)
    )

    metadata = ProblemMetadata(
        problem_number=entry.problem_number,
        problem_slug=slug,
        problem_title=entry.problem_title.strip(),
        difficulty=entry.difficulty,
        url=url,
    )

    logging.info(
        "Manual metadata accepted: #%d %s (%s)",
        metadata.problem_number,
        metadata.problem_title,
        metadata.difficulty,
    )

    return MetadataResult(
        success=True,
        message="Manual metadata accepted.",
        metadata=metadata,
    )
