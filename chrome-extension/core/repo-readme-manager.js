/**
 * @fileoverview Repository root README.md generator matching core/repo_readme_manager.py.
 *
 * - Deterministic output from RepositoryState (no timestamps)
 * - Preserves unmanaged user-authored content outside managed markers if present
 */

import { DESKTOP_LANGUAGE_DISPLAY_NAMES } from "./contracts.js";
import { recentProblems } from "./state-manager.js";

const RECENT_COUNT = 5;
const MANAGED_START = "<!-- LEETSYNC:MANAGED:START -->";
const MANAGED_END = "<!-- LEETSYNC:MANAGED:END -->";

function sectionTitle() {
  return (
    "# LeetSync — LeetCode Solutions Repository\n\n" +
    "A curated collection of LeetCode solutions managed with " +
    "[LeetSync](https://github.com). " +
    "Each solution includes a structured README and starter template."
  );
}

function sectionStats(state) {
  return (
    "## Progress\n\n" +
    "| Metric | Count |\n" +
    "|--------|-------|\n" +
    `| Total Solved | **${state.total_solved}** |\n` +
    `| Easy | ${state.easy_count} |\n` +
    `| Medium | ${state.medium_count} |\n` +
    `| Hard | ${state.hard_count} |`
  );
}

function sectionDifficulty(state) {
  const total = state.total_solved || 1;
  const easyPct = Math.round((state.easy_count / total) * 100);
  const mediumPct = Math.round((state.medium_count / total) * 100);
  const hardPct = Math.round((state.hard_count / total) * 100);

  return (
    "## Difficulty Distribution\n\n" +
    `🟢 Easy &nbsp; **${state.easy_count}** (${easyPct}%)  \n` +
    `🟡 Medium &nbsp; **${state.medium_count}** (${mediumPct}%)  \n` +
    `🔴 Hard &nbsp; **${state.hard_count}** (${hardPct}%)`
  );
}

function sectionLanguages(state) {
  const entries = Object.entries(state.language_counts || {});
  if (entries.length === 0) {
    return "";
  }
  entries.sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const rows = entries.map(([key, count]) => {
    const display = DESKTOP_LANGUAGE_DISPLAY_NAMES[key] || key.charAt(0).toUpperCase() + key.slice(1);
    return `| ${display} | ${count} |`;
  });

  return (
    "## Language Distribution\n\n" +
    "| Language | Solutions |\n" +
    "|----------|----------|\n" +
    rows.join("\n")
  );
}

function sectionRecent(state) {
  const recent = recentProblems(state, RECENT_COUNT);
  if (recent.length === 0) {
    return "";
  }

  const rows = recent.map((p) => {
    const langs = [...(p.languages || [])]
      .sort()
      .map((l) => DESKTOP_LANGUAGE_DISPLAY_NAMES[l] || l)
      .join(", ");
    return `| [${p.problem_number}. ${p.problem_title}](./${p.folder_name}/README.md) | ${p.difficulty} | ${langs} |`;
  });

  return (
    "## Recent Activity\n\n" +
    "| Problem | Difficulty | Languages |\n" +
    "|---------|------------|-----------|\n" +
    rows.join("\n")
  );
}

/**
 * Generates repository root README.md matching core/repo_readme_manager.py.
 * If `existingReadme` contains `MANAGED_START`/`MANAGED_END` markers, replaces only
 * the managed region and preserves all unmanaged user-authored content.
 *
 * @param {object} state
 * @param {string} [existingReadme]
 * @returns {string}
 */
export function generateRepoReadme(state, existingReadme = "") {
  const sections = [
    sectionTitle(),
    sectionStats(state),
    sectionDifficulty(state),
    sectionLanguages(state),
    sectionRecent(state),
  ].filter((s) => s.trim().length > 0);

  const coreMarkdown = `${sections.join("\n\n")}\n`;

  if (
    typeof existingReadme === "string" &&
    existingReadme.includes(MANAGED_START) &&
    existingReadme.includes(MANAGED_END)
  ) {
    const startIdx = existingReadme.indexOf(MANAGED_START);
    const endIdx = existingReadme.indexOf(MANAGED_END) + MANAGED_END.length;
    const before = existingReadme.slice(0, startIdx);
    const after = existingReadme.slice(endIdx);
    return `${before}${MANAGED_START}\n${coreMarkdown}${MANAGED_END}${after}`;
  }

  return coreMarkdown;
}
