/**
 * @fileoverview Content script for supported LeetCode problem pages.
 * Operates in isolated world; never accesses GitHub tokens or AI credentials,
 * and never triggers automatic syncing on submission.
 */

(() => {
  const ALLOWED_MESSAGE_TYPES = new Set([
    "LEETSYNC_CONTENT_PING",
    "LEETSYNC_CONTENT_EXTRACT_PROBLEM",
  ]);

  function parseSlugFromLocation() {
    const parts = window.location.pathname.split("/").filter(Boolean);
    if (parts.length >= 2 && parts[0] === "problems") {
      const slug = parts[1].toLowerCase();
      if (/^[a-z0-9][a-z0-9-]*$/.test(slug)) {
        return slug;
      }
    }
    return null;
  }

  function extractDomHints() {
    const slug = parseSlugFromLocation();
    const titleEl =
      document.querySelector('[data-cy="question-title"]') ||
      document.querySelector('a[href*="/problems/"]')?.closest("div")?.querySelector("span") ||
      document.querySelector("div.text-title-large");

    const rawTitleText = titleEl ? titleEl.textContent.trim() : "";
    let problemNumber = null;
    let problemTitle = rawTitleText;

    const numberedMatch = rawTitleText.match(/^(\d+)\.\s*(.+)$/);
    if (numberedMatch) {
      problemNumber = Number.parseInt(numberedMatch[1], 10);
      problemTitle = numberedMatch[2].trim();
    }

    let difficulty = "";
    const diffCandidates = document.querySelectorAll("div, span");
    for (const el of diffCandidates) {
      if (el.children.length === 0) {
        const txt = (el.textContent || "").trim();
        if (txt === "Easy" || txt === "Medium" || txt === "Hard") {
          difficulty = txt;
          break;
        }
      }
    }

    const hasEditor = Boolean(
      document.querySelector(".monaco-editor") ||
        document.querySelector(".cm-editor") ||
        document.querySelector(".CodeMirror")
    );

    const isSignedOut = Boolean(
      document.querySelector('a[href*="/accounts/login"]') ||
        document.querySelector('a[href*="/accounts/signup"]')
    );

    return {
      url: window.location.href,
      slug,
      problemNumber,
      problemTitle,
      difficulty,
      hasEditor,
      isSignedOut,
    };
  }

  chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
    if (!sender || sender.id !== chrome.runtime.id) {
      return false;
    }
    if (!message || typeof message.type !== "string" || !ALLOWED_MESSAGE_TYPES.has(message.type)) {
      return false;
    }

    if (message.type === "LEETSYNC_CONTENT_PING") {
      sendResponse({ ok: true, slug: parseSlugFromLocation(), url: window.location.href });
      return false;
    }

    if (message.type === "LEETSYNC_CONTENT_EXTRACT_PROBLEM") {
      sendResponse({ ok: true, domHints: extractDomHints() });
      return false;
    }

    return false;
  });
})();
