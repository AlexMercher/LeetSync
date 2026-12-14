export const GEMINI_PROVIDER = Object.freeze({
  id: "gemini",
  displayName: "Google Gemini (Experimental — BYOK)",
  defaultModel: "gemini-2.5-flash",
  models: ["gemini-2.5-flash", "gemini-2.5-pro"],
  originPermission: "https://generativelanguage.googleapis.com/*",
  buildRequest({ apiKey, model, systemPrompt, userPrompt }) {
    const chosenModel = encodeURIComponent(model || this.defaultModel);
    return {
      url: `https://generativelanguage.googleapis.com/v1beta/models/${chosenModel}:generateContent?key=${encodeURIComponent(apiKey)}`,
      init: {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          systemInstruction: { parts: [{ text: systemPrompt }] },
          contents: [{ role: "user", parts: [{ text: userPrompt }] }],
          generationConfig: {
            temperature: 0.2,
            responseMimeType: "application/json",
          },
        }),
      },
    };
  },
  extractText(data) {
    return data?.candidates?.[0]?.content?.parts?.[0]?.text || "";
  },
});
