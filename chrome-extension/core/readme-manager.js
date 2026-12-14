/**
 * @fileoverview Problem README generator compatible with core/readme_manager.py,
 * extended with structured explanation fields, verification status, and
 * multi-language section preservation.
 */

import { DESKTOP_LANGUAGE_DISPLAY_NAMES, LEETSYNC_VERSION } from "./contracts.js";

const DIFFICULTY_BADGE_COLORS = Object.freeze({
  Easy: "brightgreen",
  Medium: "yellow",
  Hard: "red",
});

export function difficultyBadge(difficulty) {
  const color = DIFFICULTY_BADGE_COLORS[difficulty] || "lightgrey";
  const label = DIFFICULTY_BADGE_COLORS[difficulty] ? difficulty : difficulty || "Unknown";
  return `![Difficulty](https://img.shields.io/badge/Difficulty-${label}-${color})`;
}

export function languageBadge(languageKey) {
  const display = DESKTOP_LANGUAGE_DISPLAY_NAMES[languageKey] || languageKey;
  const encoded = display.replace(/\+/g, "%2B").replace(/#/g, "%23").replace(/ /g, "%20");
  return `![Language](https://img.shields.io/badge/Language-${encoded}-blue)`;
}

function formatUtcFooterTimestamp(date = new Date()) {
  const yyyy = date.getUTCFullYear();
  const mm = String(date.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(date.getUTCDate()).padStart(2, "0");
  const hh = String(date.getUTCHours()).padStart(2, "0");
  const min = String(date.getUTCMinutes()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd} ${hh}:${min} UTC`;
}

function buildLanguageExplanationBlock({
  language,
  codeSource,
  submissionStatus,
  explanation,
}) {
  const display = DESKTOP_LANGUAGE_DISPLAY_NAMES[language] || language;
  const startMarker = `<!-- LEETSYNC:LANG:${language}:START -->`;
  const endMarker = `<!-- LEETSYNC:LANG:${language}:END -->`;
  const verificationLabel =
    codeSource === "accepted_submission" && submissionStatus === "Accepted"
      ? "Accepted Submission"
      : "Unverified Editor Code";

  const lines = [
    startMarker,
    `### ${display} (${verificationLabel})`,
    "",
  ];

  const approach = explanation?.approach?.trim() || "";
  const timeC = explanation?.timeComplexity?.trim() || "";
  const spaceC = explanation?.spaceComplexity?.trim() || "";
  const notes = explanation?.notes?.trim() || "";

  if (approach) {
    lines.push(`**Approach**\n\n${approach}`);
  } else {
    lines.push("*(Add your solution explanation here.)*");
  }

  if (timeC || spaceC) {
    lines.push("");
    if (timeC) lines.push(`- **Time Complexity:** ${timeC}`);
    if (spaceC) lines.push(`- **Space Complexity:** ${spaceC}`);
  }

  if (notes) {
    lines.push("", `**Notes**\n\n${notes}`);
  }

  lines.push(endMarker);
  return lines.join("\n");
}

/**
 * Extracts existing per-language explanation blocks from an existing problem README.
 * @param {string} existingMarkdown
 * @returns {Map<string, string>}
 */
export function extractExistingLanguageBlocks(existingMarkdown) {
  const blocks = new Map();
  if (typeof existingMarkdown !== "string" || !existingMarkdown) {
    return blocks;
  }
  const regex = /<!-- LEETSYNC:LANG:([a-z0-9_-]+):START -->[\s\S]*?<!-- LEETSYNC:LANG:\1:END -->/g;
  let match;
  while ((match = regex.exec(existingMarkdown)) !== null) {
    blocks.set(match[1], match[0]);
  }
  return blocks;
}

/**
 * Generates a problem-level README.md preserving multi-language explanations.
 *
 * @param {{
 *   metadata: { problemNumber: number, problemTitle: string, problemSlug: string, difficulty: string, url: string, isPaidOnly?: boolean, problemStatement?: string, examples?: string[], constraints?: string[] },
 *   language: string,
 *   allLanguages?: string[],
 *   codeSource: string,
 *   submissionStatus: string,
 *   explanation: { approach: string, timeComplexity: string, spaceComplexity: string, notes: string },
 *   existingReadme?: string,
 *   now?: Date
 * }} params
 */
export function generateProblemReadme({
  metadata,
  language,
  allLanguages = [language],
  codeSource,
  submissionStatus,
  explanation,
  existingReadme = "",
  includeProblemStatement = false,
  now = new Date(),
}) {
  const title = `${metadata.problemNumber}. ${metadata.problemTitle}`;
  const uniqueLangs = [...new Set([...allLanguages, language])].sort();
  const badges = [
    difficultyBadge(metadata.difficulty),
    ...uniqueLangs.map((l) => languageBadge(l)),
  ].join("  ");

  const problemLines = [`## Problem`, "", metadata.url];
  if (metadata.isPaidOnly) {
    problemLines.push("", "*Premium question — full statement is not redistributed. See the canonical LeetCode link above.*");
  } else if (includeProblemStatement && metadata.problemStatement) {
    problemLines.push("", metadata.problemStatement);
    if (Array.isArray(metadata.examples) && metadata.examples.length > 0) {
      problemLines.push("", ...metadata.examples);
    }
    if (Array.isArray(metadata.constraints) && metadata.constraints.length > 0) {
      problemLines.push("", "**Constraints:**", ...metadata.constraints.map((c) => `- ${c}`));
    }
  }

  const langDisplayList = uniqueLangs
    .map((l) => DESKTOP_LANGUAGE_DISPLAY_NAMES[l] || l)
    .join(", ");

  // Merge per-language explanation blocks so updating one language preserves others
  const existingBlocks = extractExistingLanguageBlocks(existingReadme);
  existingBlocks.set(
    language,
    buildLanguageExplanationBlock({ language, codeSource, submissionStatus, explanation })
  );

  const orderedBlocks = [];
  for (const lang of uniqueLangs) {
    if (existingBlocks.has(lang)) {
      orderedBlocks.push(existingBlocks.get(lang));
    }
  }

  const sections = [
    `# ${title}`,
    badges,
    problemLines.join("\n"),
    `## Language\n\n${langDisplayList}`,
    `## Explanation\n\n${orderedBlocks.join("\n\n")}`,
  ];

  if (explanation?.notes && explanation.notes.trim()) {
    sections.push(`## My Notes\n\n${explanation.notes.trimEnd()}`);
  }

  if (typeof existingReadme === "string") {
    const userMatch = existingReadme.match(/<!-- LEETSYNC:USER:START -->[\s\S]*?<!-- LEETSYNC:USER:END -->/);
    if (userMatch) {
      sections.push(userMatch[0]);
    }
  }

  sections.push(`---\n\n*Generated by LeetSync v${LEETSYNC_VERSION} — ${formatUtcFooterTimestamp(now)}*`);

  return `${sections.join("\n\n---\n\n")}\n`;
}
