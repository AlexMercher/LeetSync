/**
 * @fileoverview Deterministic .leetsync-state.json manager matching core/state_manager.py.
 *
 * Serialization rules:
 *   - Schema version 1
 *   - UTF-8, LF line endings, trailing newline
 *   - indent = 2, recursively sorted keys
 *   - Never silently resets invalid JSON or unsupported schema versions
 *   - Preserves unknown top-level / problem-entry fields
 */

import { STATE_SCHEMA_VERSION, isValidStateSchema } from "./contracts.js";

export function utcNowIso() {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

function rstrip(str) {
  return String(str ?? "").replace(/[ \t\r\n]+$/, "");
}

function sortKeysDeep(value) {
  if (Array.isArray(value)) {
    return value.map(sortKeysDeep);
  }
  if (value && typeof value === "object") {
    const out = {};
    for (const key of Object.keys(value).sort()) {
      out[key] = sortKeysDeep(value[key]);
    }
    return out;
  }
  return value;
}

/**
 * Returns a valid empty RepositoryState (schema_version = 1).
 */
export function emptyState() {
  return {
    schema_version: STATE_SCHEMA_VERSION,
    total_solved: 0,
    easy_count: 0,
    medium_count: 0,
    hard_count: 0,
    language_counts: {},
    problems: {},
    last_synced: "",
    pending_push: false,
    pending_commit_hash: "",
    pending_since: "",
  };
}

/**
 * Parses and validates raw .leetsync-state.json text.
 * Never silently resets invalid JSON or unsupported schema versions.
 *
 * @param {string} rawText
 * @returns {{ success: boolean, state?: object, errorCode?: string, message: string }}
 */
export function parseState(rawText) {
  let data;
  try {
    data = JSON.parse(rawText);
  } catch (err) {
    return {
      success: false,
      errorCode: "STATE_PARSE_ERROR",
      message: `Invalid .leetsync-state.json: ${err.message}`,
    };
  }

  if (!data || typeof data !== "object" || Array.isArray(data)) {
    return {
      success: false,
      errorCode: "STATE_INVALID_SHAPE",
      message: ".leetsync-state.json root must be a JSON object.",
    };
  }

  if (!isValidStateSchema(data)) {
    return {
      success: false,
      errorCode: "UNSUPPORTED_SCHEMA_VERSION",
      message: `Unsupported .leetsync-state.json schema_version: ${String(data.schema_version)}. Expected ${STATE_SCHEMA_VERSION}.`,
    };
  }

  const problems = {};
  const rawProblems = data.problems && typeof data.problems === "object" ? data.problems : {};
  for (const [key, p] of Object.entries(rawProblems)) {
    if (!p || typeof p !== "object") {
      return {
        success: false,
        errorCode: "STATE_INVALID_PROBLEM",
        message: `Invalid problem entry '${key}' in .leetsync-state.json.`,
      };
    }
    const num = Number(p.problem_number);
    if (!Number.isInteger(num) || num <= 0 || !p.problem_slug || !p.problem_title || !p.folder_name) {
      return {
        success: false,
        errorCode: "STATE_INVALID_PROBLEM",
        message: `Incomplete problem entry '${key}' in .leetsync-state.json.`,
      };
    }
    problems[String(num)] = {
      ...p,
      problem_number: num,
      languages: Array.isArray(p.languages) ? [...new Set(p.languages)].sort() : [],
      last_synced: p.last_synced || "",
      notes: typeof p.notes === "string" ? p.notes : "",
    };
  }

  const languageCounts = {};
  const rawLc = data.language_counts && typeof data.language_counts === "object" ? data.language_counts : {};
  for (const [lang, count] of Object.entries(rawLc)) {
    languageCounts[lang] = Number(count) || 0;
  }

  return {
    success: true,
    message: "State loaded.",
    state: {
      ...data,
      schema_version: STATE_SCHEMA_VERSION,
      total_solved: Number(data.total_solved) || 0,
      easy_count: Number(data.easy_count) || 0,
      medium_count: Number(data.medium_count) || 0,
      hard_count: Number(data.hard_count) || 0,
      last_synced: data.last_synced || "",
      pending_push: Boolean(data.pending_push),
      pending_commit_hash: data.pending_commit_hash || "",
      pending_since: data.pending_since || "",
      language_counts: languageCounts,
      problems,
    },
  };
}

/**
 * Serializes RepositoryState identically to Python's json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n".
 * @param {object} state
 * @returns {string}
 */
export function serializeState(state) {
  const sorted = sortKeysDeep(state);
  return `${JSON.stringify(sorted, null, 2)}\n`;
}

/**
 * Determines deduplication case: "A" (new problem), "B" (same problem & language), "C" (same problem, new language).
 * @param {number} problemNumber
 * @param {string} language
 * @param {object} state
 * @returns {"A" | "B" | "C"}
 */
export function detectSyncCase(problemNumber, language, state) {
  const existing = state?.problems?.[String(problemNumber)];
  if (!existing) {
    return "A";
  }
  if (Array.isArray(existing.languages) && existing.languages.includes(language)) {
    return "B";
  }
  return "C";
}

/**
 * Case A: brand new problem. Increments total_solved, difficulty count, and language_counts[lang].
 */
export function applySyncCaseA(entry, state, syncedAt = utcNowIso()) {
  const next = structuredClone(state);
  const lang = entry.languages[0];
  next.language_counts[lang] = (next.language_counts[lang] || 0) + 1;

  if (entry.difficulty === "Easy") next.easy_count += 1;
  else if (entry.difficulty === "Medium") next.medium_count += 1;
  else if (entry.difficulty === "Hard") next.hard_count += 1;

  next.total_solved += 1;
  next.last_synced = syncedAt;
  next.problems[String(entry.problem_number)] = {
    ...entry,
    languages: [...new Set(entry.languages)].sort(),
    last_synced: syncedAt,
    notes: entry.notes || "",
  };
  return next;
}

/**
 * Case B: same problem, same language. Updates last_synced and notes only; zero counter changes.
 */
export function applySyncCaseB(problemNumber, language, notes, state, syncedAt = utcNowIso()) {
  const next = structuredClone(state);
  const key = String(problemNumber);
  const existing = next.problems[key];
  if (!existing) {
    throw new Error(`Cannot apply Case B: problem #${problemNumber} missing from state.`);
  }
  next.problems[key] = {
    ...existing,
    last_synced: syncedAt,
    notes: typeof notes === "string" ? notes : existing.notes,
  };
  next.last_synced = syncedAt;
  return next;
}

/**
 * Case C: same problem, new language. Increments language_counts[newLanguage] only; total_solved & difficulty unchanged.
 */
export function applySyncCaseC(problemNumber, newLanguage, state, syncedAt = utcNowIso(), notes = undefined) {
  const next = structuredClone(state);
  const key = String(problemNumber);
  const existing = next.problems[key];
  if (!existing) {
    throw new Error(`Cannot apply Case C: problem #${problemNumber} missing from state.`);
  }
  next.language_counts[newLanguage] = (next.language_counts[newLanguage] || 0) + 1;
  next.problems[key] = {
    ...existing,
    languages: [...new Set([...existing.languages, newLanguage])].sort(),
    last_synced: syncedAt,
    notes: typeof notes === "string" ? notes : existing.notes,
  };
  next.last_synced = syncedAt;
  return next;
}

/**
 * Checks whether incoming solution content and notes are identical to existing disk/state content (Case B no-op).
 */
export function isNoopUpdate({ problemNumber, language, incomingCode, notes, state, existingDiskCode }) {
  const existing = state?.problems?.[String(problemNumber)];
  if (!existing) return false;
  if (!Array.isArray(existing.languages) || !existing.languages.includes(language)) return false;
  if (typeof existingDiskCode !== "string") return false;

  const existingNotes = (existing.notes || "").trim();
  const incomingNotes = (notes || "").trim();
  if (existingNotes !== incomingNotes) return false;

  const diskNorm = rstrip(existingDiskCode.replace(/\r\n/g, "\n"));
  const editNorm = rstrip(incomingCode.replace(/\r\n/g, "\n"));
  return diskNorm === editNorm;
}

/**
 * Computes N most-recently-synced problems (never stored separately).
 */
export function recentProblems(state, n = 5) {
  const list = Object.values(state?.problems || {});
  return list
    .sort((a, b) => String(b.last_synced || "").localeCompare(String(a.last_synced || "")))
    .slice(0, n);
}
