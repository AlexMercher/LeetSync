import test from "node:test";
import assert from "node:assert/strict";
import {
  validateAiConfiguration,
  buildExplanationPrompts,
  normalizeAiExplanationResponse,
  generateAiExplanation,
} from "../ai/provider.js";

test("AI configuration is disabled by default and prompts exclude credentials", () => {
  const disabled = validateAiConfiguration({ enabled: false });
  assert.equal(disabled.enabled, false);

  const missingKey = validateAiConfiguration({ enabled: true, provider: "openai", model: "gpt-4o-mini", apiKey: "" });
  assert.equal(missingKey.valid, false);

  const { userPrompt } = buildExplanationPrompts({
    problemNumber: 1,
    problemTitle: "Two Sum",
    difficulty: "Easy",
    isPaidOnly: false,
    problemStatement: "Find indices.",
    language: "python",
    languageDisplay: "Python",
    codeSource: "accepted_submission",
    sourceCode: "def twoSum(): pass",
  });
  assert.match(userPrompt, /Two Sum/);
  assert.doesNotMatch(userPrompt, /gho_|sk-/);
});

test("normalizeAiExplanationResponse validates structured JSON and rejects malformed output", () => {
  const ok = normalizeAiExplanationResponse(
    '```json\n{"approach":"Use hash map","timeComplexity":"O(n)","spaceComplexity":"O(n)","notes":"Edge case"}\n```'
  );
  assert.equal(ok.success, true);
  assert.equal(ok.explanation.approach, "Use hash map");

  assert.equal(normalizeAiExplanationResponse("not json").errorCode, "MALFORMED_RESPONSE");
  assert.equal(normalizeAiExplanationResponse('{"timeComplexity":"O(n)"}').errorCode, "MALFORMED_RESPONSE");
});

test("generateAiExplanation handles 401, 429, timeout, and success across providers", async () => {
  const baseInput = {
    problemNumber: 1,
    problemTitle: "Two Sum",
    difficulty: "Easy",
    language: "python",
    codeSource: "accepted_submission",
    sourceCode: "class Solution: pass",
  };

  const unauth = await generateAiExplanation({
    providerId: "openai",
    model: "gpt-4o-mini",
    apiKey: "bad",
    input: baseInput,
    fetchImpl: async () => ({ ok: false, status: 401, json: async () => ({}) }),
  });
  assert.equal(unauth.errorCode, "INVALID_API_KEY");

  const rateLimited = await generateAiExplanation({
    providerId: "anthropic",
    model: "claude-3-5-sonnet-latest",
    apiKey: "k",
    input: baseInput,
    fetchImpl: async () => ({ ok: false, status: 429, json: async () => ({}) }),
  });
  assert.equal(rateLimited.errorCode, "RATE_LIMITED");

  const timedOut = await generateAiExplanation({
    providerId: "gemini",
    model: "gemini-2.5-flash",
    apiKey: "k",
    input: baseInput,
    timeoutMs: 10,
    fetchImpl: (_url, init) =>
      new Promise((_resolve, reject) => {
        init.signal.addEventListener("abort", () => {
          const err = new Error("Aborted");
          err.name = "AbortError";
          reject(err);
        });
      }),
  });
  assert.equal(timedOut.errorCode, "TIMEOUT");

  const okGemini = await generateAiExplanation({
    providerId: "gemini",
    model: "gemini-2.5-flash",
    apiKey: "k",
    input: baseInput,
    fetchImpl: async () => ({
      ok: true,
      status: 200,
      json: async () => ({
        candidates: [
          {
            content: {
              parts: [
                {
                  text: JSON.stringify({
                    approach: "Hash map lookup",
                    timeComplexity: "O(n)",
                    spaceComplexity: "O(n)",
                    notes: "",
                  }),
                },
              ],
            },
          },
        ],
      }),
    }),
  });
  assert.equal(okGemini.success, true);
  assert.equal(okGemini.explanation.approach, "Hash map lookup");
});
