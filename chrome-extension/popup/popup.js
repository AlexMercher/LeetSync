import { MESSAGE_TYPES } from "../utils/messaging.js";
import { parseLeetCodeProblemUrl } from "../utils/url-parser.js";

const githubStatusEl = document.getElementById("github-status");
const repoStatusEl = document.getElementById("repo-status");
const problemDetectionEl = document.getElementById("problem-detection");
const codeSourceSelect = document.getElementById("code-source-select");
const extractBtn = document.getElementById("btn-extract");
const errorBox = document.getElementById("error-box");
const extractionCard = document.getElementById("extraction-card");

const extTitle = document.getElementById("ext-title");
const extDifficulty = document.getElementById("ext-difficulty");
const extLanguage = document.getElementById("ext-language");
const extSource = document.getElementById("ext-source");
const extStatus = document.getElementById("ext-status");
const extLines = document.getElementById("ext-lines");
const extTargetPath = document.getElementById("ext-target-path");
const extCodePreview = document.getElementById("ext-code-preview");

let activeTabId = null;

function showError(message) {
  errorBox.textContent = message;
  errorBox.classList.remove("hidden");
}

function clearError() {
  errorBox.textContent = "";
  errorBox.classList.add("hidden");
}

function difficultyBadgeClass(diff) {
  if (diff === "Easy") return "badge badge-success";
  if (diff === "Medium") return "badge badge-warning";
  if (diff === "Hard") return "badge badge-error";
  return "badge badge-muted";
}

function renderExtraction(extraction) {
  const { metadata, compatibilityPreview } = extraction;
  extTitle.textContent = `${metadata.problemNumber}. ${metadata.problemTitle}`;
  extDifficulty.textContent = metadata.difficulty;
  extDifficulty.className = difficultyBadgeClass(metadata.difficulty);

  const langNote = extraction.desktopSupportedLanguage ? "" : " (Extended)";
  extLanguage.textContent = `${extraction.languageDisplay || extraction.language}${langNote}`;
  extSource.textContent =
    extraction.codeSource === "accepted_submission" ? "Accepted Submission" : "Current Editor";
  extStatus.textContent =
    extraction.submissionStatus === "Accepted" ? "Accepted" : "Unverified Editor Code";
  extLines.textContent = String(extraction.lineCount);
  extTargetPath.textContent = compatibilityPreview
    ? `${compatibilityPreview.folderName}/${compatibilityPreview.solutionFilename}`
    : extraction.compatibilityWarning || "Not repository-compatible";

  const previewLines = extraction.sourceCode.split("\n").slice(0, 12).join("\n");
  extCodePreview.textContent =
    extraction.lineCount > 12 ? `${previewLines}\n... (${extraction.lineCount - 12} more lines)` : previewLines;

  extractionCard.classList.remove("hidden");
}

async function init() {
  const [statusResp, tabs] = await Promise.all([
    chrome.runtime.sendMessage({ type: MESSAGE_TYPES.GET_STATUS }),
    chrome.tabs.query({ active: true, currentWindow: true }),
  ]);

  if (statusResp?.success && statusResp.status) {
    const { auth, preferences, extractionCache } = statusResp.status;

    if (auth.isConnected && auth.user) {
      githubStatusEl.textContent = `@${auth.user.login}`;
      githubStatusEl.className = "badge badge-success";
    } else {
      githubStatusEl.textContent = "Not connected";
      githubStatusEl.className = "badge badge-warning";
    }

    if (auth.selectedRepo) {
      repoStatusEl.textContent = `${auth.selectedRepo.fullName} (${auth.selectedRepo.selectedBranch})`;
    } else {
      repoStatusEl.textContent = "Not selected";
    }

    if (preferences.codeSource === "editor") {
      codeSourceSelect.value = "editor";
    } else {
      codeSourceSelect.value = "accepted_submission";
    }

    if (extractionCache?.extraction) {
      renderExtraction(extractionCache.extraction);
    }
  }

  const activeTab = tabs?.[0];
  if (activeTab && activeTab.url) {
    activeTabId = activeTab.id;
    const parsed = parseLeetCodeProblemUrl(activeTab.url);
    if (parsed.valid) {
      problemDetectionEl.textContent = parsed.slug;
      extractBtn.disabled = false;
    } else {
      problemDetectionEl.textContent = "Not a LeetCode problem";
      extractBtn.disabled = true;
    }
  } else {
    problemDetectionEl.textContent = "No active tab";
    extractBtn.disabled = true;
  }
}

extractBtn.addEventListener("click", async () => {
  clearError();
  extractBtn.disabled = true;
  extractBtn.textContent = "Extracting...";

  try {
    const resp = await chrome.runtime.sendMessage({
      type: MESSAGE_TYPES.EXTRACT_ACTIVE_PROBLEM,
      payload: {
        tabId: activeTabId,
        codeSource: codeSourceSelect.value,
      },
    });

    if (!resp?.success) {
      showError(resp?.message || "Extraction failed.");
      if (resp?.metadata) {
        extTitle.textContent = `${resp.metadata.problemNumber}. ${resp.metadata.problemTitle}`;
        extDifficulty.textContent = resp.metadata.difficulty;
        extDifficulty.className = difficultyBadgeClass(resp.metadata.difficulty);
      }
      return;
    }

    renderExtraction(resp.extraction);
  } catch (err) {
    showError(`Unexpected error: ${err.message}`);
  } finally {
    extractBtn.disabled = false;
    extractBtn.textContent = "Test Extraction";
  }
});

document.getElementById("btn-options").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: MESSAGE_TYPES.OPEN_OPTIONS });
});

document.getElementById("btn-onboarding").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: MESSAGE_TYPES.OPEN_ONBOARDING });
});

init();
