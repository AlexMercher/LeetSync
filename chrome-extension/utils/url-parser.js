/**
 * @fileoverview Strict LeetCode problem URL parser and builder.
 * Mirrors core/metadata_manager.py URL validation rules.
 */

import { isValidSlug } from "../core/contracts.js";

const ALLOWED_HOSTNAMES = new Set(["leetcode.com", "www.leetcode.com"]);

/**
 * Extracts problem slug and subpage info from a LeetCode problem URL.
 * Rejects non-LeetCode hostnames (including substring spoofs like not-leetcode.com).
 *
 * @param {string} rawUrl
 * @returns {{
 *   valid: boolean,
 *   slug: string | null,
 *   canonicalUrl: string | null,
 *   subpage: string | null,
 *   reason?: string
 * }}
 */
export function parseLeetCodeProblemUrl(rawUrl) {
  if (typeof rawUrl !== "string" || !rawUrl.trim()) {
    return { valid: false, slug: null, canonicalUrl: null, subpage: null, reason: "Empty URL." };
  }

  let parsed;
  try {
    parsed = new URL(rawUrl.trim());
  } catch {
    return { valid: false, slug: null, canonicalUrl: null, subpage: null, reason: "Malformed URL." };
  }

  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return { valid: false, slug: null, canonicalUrl: null, subpage: null, reason: "Unsupported protocol." };
  }

  if (!ALLOWED_HOSTNAMES.has(parsed.hostname.toLowerCase())) {
    return {
      valid: false,
      slug: null,
      canonicalUrl: null,
      subpage: null,
      reason: `Unsupported hostname: ${parsed.hostname}`,
    };
  }

  const segments = parsed.pathname.split("/").filter(Boolean);
  if (segments.length < 2 || segments[0] !== "problems") {
    return {
      valid: false,
      slug: null,
      canonicalUrl: null,
      subpage: null,
      reason: "URL is not a LeetCode problem page.",
    };
  }

  const slug = segments[1].toLowerCase();
  if (!isValidSlug(slug)) {
    return {
      valid: false,
      slug: null,
      canonicalUrl: null,
      subpage: null,
      reason: `Invalid problem slug: ${segments[1]}`,
    };
  }

  const subpage = segments.length >= 3 ? segments[2].toLowerCase() : "description";

  return {
    valid: true,
    slug,
    canonicalUrl: buildCanonicalProblemUrl(slug),
    subpage,
  };
}

/**
 * Builds the canonical LeetCode problem URL for a slug.
 * @param {string} slug
 * @returns {string}
 */
export function buildCanonicalProblemUrl(slug) {
  const clean = typeof slug === "string" ? slug.trim().toLowerCase() : "";
  if (!isValidSlug(clean)) {
    throw new Error(`Invalid slug: ${String(slug)}`);
  }
  return `https://leetcode.com/problems/${clean}/`;
}
