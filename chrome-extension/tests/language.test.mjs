import test from "node:test";
import assert from "node:assert/strict";
import { normalizeLanguage, isDesktopSupportedLanguage } from "../core/language-normalizer.js";
import { generateFolderName, generateSolutionFilename, buildCommitMessage } from "../core/contracts.js";

test("normalizeLanguage maps LeetCode variants to desktop canonical keys", () => {
  assert.equal(normalizeLanguage("python3").canonical, "python");
  assert.equal(normalizeLanguage("Python3").desktopSupported, true);
  assert.equal(normalizeLanguage("C++").canonical, "cpp");
  assert.equal(normalizeLanguage("C#").canonical, "csharp");
  assert.equal(normalizeLanguage("java").canonical, "java");
  assert.equal(normalizeLanguage("JavaScript").canonical, "javascript");

  const ts = normalizeLanguage("TypeScript");
  assert.equal(ts.recognized, true);
  assert.equal(ts.canonical, "typescript");
  assert.equal(ts.desktopSupported, false);

  const unknown = normalizeLanguage("Brainfuck");
  assert.equal(unknown.recognized, false);
  assert.equal(unknown.canonical, null);
});

test("Desktop contracts for folder, filename, and commit message match", () => {
  assert.equal(generateFolderName(1, "two-sum"), "0001-two-sum");
  assert.equal(generateFolderName(3014, "minimum-number-of-pushes-to-type-word-i"), "3014-minimum-number-of-pushes-to-type-word-i");
  assert.equal(generateSolutionFilename("python"), "solution.py");
  assert.equal(generateSolutionFilename("cpp"), "solution.cpp");
  assert.equal(buildCommitMessage(1, "Two Sum"), "LeetCode 1: Two Sum");
  assert.equal(isDesktopSupportedLanguage("python"), true);
  assert.equal(isDesktopSupportedLanguage("typescript"), false);
});
