/**
 * @fileoverview Page-context (MAIN world) editor bridge for Mode B — Current Editor Code.
 * Executed on demand via chrome.scripting.executeScript({ world: "MAIN" })
 * so it can access Monaco/CodeMirror instances without exposing extension tokens
 * to the page or scraping truncated virtualized DOM lines.
 */

(() => {
  function extractLanguageFromToolbar() {
    const selectors = [
      'button[id^="headlessui-listbox-button"]',
      '[data-cy="lang-select"]',
      'button[aria-haspopup="listbox"]',
    ];
    for (const sel of selectors) {
      const nodes = document.querySelectorAll(sel);
      for (const node of nodes) {
        const text = (node.textContent || "").trim();
        if (
          text &&
          /^(C\+\+|Python3?|Java|JavaScript|TypeScript|C#|Go|Rust|Kotlin|Swift|Ruby|Scala|PHP|C|Dart|MySQL|PostgreSQL)/i.test(
            text
          )
        ) {
          return text;
        }
      }
    }
    return "";
  }

  function extractFromMonaco() {
    const monaco = window.monaco;
    if (!monaco || !monaco.editor || typeof monaco.editor.getModels !== "function") {
      return null;
    }

    const models = monaco.editor.getModels();
    if (!Array.isArray(models) || models.length === 0) {
      return null;
    }

    // Prefer the model with non-empty content and a programming language ID (not plaintext/json).
    let chosen = models.find((m) => {
      const lang = typeof m.getLanguageId === "function" ? m.getLanguageId() : "";
      const val = typeof m.getValue === "function" ? m.getValue() : "";
      return lang && lang !== "plaintext" && lang !== "json" && val.trim().length > 0;
    });

    if (!chosen) {
      chosen = models[0];
    }

    const sourceCode = typeof chosen.getValue === "function" ? chosen.getValue() : "";
    const monacoLang = typeof chosen.getLanguageId === "function" ? chosen.getLanguageId() : "";

    return {
      editorType: "monaco",
      sourceCode,
      rawLanguage: extractLanguageFromToolbar() || monacoLang,
    };
  }

  function extractFromCodeMirror6() {
    const cmContent = document.querySelector(".cm-content");
    if (!cmContent) {
      return null;
    }
    const view = cmContent.cmView?.view || cmContent.closest(".cm-editor")?.cmView?.view;
    if (view && view.state && view.state.doc) {
      return {
        editorType: "codemirror6",
        sourceCode: view.state.doc.toString(),
        rawLanguage: extractLanguageFromToolbar(),
      };
    }
    return null;
  }

  function extractFromCodeMirror5() {
    const cmEl = document.querySelector(".CodeMirror");
    if (cmEl && cmEl.CodeMirror && typeof cmEl.CodeMirror.getValue === "function") {
      return {
        editorType: "codemirror5",
        sourceCode: cmEl.CodeMirror.getValue(),
        rawLanguage: extractLanguageFromToolbar(),
      };
    }
    return null;
  }

  const result = extractFromMonaco() || extractFromCodeMirror6() || extractFromCodeMirror5();

  if (!result) {
    return {
      success: false,
      errorCode: "EDITOR_NOT_FOUND",
      message:
        "Could not locate an active LeetCode code editor on this page. Ensure the problem editor is visible or switch to Latest Accepted Submission.",
    };
  }

  if (!result.sourceCode || !result.sourceCode.trim()) {
    return {
      success: false,
      errorCode: "EMPTY_EDITOR_CODE",
      message: "The LeetCode editor is currently empty.",
      editorType: result.editorType,
      rawLanguage: result.rawLanguage,
    };
  }

  return {
    success: true,
    editorType: result.editorType,
    sourceCode: result.sourceCode,
    rawLanguage: result.rawLanguage,
  };
})();
