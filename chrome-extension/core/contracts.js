/**
 * @fileoverview Canonical LeetSync contracts matching the Python desktop app.
 * Keep in sync with core/solution_manager.py, core/state_manager.py,
 * core/metadata_manager.py, and core/repository_manager.py.
 */

export const LEETSYNC_VERSION = "1.0.0";
export const STATE_SCHEMA_VERSION = 1;
export const STATE_FILE_NAME = ".leetsync-state.json";
export const IDENTITY_FILE_NAME = ".leetsync.json";

export const VALID_DIFFICULTIES = Object.freeze(["Easy", "Medium", "Hard"]);

export const DESKTOP_LANGUAGE_EXTENSIONS = Object.freeze({
  cpp: ".cpp",
  python: ".py",
  java: ".java",
  javascript: ".js",
  csharp: ".cs",
});

export const DESKTOP_LANGUAGE_DISPLAY_NAMES = Object.freeze({
  cpp: "C++",
  python: "Python",
  java: "Java",
  javascript: "JavaScript",
  csharp: "C#",
});

const SLUG_REGEX = /^[a-z0-9][a-z0-9-]*$/;

/**
 * Validates a problem number (must be a positive integer).
 * @param {unknown} num
 * @returns {boolean}
 */
export function isValidProblemNumber(num) {
  return Number.isInteger(num) && num > 0;
}

/**
 * Validates a problem slug (lowercase alphanumeric + hyphens).
 * @param {unknown} slug
 * @returns {boolean}
 */
export function isValidSlug(slug) {
  return typeof slug === "string" && SLUG_REGEX.test(slug.trim());
}

/**
 * Generates canonical solution folder name: NNNN-problem-slug.
 * @param {number} problemNumber
 * @param {string} problemSlug
 * @returns {string}
 */
export function generateFolderName(problemNumber, problemSlug) {
  if (!isValidProblemNumber(problemNumber)) {
    throw new Error(`Invalid problem number: ${String(problemNumber)}`);
  }
  const cleanSlug = typeof problemSlug === "string" ? problemSlug.trim().toLowerCase() : "";
  if (!isValidSlug(cleanSlug)) {
    throw new Error(`Invalid problem slug: ${String(problemSlug)}`);
  }
  const padded = String(problemNumber).padStart(4, "0");
  return `${padded}-${cleanSlug}`;
}

/**
 * Generates canonical solution filename: solution.<ext>.
 * @param {string} canonicalLanguage
 * @returns {string}
 */
export function generateSolutionFilename(canonicalLanguage) {
  const ext = DESKTOP_LANGUAGE_EXTENSIONS[canonicalLanguage];
  if (!ext) {
    throw new Error(`Unsupported desktop canonical language: ${String(canonicalLanguage)}`);
  }
  return `solution${ext}`;
}

/**
 * Generates standard LeetSync commit message.
 * @param {number} problemNumber
 * @param {string} problemTitle
 * @returns {string}
 */
export function buildCommitMessage(problemNumber, problemTitle) {
  return `LeetCode ${problemNumber}: ${problemTitle}`;
}

/**
 * Checks whether a parsed .leetsync-state.json object has a supported schema.
 * @param {unknown} data
 * @returns {boolean}
 */
export function isValidStateSchema(data) {
  if (!data || typeof data !== "object") {
    return false;
  }
  const version = Number(data.schema_version);
  return Number.isInteger(version) && version === STATE_SCHEMA_VERSION;
}
