import test from "node:test";
import assert from "node:assert/strict";
import { validateAndBuildSolutionPaths, isSafeRepoPath } from "../core/solution-manager.js";
import {
  emptyState,
  parseState,
  serializeState,
  detectSyncCase,
  applySyncCaseA,
  applySyncCaseB,
  applySyncCaseC,
  recentProblems,
} from "../core/state-manager.js";
import { generateProblemReadme } from "../core/readme-manager.js";
import { generateRepoReadme } from "../core/repo-readme-manager.js";

const PYTHON_STATE_FIXTURE =
  '{\n  "easy_count": 1,\n  "hard_count": 0,\n  "language_counts": {\n    "cpp": 1,\n    "java": 1,\n    "python": 1\n  },\n  "last_synced": "2026-08-04T09:00:00Z",\n  "medium_count": 1,\n  "pending_commit_hash": "",\n  "pending_push": false,\n  "pending_since": "",\n  "problems": {\n    "1": {\n      "difficulty": "Easy",\n      "folder_name": "0001-two-sum",\n      "languages": [\n        "cpp",\n        "python"\n      ],\n      "last_synced": "2026-08-03T12:00:00Z",\n      "notes": "hash map",\n      "problem_number": 1,\n      "problem_slug": "two-sum",\n      "problem_title": "Two Sum"\n    },\n    "15": {\n      "difficulty": "Medium",\n      "folder_name": "0015-3sum",\n      "languages": [\n        "java"\n      ],\n      "last_synced": "2026-08-04T09:00:00Z",\n      "notes": "",\n      "problem_number": 15,\n      "problem_slug": "3sum",\n      "problem_title": "3Sum"\n    }\n  },\n  "schema_version": 1,\n  "total_solved": 2\n}\n';

const PYTHON_ROOT_README_FIXTURE =
  '# LeetSync — LeetCode Solutions Repository\n\nA curated collection of LeetCode solutions managed with [LeetSync](https://github.com). Each solution includes a structured README and starter template.\n\n## Progress\n\n| Metric | Count |\n|--------|-------|\n| Total Solved | **2** |\n| Easy | 1 |\n| Medium | 1 |\n| Hard | 0 |\n\n## Difficulty Distribution\n\n🟢 Easy &nbsp; **1** (50%)  \n🟡 Medium &nbsp; **1** (50%)  \n🔴 Hard &nbsp; **0** (0%)\n\n## Language Distribution\n\n| Language | Solutions |\n|----------|----------|\n| C++ | 1 |\n| Java | 1 |\n| Python | 1 |\n\n## Recent Activity\n\n| Problem | Difficulty | Languages |\n|---------|------------|-----------|\n| [15. 3Sum](./0015-3sum/README.md) | Medium | Java |\n| [1. Two Sum](./0001-two-sum/README.md) | Easy | C++, Python |\n';

test("SolutionManager validates paths, rejects traversal, and blocks unsupported sync languages", () => {
  const ok = validateAndBuildSolutionPaths({
    problemNumber: 1,
    problemSlug: "two-sum",
    problemTitle: "Two Sum",
    language: "python",
    difficulty: "Easy",
  });
  assert.equal(ok.valid, true);
  assert.equal(ok.paths.solutionPath, "0001-two-sum/solution.py");

  const unsupported = validateAndBuildSolutionPaths({
    problemNumber: 1,
    problemSlug: "two-sum",
    problemTitle: "Two Sum",
    language: "typescript",
    difficulty: "Easy",
  });
  assert.equal(unsupported.valid, false);
  assert.equal(unsupported.errorCode, "UNSUPPORTED_SYNC_LANGUAGE");

  assert.equal(isSafeRepoPath("../secret"), false);
  assert.equal(isSafeRepoPath("0001-two-sum/solution.py"), true);
});

test("StateManager & RepoReadmeManager match Python-generated fixtures byte-for-byte", () => {
  let state = emptyState();
  state = applySyncCaseA(
    {
      problem_number: 1,
      problem_slug: "two-sum",
      problem_title: "Two Sum",
      difficulty: "Easy",
      languages: ["python"],
      folder_name: "0001-two-sum",
      last_synced: "2026-08-03T11:00:00Z",
      notes: "hash map",
    },
    state,
    "2026-08-03T11:00:00Z"
  );
  state = applySyncCaseC(1, "cpp", state, "2026-08-03T12:00:00Z");
  state = applySyncCaseA(
    {
      problem_number: 15,
      problem_slug: "3sum",
      problem_title: "3Sum",
      difficulty: "Medium",
      languages: ["java"],
      folder_name: "0015-3sum",
      last_synced: "2026-08-04T09:00:00Z",
      notes: "",
    },
    state,
    "2026-08-04T09:00:00Z"
  );

  assert.equal(serializeState(state), PYTHON_STATE_FIXTURE);
  assert.equal(generateRepoReadme(state), PYTHON_ROOT_README_FIXTURE);
  assert.equal(recentProblems(state, 5)[0].problem_number, 15);

  // Case B leaves counts unchanged
  assert.equal(detectSyncCase(1, "python", state), "B");
  const caseB = applySyncCaseB(1, "python", "updated note", state, "2026-08-05T00:00:00Z");
  assert.equal(caseB.total_solved, 2);
  assert.equal(caseB.problems["1"].notes, "updated note");
});

test("parseState refuses invalid JSON and unsupported schema versions", () => {
  assert.equal(parseState("{bad json").errorCode, "STATE_PARSE_ERROR");
  assert.equal(parseState('{"schema_version": 99}').errorCode, "UNSUPPORTED_SCHEMA_VERSION");
});

test("generateProblemReadme preserves multi-language blocks and labels unverified editor code", () => {
  const meta = {
    problemNumber: 1,
    problemTitle: "Two Sum",
    problemSlug: "two-sum",
    difficulty: "Easy",
    url: "https://leetcode.com/problems/two-sum/",
    isPaidOnly: false,
    problemStatement: "Find two numbers.",
  };

  const first = generateProblemReadme({
    metadata: meta,
    language: "cpp",
    allLanguages: ["cpp"],
    codeSource: "accepted_submission",
    submissionStatus: "Accepted",
    explanation: { approach: "C++ hash map", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "" },
  });

  const second = generateProblemReadme({
    metadata: meta,
    language: "python",
    allLanguages: ["cpp", "python"],
    codeSource: "editor",
    submissionStatus: "unverified_editor",
    explanation: { approach: "Python dict", timeComplexity: "O(n)", spaceComplexity: "O(n)", notes: "Check dupes" },
    existingReadme: first,
  });

  assert.match(second, /C\+\+ hash map/);
  assert.match(second, /Python dict/);
  assert.match(second, /Python \(Unverified Editor Code\)/);
  assert.match(second, /C\+\+ \(Accepted Submission\)/);
});

test("generateRepoReadme preserves unmanaged user content outside markers", () => {
  const custom = "# My Notes\n\n<!-- LEETSYNC:MANAGED:START -->\nold\n<!-- LEETSYNC:MANAGED:END -->\n\nFooter";
  const updated = generateRepoReadme(emptyState(), custom);
  assert.match(updated, /^# My Notes/);
  assert.match(updated, /Footer$/);
  assert.match(updated, /Total Solved \| \*\*0\*\*/);
});
