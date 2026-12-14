/**
 * @fileoverview Single authority for solution folder/file naming, path validation,
 * and repository-compatible language enforcement (mirrors core/solution_manager.py).
 */

import {
  DESKTOP_LANGUAGE_DISPLAY_NAMES,
  DESKTOP_LANGUAGE_EXTENSIONS,
  generateFolderName,
  generateSolutionFilename,
  isValidProblemNumber,
  isValidSlug,
} from "./contracts.js";
import { isDesktopSupportedLanguage } from "./language-normalizer.js";

/**
 * Validates that a relative repository path is safe and contains no traversal segments.
 * @param {string} relPath
 * @returns {boolean}
 */
export function isSafeRepoPath(relPath) {
  if (typeof relPath !== "string" || !relPath.trim()) {
    return false;
  }
  if (relPath.startsWith("/") || relPath.startsWith("\\") || relPath.includes("\\")) {
    return false;
  }
  const segments = relPath.split("/");
  return segments.every((seg) => seg.length > 0 && seg !== "." && seg !== ".." && !seg.includes(":"));
}

/**
 * Validates problem identity and language for repository synchronization.
 * Blocks extended languages where repositoryCompatible is false.
 *
 * @param {{ problemNumber: number, problemSlug: string, problemTitle: string, language: string, difficulty: string }} info
 * @returns {{ valid: boolean, errorCode?: string, message: string, paths?: { folderName: string, solutionFilename: string, solutionPath: string, readmePath: string } }}
 */
export function validateAndBuildSolutionPaths(info) {
  if (!info || typeof info !== "object") {
    return { valid: false, errorCode: "INVALID_INFO", message: "Problem info is required." };
  }

  if (!isValidProblemNumber(info.problemNumber)) {
    return {
      valid: false,
      errorCode: "INVALID_PROBLEM_NUMBER",
      message: `Invalid problem number: ${String(info.problemNumber)}. Must be a positive integer.`,
    };
  }

  const slug = typeof info.problemSlug === "string" ? info.problemSlug.trim().toLowerCase() : "";
  if (!isValidSlug(slug)) {
    return {
      valid: false,
      errorCode: "INVALID_SLUG",
      message: `Invalid problem slug: ${String(info.problemSlug)}.`,
    };
  }

  if (!isDesktopSupportedLanguage(info.language)) {
    return {
      valid: false,
      errorCode: "UNSUPPORTED_SYNC_LANGUAGE",
      message: `Language '${String(info.language)}' is not supported for repository synchronization. Supported languages: ${Object.keys(DESKTOP_LANGUAGE_EXTENSIONS).join(", ")}.`,
    };
  }

  const folderName = generateFolderName(info.problemNumber, slug);
  const solutionFilename = generateSolutionFilename(info.language);
  const solutionPath = `${folderName}/${solutionFilename}`;
  const readmePath = `${folderName}/README.md`;

  if (!isSafeRepoPath(folderName) || !isSafeRepoPath(solutionPath) || !isSafeRepoPath(readmePath)) {
    return {
      valid: false,
      errorCode: "UNSAFE_PATH",
      message: "Generated solution path failed safety validation.",
    };
  }

  return {
    valid: true,
    message: "Solution paths validated.",
    paths: {
      folderName,
      solutionFilename,
      solutionPath,
      readmePath,
      displayName: DESKTOP_LANGUAGE_DISPLAY_NAMES[info.language],
    },
  };
}
