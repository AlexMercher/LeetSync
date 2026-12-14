/**
 * @fileoverview LeetCode problem metadata fetching, HTML-to-text sanitization,
 * and normalization into the desktop-compatible ProblemMetadata contract.
 */

import { isValidProblemNumber, isValidSlug, VALID_DIFFICULTIES } from "./contracts.js";
import { buildCanonicalProblemUrl, parseLeetCodeProblemUrl } from "../utils/url-parser.js";

const LEETCODE_GRAPHQL_URL = "https://leetcode.com/graphql";

const QUESTION_DETAIL_QUERY = `
query getQuestionDetail($titleSlug: String!) {
  question(titleSlug: $titleSlug) {
    questionFrontendId
    title
    titleSlug
    difficulty
    isPaidOnly
    content
    exampleTestcases
    topicTags {
      name
      slug
    }
  }
}
`;

/**
 * Strips HTML tags and decodes common HTML entities without requiring DOM APIs.
 * Used for extracting permitted problem statement summaries, examples, and constraints.
 * @param {string} html
 * @returns {string}
 */
export function htmlToPlainText(html) {
  if (typeof html !== "string" || !html.trim()) {
    return "";
  }
  return html
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<\/\s*(p|div|li|pre|h[1-6]|tr)\s*>/gi, "\n")
    .replace(/<li[^>]*>/gi, "• ")
    .replace(/<[^>]+>/g, "")
    .replace(/&nbsp;/g, " ")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/\r\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/**
 * Extracts examples and constraints sections from plain-text problem content.
 * @param {string} plainText
 * @returns {{ statement: string, examples: string[], constraints: string[] }}
 */
export function parseProblemSections(plainText) {
  if (!plainText) {
    return { statement: "", examples: [], constraints: [] };
  }

  const exampleIdx = plainText.search(/\bExample\s+1\s*:/i);
  const constraintsIdx = plainText.search(/\bConstraints\s*:/i);

  const statementEnd =
    exampleIdx !== -1 ? exampleIdx : constraintsIdx !== -1 ? constraintsIdx : plainText.length;
  const statement = plainText.slice(0, statementEnd).trim();

  const examples = [];
  if (exampleIdx !== -1) {
    const examplesEnd = constraintsIdx !== -1 && constraintsIdx > exampleIdx ? constraintsIdx : plainText.length;
    const examplesBlock = plainText.slice(exampleIdx, examplesEnd).trim();
    const parts = examplesBlock.split(/(?=Example\s+\d+\s*:)/i).map((s) => s.trim()).filter(Boolean);
    examples.push(...parts);
  }

  const constraints = [];
  if (constraintsIdx !== -1) {
    const constraintsBlock = plainText.slice(constraintsIdx).replace(/^Constraints\s*:/i, "").trim();
    const lines = constraintsBlock
      .split("\n")
      .map((l) => l.replace(/^[•\-*]\s*/, "").trim())
      .filter(Boolean);
    constraints.push(...lines);
  }

  return { statement, examples, constraints };
}

/**
 * Validates and normalizes raw question data (from GraphQL or DOM fallback)
 * into a standardized ProblemMetadata object.
 *
 * @param {Record<string, unknown>} raw
 * @returns {{ success: boolean, metadata?: object, errorCode?: string, message: string }}
 */
export function normalizeProblemMetadata(raw) {
  if (!raw || typeof raw !== "object") {
    return { success: false, errorCode: "INVALID_METADATA", message: "Missing problem metadata." };
  }

  const problemNumber = Number.parseInt(String(raw.questionFrontendId ?? raw.problemNumber ?? ""), 10);
  if (!isValidProblemNumber(problemNumber)) {
    return {
      success: false,
      errorCode: "INVALID_PROBLEM_NUMBER",
      message: `Invalid problem number: ${String(raw.questionFrontendId ?? raw.problemNumber)}`,
    };
  }

  const slug = String(raw.titleSlug ?? raw.problemSlug ?? "").trim().toLowerCase();
  if (!isValidSlug(slug)) {
    return {
      success: false,
      errorCode: "INVALID_SLUG",
      message: `Invalid problem slug: ${String(raw.titleSlug ?? raw.problemSlug)}`,
    };
  }

  const title = String(raw.title ?? raw.problemTitle ?? "").trim();
  if (!title) {
    return {
      success: false,
      errorCode: "MISSING_TITLE",
      message: "Problem title is empty.",
    };
  }

  const difficulty = String(raw.difficulty ?? "").trim();
  if (!VALID_DIFFICULTIES.includes(difficulty)) {
    return {
      success: false,
      errorCode: "INVALID_DIFFICULTY",
      message: `Unexpected difficulty: ${difficulty || "(empty)"}`,
    };
  }

  const isPaidOnly = Boolean(raw.isPaidOnly);
  const plainText = isPaidOnly ? "" : htmlToPlainText(String(raw.content || ""));
  const sections = isPaidOnly
    ? { statement: "", examples: [], constraints: [] }
    : parseProblemSections(plainText);

  return {
    success: true,
    message: "Metadata normalized.",
    metadata: {
      problemNumber,
      problemSlug: slug,
      problemTitle: title,
      difficulty,
      url: buildCanonicalProblemUrl(slug),
      isPaidOnly,
      problemStatement: sections.statement,
      examples: sections.examples,
      constraints: sections.constraints,
      topicTags: Array.isArray(raw.topicTags) ? raw.topicTags.map((t) => t.name || t).filter(Boolean) : [],
    },
  };
}

export class MetadataManager {
  /**
   * @param {typeof fetch} [fetchImpl]
   */
  constructor(fetchImpl = null) {
    this._fetch = fetchImpl || globalThis.fetch.bind(globalThis);
  }

  /**
   * Fetches problem metadata by LeetCode URL or slug via GraphQL.
   * @param {string} urlOrSlug
   */
  async fetchByUrlOrSlug(urlOrSlug) {
    let slug = "";
    if (typeof urlOrSlug === "string" && urlOrSlug.startsWith("http")) {
      const parsed = parseLeetCodeProblemUrl(urlOrSlug);
      if (!parsed.valid) {
        return { success: false, errorCode: "INVALID_URL", message: parsed.reason || "Invalid LeetCode URL." };
      }
      slug = parsed.slug;
    } else {
      slug = String(urlOrSlug || "").trim().toLowerCase();
      if (!isValidSlug(slug)) {
        return { success: false, errorCode: "INVALID_SLUG", message: "Invalid problem slug." };
      }
    }

    try {
      const response = await this._fetch(LEETCODE_GRAPHQL_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({
          query: QUESTION_DETAIL_QUERY,
          variables: { titleSlug: slug },
        }),
      });

      if (!response.ok) {
        return {
          success: false,
          errorCode: "GRAPHQL_HTTP_ERROR",
          message: `LeetCode GraphQL returned HTTP ${response.status}.`,
        };
      }

      const payload = await response.json();
      if (Array.isArray(payload.errors) && payload.errors.length > 0) {
        return {
          success: false,
          errorCode: "GRAPHQL_ERROR",
          message: payload.errors[0].message || "LeetCode GraphQL error.",
        };
      }

      const question = payload?.data?.question;
      if (!question) {
        return {
          success: false,
          errorCode: "QUESTION_NOT_FOUND",
          message: `Problem '${slug}' was not found on LeetCode.`,
        };
      }

      return normalizeProblemMetadata(question);
    } catch (err) {
      return {
        success: false,
        errorCode: "NETWORK_ERROR",
        message: `Failed to reach LeetCode: ${err.message}`,
      };
    }
  }
}
