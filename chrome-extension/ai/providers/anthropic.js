export const ANTHROPIC_PROVIDER = Object.freeze({
  id: "anthropic",
  displayName: "Anthropic (Experimental — BYOK)",
  defaultModel: "claude-3-5-sonnet-latest",
  models: ["claude-3-5-sonnet-latest", "claude-3-5-haiku-latest"],
  originPermission: "https://api.anthropic.com/*",
  endpoint: "https://api.anthropic.com/v1/messages",
  buildRequest({ apiKey, model, systemPrompt, userPrompt }) {
    return {
      url: this.endpoint,
      init: {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-api-key": apiKey,
          "anthropic-version": "2023-06-01",
          "anthropic-dangerous-direct-browser-access": "true",
        },
        body: JSON.stringify({
          model: model || this.defaultModel,
          max_tokens: 1024,
          system: systemPrompt,
          messages: [{ role: "user", content: userPrompt }],
        }),
      },
    };
  },
  extractText(data) {
    const block = Array.isArray(data?.content) ? data.content.find((c) => c.type === "text") : null;
    return block?.text || "";
  },
});
