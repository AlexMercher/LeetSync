import { MESSAGE_TYPES } from "../utils/messaging.js";
import { parseLeetCodeProblemUrl } from "../utils/url-parser.js";
import { shouldAutoStartSync } from "../core/sync-manager.js";

const githubStatusEl = document.getElementById("github-status");
const repoStatusEl = document.getElementById("repo-status");
const syncStageEl = document.getElementById("sync-stage");
const problemDetectionEl = document.getElementById("problem-detection");
const codeSourceSelect = document.getElementById("code-source-select");
const syncBtn = document.getElementById("btn-sync");
const errorBox = document.getElementById("error-box");

const repoInitCard = document.getElementById("repo-init-card");
const stateInitCard = document.getElementById("state-init-card");
const legacyRecoveryCard = document.getElementById("legacy-recovery-card");
const legacyRecoveryPreview = document.getElementById("legacy-recovery-preview");
const analyzeRecoveryBtn = document.getElementById("btn-analyze-recovery");
const approveRecoveryBtn = document.getElementById("btn-approve-recovery");
const overwriteCard = document.getElementById("overwrite-card");
const overwriteSummary = document.getElementById("overwrite-summary");
const explanationCard = document.getElementById("explanation-card");
const expHeading = document.getElementById("exp-heading");
const expApproach = document.getElementById("exp-approach");
const expTime = document.getElementById("exp-time");
const expSpace = document.getElementById("exp-space");
const expNotes = document.getElementById("exp-notes");
const retryAiBtn = document.getElementById("btn-retry-ai");
const syncSuccessCard = document.getElementById("sync-success-card");
const syncCommitSha = document.getElementById("sync-commit-sha");
const syncSuccessMsg = document.getElementById("sync-success-msg");
const syncSolutionLink = document.getElementById("sync-solution-link");
const syncReadmeLink = document.getElementById("sync-readme-link");
const syncCommitLink = document.getElementById("sync-commit-link");
const overwriteExistingCode = document.getElementById("overwrite-existing-code");
const overwriteIncomingCode = document.getElementById("overwrite-incoming-code");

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
let currentJob = null;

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
  if (!extraction) return;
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

  const previewLines = extraction.sourceCode.split("\n").slice(0, 10).join("\n");
  extCodePreview.textContent =
    extraction.lineCount > 10 ? `${previewLines}\n... (${extraction.lineCount - 10} more lines)` : previewLines;

  extractionCard.classList.remove("hidden");
}

function renderJob(job) {
  currentJob = job;
  repoInitCard.classList.add("hidden");
  stateInitCard.classList.add("hidden");
  legacyRecoveryCard.classList.add("hidden");
  overwriteCard.classList.add("hidden");
  explanationCard.classList.add("hidden");
  syncSuccessCard.classList.add("hidden");

  if (!job) {
    syncStageEl.textContent = "Idle";
    syncStageEl.className = "badge badge-muted";
    return;
  }

  syncStageEl.textContent = job.status.replace(/_/g, " ");
  syncStageEl.className =
    job.status === "completed"
      ? "badge badge-success"
      : job.status === "failed"
        ? "badge badge-error"
        : "badge badge-warning";

  if (job.extraction) {
    renderExtraction(job.extraction);
  }

  if (job.status === "awaiting_repo_init_approval") {
    repoInitCard.classList.remove("hidden");
  } else if (job.status === "awaiting_state_init_approval") {
    stateInitCard.classList.remove("hidden");
  } else if (job.status === "awaiting_legacy_recovery") {
    legacyRecoveryCard.classList.remove("hidden");
    const preview = job.recoveryPreview;
    if (preview) {
      const langs = Object.entries(preview.languageCounts || {})
        .map(([k, v]) => `${k}: ${v}`)
        .join(", ") || "none";
      const lines = [
        `Strategy: ${preview.strategy}`,
        `Problems discovered: ${preview.problemsDiscovered?.length || 0}`,
        `Solution files: ${preview.solutionFiles?.length || 0}`,
        `Languages: ${langs}`,
      ];
      if (preview.missingOrAmbiguous?.length > 0) {
        lines.push(`Missing/ambiguous: ${preview.missingOrAmbiguous.join("; ")}`);
        lines.push("Manual recovery: Restore .leetsync-state.json via Git history or LeetSync Desktop.");
      }
      legacyRecoveryPreview.textContent = lines.join("\n");
      legacyRecoveryPreview.classList.remove("hidden");
      approveRecoveryBtn.classList.toggle("hidden", !preview.safeToRecover);
      analyzeRecoveryBtn.classList.add("hidden");
    } else {
      legacyRecoveryPreview.classList.add("hidden");
      approveRecoveryBtn.classList.add("hidden");
      analyzeRecoveryBtn.classList.remove("hidden");
    }
  } else if (job.status === "awaiting_overwrite") {
    overwriteSummary.textContent = `Problem #${job.problemNumber} (${job.language}) already exists at ${job.paths.solutionPath}. Existing content differs from your extracted code. Overwrite?`;
    overwriteExistingCode.textContent = (job.inspection?.existingSolution?.content || "").split("\n").slice(0, 8).join("\n");
    overwriteIncomingCode.textContent = (job.extraction?.sourceCode || "").split("\n").slice(0, 8).join("\n");
    overwriteCard.classList.remove("hidden");
  } else if (
    job.status === "awaiting_manual_explanation" ||
    job.status === "awaiting_explanation_review"
  ) {
    expHeading.textContent =
      job.status === "awaiting_explanation_review"
        ? "Review AI Explanation"
        : "Manual Explanation";
    expApproach.value = job.explanation?.approach || "";
    expTime.value = job.explanation?.timeComplexity || "";
    expSpace.value = job.explanation?.spaceComplexity || "";
    expNotes.value = job.explanation?.notes || "";
    retryAiBtn.classList.toggle("hidden", !job.aiError);
    if (job.aiError) {
      showError(`AI fallback to manual: ${job.aiError.message}`);
    }
    explanationCard.classList.remove("hidden");
  } else if (job.status === "completed" && job.result) {
    syncCommitSha.textContent = (job.result.commitSha || "").slice(0, 7) || "OK";
    syncSuccessMsg.textContent = job.result.skippedNoop
      ? job.result.message
      : `Committed ${job.paths.solutionPath} and updated repository state.`;
    syncSolutionLink.href = job.result.solutionUrl || "#";
    syncReadmeLink.href = job.result.readmeUrl || job.result.solutionUrl || "#";
    syncCommitLink.href = job.result.commitUrl || job.result.solutionUrl || "#";
    syncSuccessCard.classList.remove("hidden");
  } else if (job.status === "failed" && job.error) {
    showError(job.error.message || "Synchronization failed.");
  }
}

async function runSync() {
  clearError();
  syncBtn.disabled = true;
  syncBtn.textContent = "Syncing...";
  try {
    const resp = await chrome.runtime.sendMessage({
      type: MESSAGE_TYPES.START_SYNC,
      payload: { tabId: activeTabId, codeSource: codeSourceSelect.value },
    });
    if (resp?.job) {
      renderJob(resp.job);
    } else if (!resp?.success) {
      showError(resp?.message || "Synchronization failed.");
    }
  } catch (err) {
    showError(`Unexpected error: ${err.message}`);
  } finally {
    syncBtn.disabled = false;
    syncBtn.textContent = "Sync to GitHub";
  }
}

async function init() {
  const [statusResp, tabs] = await Promise.all([
    chrome.runtime.sendMessage({ type: MESSAGE_TYPES.GET_STATUS }),
    chrome.tabs.query({ active: true, currentWindow: true }),
  ]);

  let auth = null;
  let preferences = null;
  let syncJob = null;
  let setupHealth = null;

  if (!statusResp?.success || !statusResp.status) {
    githubStatusEl.textContent = "Error";
    githubStatusEl.className = "badge badge-error";
    showError(statusResp?.message || "Failed to load extension status from service worker.");
  }

  if (statusResp?.success && statusResp.status) {
    ({ auth, preferences, syncJob, setupHealth } = statusResp.status);
    const { extractionCache } = statusResp.status;

    if (preferences?.theme) {
      document.documentElement.dataset.theme = preferences.theme;
    }

    if (auth.isConnected && auth.user) {
      githubStatusEl.textContent = `@${auth.user.login}`;
      githubStatusEl.className = "badge badge-success";
    } else {
      githubStatusEl.textContent = "Not connected";
      githubStatusEl.className = "badge badge-warning";
    }

    repoStatusEl.textContent = auth.selectedRepo
      ? `${auth.selectedRepo.fullName} (${auth.selectedRepo.selectedBranch})`
      : "Not selected";

    if (setupHealth && !setupHealth.isConfigured) {
      const repairCard = document.getElementById("setup-repair-card");
      const repairTitle = document.getElementById("setup-repair-title");
      const repairMsg = document.getElementById("setup-repair-msg");
      repairTitle.textContent = setupHealth.legacyMigrationRequired
        ? "GitHub App Upgrade Required"
        : setupHealth.onboardingNeedsRepair
          ? "Setup Repair Required"
          : "Complete Setup";
      repairMsg.textContent = setupHealth.legacyMigrationRequired
        ? "LeetSync now uses repository-scoped GitHub App permissions. Re-authenticate via Setup (your preferences and drafts are preserved)."
        : `Missing: ${setupHealth.missingItems.join(", ")}. Your existing settings were preserved.`;
      repairCard.classList.remove("hidden");
    }

    codeSourceSelect.value = preferences.codeSource === "editor" ? "editor" : "accepted_submission";

    if (syncJob) {
      renderJob(syncJob);
    } else if (extractionCache?.extraction) {
      renderExtraction(extractionCache.extraction);
    }
  }

  const activeTab = tabs?.[0];
  if (activeTab && activeTab.url) {
    activeTabId = activeTab.id;
    const parsed = parseLeetCodeProblemUrl(activeTab.url);
    if (parsed.valid) {
      problemDetectionEl.textContent = parsed.slug;
      syncBtn.disabled = false;

      const decision = shouldAutoStartSync({
        auth,
        preferences,
        currentJob: syncJob,
        problemSlug: parsed.slug,
      });
      if (decision.autoStart) {
        await runSync();
      } else if (decision.reason === "awaiting_code_source") {
        syncStageEl.textContent = "Select code source";
        syncStageEl.className = "badge badge-warning";
      }
    } else {
      problemDetectionEl.textContent = "Not a LeetCode problem";
      syncBtn.disabled = true;
    }
  } else {
    problemDetectionEl.textContent = "No active tab";
    syncBtn.disabled = true;
  }
}

syncBtn.addEventListener("click", runSync);

document.getElementById("btn-approve-init").addEventListener("click", async () => {
  if (!currentJob) return;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CONFIRM_REPO_INIT,
    payload: { jobId: currentJob.jobId, approved: true },
  });
  if (resp?.job) renderJob(resp.job);
});

document.getElementById("btn-cancel-init").addEventListener("click", async () => {
  if (!currentJob) return;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CONFIRM_REPO_INIT,
    payload: { jobId: currentJob.jobId, approved: false },
  });
  if (resp?.job) renderJob(resp.job);
});

document.getElementById("btn-approve-state-init").addEventListener("click", async () => {
  if (!currentJob) return;
  clearError();
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CONFIRM_STATE_INIT,
    payload: { jobId: currentJob.jobId, approved: true },
  });
  if (resp?.job) renderJob(resp.job);
});

document.getElementById("btn-cancel-state-init").addEventListener("click", async () => {
  if (!currentJob) return;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CONFIRM_STATE_INIT,
    payload: { jobId: currentJob.jobId, approved: false },
  });
  if (resp?.job) renderJob(resp.job);
});

analyzeRecoveryBtn.addEventListener("click", async () => {
  if (!currentJob) return;
  clearError();
  analyzeRecoveryBtn.disabled = true;
  analyzeRecoveryBtn.textContent = "Analyzing...";
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.ANALYZE_LEGACY_RECOVERY,
    payload: { jobId: currentJob.jobId },
  });
  analyzeRecoveryBtn.disabled = false;
  analyzeRecoveryBtn.textContent = "Analyze Existing Repository";
  if (resp?.job) renderJob(resp.job);
});

approveRecoveryBtn.addEventListener("click", async () => {
  if (!currentJob) return;
  clearError();
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CONFIRM_LEGACY_RECOVERY,
    payload: { jobId: currentJob.jobId, approved: true },
  });
  if (resp?.job) renderJob(resp.job);
  else if (!resp?.success) showError(resp?.message || "Recovery failed.");
});

document.getElementById("btn-cancel-recovery").addEventListener("click", async () => {
  if (!currentJob) return;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CONFIRM_LEGACY_RECOVERY,
    payload: { jobId: currentJob.jobId, approved: false },
  });
  if (resp?.job) renderJob(resp.job);
});

document.getElementById("btn-approve-overwrite").addEventListener("click", async () => {
  if (!currentJob) return;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CONFIRM_OVERWRITE,
    payload: { jobId: currentJob.jobId, approved: true },
  });
  if (resp?.job) renderJob(resp.job);
});

document.getElementById("btn-cancel-overwrite").addEventListener("click", async () => {
  if (!currentJob) return;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CONFIRM_OVERWRITE,
    payload: { jobId: currentJob.jobId, approved: false },
  });
  if (resp?.job) renderJob(resp.job);
});

[expApproach, expTime, expSpace, expNotes].forEach((el) => {
  el.addEventListener("input", () => {
    if (!currentJob) return;
    chrome.runtime.sendMessage({
      type: MESSAGE_TYPES.SAVE_EXPLANATION_DRAFT,
      payload: {
        draftKey: `${currentJob.problemNumber}:${currentJob.language}`,
        draft: {
          approach: expApproach.value,
          timeComplexity: expTime.value,
          spaceComplexity: expSpace.value,
          notes: expNotes.value,
        },
      },
    });
  });
});

document.getElementById("btn-submit-exp").addEventListener("click", async () => {
  if (!currentJob) return;
  clearError();
  if (!expApproach.value.trim()) {
    showError("Approach explanation is required.");
    return;
  }
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SUBMIT_EXPLANATION,
    payload: {
      jobId: currentJob.jobId,
      explanation: {
        approach: expApproach.value,
        timeComplexity: expTime.value,
        spaceComplexity: expSpace.value,
        notes: expNotes.value,
      },
    },
  });
  if (resp?.job) renderJob(resp.job);
  else if (!resp?.success) showError(resp?.message || "Commit failed.");
});

retryAiBtn.addEventListener("click", async () => {
  if (!currentJob) return;
  clearError();
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.RETRY_AI_EXPLANATION,
    payload: { jobId: currentJob.jobId },
  });
  if (resp?.job) renderJob(resp.job);
});

document.getElementById("btn-cancel-sync").addEventListener("click", async () => {
  if (!currentJob) return;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CANCEL_SYNC_JOB,
    payload: { jobId: currentJob.jobId },
  });
  if (resp?.job) renderJob(resp.job);
});

document.getElementById("btn-open-editor").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: MESSAGE_TYPES.OPEN_EDITOR });
});

document.getElementById("btn-options").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: MESSAGE_TYPES.OPEN_OPTIONS });
});

document.getElementById("btn-onboarding").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: MESSAGE_TYPES.OPEN_ONBOARDING });
});

document.getElementById("btn-resume-setup").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: MESSAGE_TYPES.OPEN_ONBOARDING });
});

init();
