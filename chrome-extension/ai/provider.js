/**
 * @fileoverview Extensible BYOK AI provider registry (Phase 18 configuration only).
 * AI is disabled by default. Actual explanation generation belongs to Phase 19.
 * Phase 18 never sends user code or question data to an AI provider.
 */

import { OPENAI_PROVIDER } from "./providers/openai.js";
import { ANTHROPIC_PROVIDER } from "./providers/anthropic.js";
import { GEMINI_PROVIDER } from "./providers/gemini.js";

export const AI_PROVIDERS = Object.freeze({
  openai: OPENAI_PROVIDER,
  anthropic: ANTHROPIC_PROVIDER,
  gemini: GEMINI_PROVIDER,
});

/**
 * Returns provider metadata for UI rendering.
 */
export function listAiProviders() {
  return Object.values(AI_PROVIDERS).map((p) => ({
    id: p.id,
    displayName: p.displayName,
    defaultModel: p.defaultModel,
    models: [...p.models],
    originPermission: p.originPermission,
  }));
}

/**
 * Validates AI provider and model configuration without making network requests.
 * @param {{ enabled: boolean, provider: string, model: string, apiKey?: string }} config
 */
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
    return {
      valid: false,
      enabled: true,
      message: "BYOK API key is required when AI is enabled.",
    };
  }

  return { valid: true, enabled: true, provider: provider.id, model: String(config.model).trim() };
}
