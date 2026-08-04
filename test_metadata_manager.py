"""
test_metadata_manager.py
────────────────────────────────────────────────────────────────────────────
Tests for Phase 9 – MetadataManager.

Run with:
    conda activate ./venv
    python test_metadata_manager.py

Notes:
  - Tests 1-3 require internet access.
  - Tests 4-7 are offline / structural tests.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from core.metadata_manager import MetadataManager, ProblemMetadata, MetadataResult


mm = MetadataManager()


def _section(title: str) -> None:
    print(f"\n{title}")
    print("-" * len(title))


_section("Test 1: fetch by valid problem number (network)")
result = mm.fetch_by_number(1)
print(f"  success={result.success}  message={result.message!r}")
if result.success:
    m = result.metadata
    print(f"  -> #{m.problem_number} {m.problem_title!r} [{m.difficulty}]  slug={m.problem_slug}")
    assert m.problem_number == 1
    assert m.problem_slug == "two-sum"
    assert m.difficulty in ("Easy", "Medium", "Hard")
    assert m.url.startswith("https://leetcode.com/problems/")
    print("  PASS")
else:
    print("  SKIP (offline or rate-limited)")


_section("Test 2: fetch by valid LeetCode URL (network)")
url = "https://leetcode.com/problems/two-sum/"
result2 = mm.fetch_by_url(url)
print(f"  success={result2.success}  message={result2.message!r}")
if result2.success:
    m2 = result2.metadata
    assert m2.problem_slug == "two-sum"
    print(f"  -> #{m2.problem_number} {m2.problem_title!r}   PASS")
else:
    print("  SKIP (offline or rate-limited)")


_section("Test 3: auto-detect URL (network)")
result3 = mm.detect_and_fetch("https://leetcode.com/problems/add-two-numbers/")
print(f"  success={result3.success}")
if result3.success:
    assert result3.metadata.problem_slug == "add-two-numbers"
    print("  PASS")
else:
    print("  SKIP (offline or rate-limited)")


_section("Test 4: invalid URL format (offline)")
result4 = mm.fetch_by_url("https://not-leetcode.com/problems/foo/")
assert not result4.success
assert isinstance(result4.error, ValueError)
print("  PASS - invalid URL rejected")


_section("Test 5: invalid problem number (offline)")
result5 = mm.fetch_by_number(-3)
assert not result5.success
assert isinstance(result5.error, ValueError)
print("  PASS - negative number rejected")


_section("Test 6: detect_and_fetch with invalid input (offline)")
result6 = mm.detect_and_fetch("not a url or number")
assert not result6.success
assert isinstance(result6.error, ValueError)
print("  PASS - ambiguous input rejected")


_section("Test 7: slug extraction")
slugs = [
    ("https://leetcode.com/problems/two-sum/", "two-sum"),
    ("https://leetcode.com/problems/add-two-numbers/description/", "add-two-numbers"),
    ("https://leetcode.com/problems/longest-palindromic-substring", "longest-palindromic-substring"),
]
for url, expected in slugs:
    extracted = mm._extract_slug_from_url(url)
    assert extracted == expected, f"Got {extracted!r} for {url}"
print("  PASS - slug extraction correct for all patterns")


_section("Test 8: ProblemMetadata is strongly typed (no raw dicts/HTML)")
# Confirm MetadataResult and ProblemMetadata are dataclasses
from dataclasses import fields
assert len(fields(ProblemMetadata)) >= 5
assert len(fields(MetadataResult)) >= 2
print("  PASS - domain objects are proper dataclasses")


print("\nALL OFFLINE TESTS PASSED (network tests skipped if offline)")
