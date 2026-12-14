/**
 * @fileoverview BYOK AI explanation generation coordinator (Phase 19).
 *
 * - AI is disabled by default; never runs without explicit configuration & user action.
 * - Never sends GitHub tokens, LeetCode cookies, or API credentials inside prompts.
 * - Normalizes provider output into { approach, timeComplexity, spaceComplexity, notes }.
 * - Never fabricates an explanation on failure.
 */

import { OPENAI_PROVIDER } from "./providers/openai.js";
import { ANTHROPIC_PROVIDER } from "./providers/anthropic.js";
import { GEMINI_PROVIDER } from "./providers/gemini.js";

export const AI_PROVIDERS = Object.freeze({
  openai: OPENAI_PROVIDER,
  anthropic: ANTHROPIC_PROVIDER,
  gemini: GEMINI_PROVIDER,
});

const DEFAULT_TIMEOUT_MS = 25000;
const MAX_FIELD_LEN = 8000;

export function listAiProviders() {
  return Object.values(AI_PROVIDERS).map((p) => ({
    id: p.id,
    displayName: p.displayName,
    defaultModel: p.defaultModel,
    models: [...p.models],
    originPermission: p.originPermission,
  }));
}

export function validateAiConfiguration(config) {
  if (!config || !config.enabled) {
    return { valid: true, enabled: false, message: "AI explanation generation is disabled." };
  }
  const provider = AI_PROVIDERS[String(config.provider || "").toLowerCase()];
  if (!provider) {
    return { valid: false, enabled: true, message: "Select a valid AI provider." };
  }
  if (!config.model || !String(config.model).trim()) {
    return { valid: false, enabled: true, message: "Select or enter a model name." };
  }
  if (!config.apiKey || !String(config.apiKey).trim()) {
    return { valid: false, enabled: true, message: "BYOK API key is required when AI is enabled." };
  }
  return { valid: true, enabled: true, provider: provider.id, model: String(config.model).trim() };
}

/**
 * Builds the privacy-scoped prompt containing ONLY problem title, permitted description,
 * language, verification status, and the user's actual code.
 */
export function buildExplanationPrompts(input) {
  const systemPrompt = [
    "You are a concise software engineering assistant.",
    "Analyze ONLY the user's submitted solution code below. Do not invent an unrelated optimal solution.",
    "Respond strictly with a JSON object having these four string keys:",
    '{"approach": "...", "timeComplexity": "...", "spaceComplexity": "...", "notes": "..."}',
  ].join(" ");

  const desc = input.isPaidOnly
    ? "(Premium problem — description omitted; analyze based on title and code.)"
    : (input.problemStatement || "(Description unavailable)");

  const userPrompt = [
    `Problem: ${input.problemNumber}. ${input.problemTitle} (${input.difficulty})`,
    `Language: ${input.languageDisplay || input.language}`,
    `Verification Status: ${input.codeSource === "accepted_submission" ? "Accepted Submission" : "Unverified Editor Code"}`,
    `Description:\n${desc.slice(0, 3000)}`,
    `User Solution Code:\n\`\`\`${input.language}\n${String(input.sourceCode || "").slice(0, 12000)}\n\`\`\``,
  ].join("\n\n");

  return { systemPrompt, userPrompt };
}

/**
 * Parses and normalizes untrusted AI text into { approach, timeComplexity, spaceComplexity, notes }.
 * @param {string} rawText
 */
export function normalizeAiExplanationResponse(rawText) {
  if (typeof rawText !== "string" || !rawText.trim()) {
    return { success: false, errorCode: "MALFORMED_RESPONSE", message: "AI provider returned an empty response." };
  }

  let cleaned = rawText.trim();
  const fenceMatch = cleaned.match(/```(?:json)?\s*([\s\S]*?)```/i);
  if (fenceMatch) {
    cleaned = fenceMatch[1].trim();
  }

  let parsed;
  try {
    parsed = JSON.parse(cleaned);
  } catch {
    return {
      success: false,
      errorCode: "MALFORMED_RESPONSE",
      message: "AI provider response was not valid JSON.",
    };
  }

  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return {
      success: false,
      errorCode: "MALFORMED_RESPONSE",
      message: "AI provider response must be a JSON object.",
    };
  }

  const normalizeField = (val) =>
    typeof val === "string" ? val.trim().slice(0, MAX_FIELD_LEN) : "";

  const explanation = {
    approach: normalizeField(parsed.approach),
    timeComplexity: normalizeField(parsed.timeComplexity),
    spaceComplexity: normalizeField(parsed.spaceComplexity),
    notes: normalizeField(parsed.notes),
  };

  if (!explanation.approach) {
    return {
      success: false,
      errorCode: "MALFORMED_RESPONSE",
      message: "AI response omitted the required 'approach' field.",
    };
  }

  return { success: true, explanation };
}

/**
 * Generates an explanation using the configured BYOK provider.
 * @param {{
 *   providerId: string,
 *   model: string,
 *   apiKey: string,
 *   input: object,
 *   fetchImpl?: typeof fetch,
 *   timeoutMs?: number
 * }} params
 */
export async function generateAiExplanation({
  providerId,
  model,
  apiKey,
  input,
  fetchImpl = null,
  timeoutMs = DEFAULT_TIMEOUT_MS,
}) {
  const provider = AI_PROVIDERS[String(providerId || "").toLowerCase()];
  if (!provider) {
    return { success: false, errorCode: "INVALID_PROVIDER", message: `Unsupported AI provider: ${providerId}` };
  }

  if (!apiKey || !String(apiKey).trim()) {
    return { success: false, errorCode: "MISSING_API_KEY", message: "No BYOK API key configured." };
  }

  const fetcher = fetchImpl || globalThis.fetch.bind(globalThis);
  const { systemPrompt, userPrompt } = buildExplanationPrompts(input);
  const { url, init } = provider.buildRequest({
    apiKey: apiKey.trim(),
    model: model || provider.defaultModel,
    systemPrompt,
    userPrompt,
  });

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetcher(url, { ...init, signal: controller.signal });

    if (response.status === 401 || response.status === 403) {
      return {
        success: false,
        errorCode: "INVALID_API_KEY",
        message: `${provider.displayName} rejected your API key (HTTP ${response.status}). Check your key in Settings.`,
      };
    }

    if (response.status === 429) {
      return {
        success: false,
        errorCode: "RATE_LIMITED",
        message: `${provider.displayName} rate limit reached (HTTP 429). Wait a moment or enter your explanation manually.`,
      };
    }

    if (response.status === 400 || response.status === 404) {
      const errData = await response.json().catch(() => ({}));
      return {
        success: false,
        errorCode: "INVALID_MODEL_OR_REQUEST",
        message: errData?.error?.message || `${provider.displayName} rejected the model/request (HTTP ${response.status}).`,
      };
    }

    if (response.status >= 500) {
      return {
        success: false,
        errorCode: "PROVIDER_OUTAGE",
        message: `${provider.displayName} service unavailable (HTTP ${response.status}). Enter your explanation manually or retry.`,
      };
    }

    if (!response.ok) {
      return {
        success: false,
        errorCode: "PROVIDER_ERROR",
        message: `${provider.displayName} returned HTTP ${response.status}.`,
      };
    }

    const data = await response.json();
    const rawText = provider.extractText(data);
    return normalizeAiExplanationResponse(rawText);
  } catch (err) {
    if (err?.name === "AbortError") {
      return {
        success: false,
        errorCode: "TIMEOUT",
        message: `${provider.displayName} request timed out. Retry or enter your explanation manually.`,
      };
    }
    return {
      success: false,
      errorCode: "NETWORK_ERROR",
      message: `Network error calling ${provider.displayName}: ${err.message}`,
    };
  } finally {
    clearTimeout(timer);
  }
}
