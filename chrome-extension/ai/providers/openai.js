export const OPENAI_PROVIDER = Object.freeze({
  id: "openai",
  displayName: "OpenAI (Experimental — BYOK)",
  defaultModel: "gpt-4o-mini",
  models: ["gpt-4o-mini", "gpt-4o", "o3-mini"],
  originPermission: "https://api.openai.com/*",
  endpoint: "https://api.openai.com/v1/chat/completions",
  buildRequest({ apiKey, model, systemPrompt, userPrompt }) {
    return {
      url: this.endpoint,
      init: {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${apiKey}`,
        },
        body: JSON.stringify({
          model: model || this.defaultModel,
          temperature: 0.2,
          response_format: { type: "json_object" },
          messages: [
            { role: "system", content: systemPrompt },
            { role: "user", content: userPrompt },
          ],
        }),
      },
    };
  },
  extractText(data) {
    return data?.choices?.[0]?.message?.content || "";
  },
});
