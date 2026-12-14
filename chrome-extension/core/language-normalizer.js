/**
 * @fileoverview Normalizes LeetCode language identifiers and display names
 * into LeetSync canonical language keys.
 */

import {
  DESKTOP_LANGUAGE_DISPLAY_NAMES,
  DESKTOP_LANGUAGE_EXTENSIONS,
} from "./contracts.js";

const LEETCODE_TO_CANONICAL = Object.freeze({
  cpp: "cpp",
  "c++": "cpp",
  python: "python",
  python3: "python",
  py: "python",
  java: "java",
  javascript: "javascript",
  js: "javascript",
  csharp: "csharp",
  "c#": "csharp",
  cs: "csharp",
});

const EXTENDED_LANGUAGES = Object.freeze({
  typescript: { extension: ".ts", displayName: "TypeScript" },
  ts: { extension: ".ts", displayName: "TypeScript", canonical: "typescript" },
  golang: { extension: ".go", displayName: "Go" },
  go: { extension: ".go", displayName: "Go", canonical: "golang" },
  rust: { extension: ".rs", displayName: "Rust" },
  kotlin: { extension: ".kt", displayName: "Kotlin" },
  swift: { extension: ".swift", displayName: "Swift" },
  ruby: { extension: ".rb", displayName: "Ruby" },
  scala: { extension: ".scala", displayName: "Scala" },
  php: { extension: ".php", displayName: "PHP" },
  c: { extension: ".c", displayName: "C" },
  dart: { extension: ".dart", displayName: "Dart" },
  elixir: { extension: ".ex", displayName: "Elixir" },
  erlang: { extension: ".erl", displayName: "Erlang" },
  racket: { extension: ".rkt", displayName: "Racket" },
  mysql: { extension: ".sql", displayName: "MySQL" },
  mssql: { extension: ".sql", displayName: "MS SQL Server" },
  oraclesql: { extension: ".sql", displayName: "Oracle" },
  postgresql: { extension: ".sql", displayName: "PostgreSQL" },
  pythondata: { extension: ".py", displayName: "Pandas" },
});

/**
 * Normalizes a LeetCode language slug or UI label.
 * @param {string} rawLanguage
 * @returns {{
 *   canonical: string | null,
 *   raw: string,
 *   displayName: string | null,
 *   extension: string | null,
 *   desktopSupported: boolean,
 *   recognized: boolean
 * }}
 */
export function normalizeLanguage(rawLanguage) {
  if (typeof rawLanguage !== "string" || !rawLanguage.trim()) {
    return {
      canonical: null,
      raw: String(rawLanguage ?? ""),
      displayName: null,
      extension: null,
      desktopSupported: false,
      recognized: false,
    };
  }

  const trimmed = rawLanguage.trim();
  const lowered = trimmed.toLowerCase();

  const desktopKey = LEETCODE_TO_CANONICAL[lowered];
  if (desktopKey) {
    return {
      canonical: desktopKey,
      raw: trimmed,
      displayName: DESKTOP_LANGUAGE_DISPLAY_NAMES[desktopKey],
      extension: DESKTOP_LANGUAGE_EXTENSIONS[desktopKey],
      desktopSupported: true,
      recognized: true,
    };
  }

  const extended = EXTENDED_LANGUAGES[lowered];
  if (extended) {
    return {
      canonical: extended.canonical || lowered,
      raw: trimmed,
      displayName: extended.displayName,
      extension: extended.extension,
      desktopSupported: false,
      recognized: true,
    };
  }

  return {
    canonical: null,
    raw: trimmed,
    displayName: null,
    extension: null,
    desktopSupported: false,
    recognized: false,
  };
}

/**
 * Returns true if the language is one of the 5 desktop-supported canonical keys.
 * @param {string} canonicalKey
 * @returns {boolean}
 */
export function isDesktopSupportedLanguage(canonicalKey) {
  return Object.prototype.hasOwnProperty.call(DESKTOP_LANGUAGE_EXTENSIONS, canonicalKey);
}
