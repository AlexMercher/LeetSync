import { MESSAGE_TYPES } from "../utils/messaging.js";
import { generateProblemReadme } from "../core/readme-manager.js";

const titleEl = document.getElementById("ed-title");
const metaEl = document.getElementById("ed-meta");
const diffEl = document.getElementById("ed-difficulty");
const langEl = document.getElementById("ed-language");
const verEl = document.getElementById("ed-verification");
const bannerEl = document.getElementById("ed-banner");

const approachInput = document.getElementById("ed-approach");
const timeInput = document.getElementById("ed-time");
const spaceInput = document.getElementById("ed-space");
const notesInput = document.getElementById("ed-notes");
const previewEl = document.getElementById("ed-preview");
const retryAiBtn = document.getElementById("btn-retry-ai");
const saveSyncBtn = document.getElementById("btn-save-sync");

let activeJob = null;

function showBanner(msg, isError = false) {
  bannerEl.textContent = msg;
  bannerEl.className = isError ? "banner banner-error" : "banner banner-success";
}

function updatePreview() {
  if (!activeJob) return;
  const md = generateProblemReadme({
    metadata: activeJob.extraction.metadata,
    language: activeJob.language,
    codeSource: activeJob.extraction.codeSource,
    submissionStatus: activeJob.extraction.submissionStatus,
    explanation: {
      approach: approachInput.value,
      timeComplexity: timeInput.value,
      spaceComplexity: spaceInput.value,
      notes: notesInput.value,
    },
    existingReadme: activeJob.inspection?.existingProblemReadme?.content || "",
  });
  previewEl.textContent = md;
}

async function persistDraft() {
  if (!activeJob) return;
  await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SAVE_EXPLANATION_DRAFT,
    payload: {
      draftKey: `${activeJob.problemNumber}:${activeJob.language}`,
      draft: {
        approach: approachInput.value,
        timeComplexity: timeInput.value,
        spaceComplexity: spaceInput.value,
        notes: notesInput.value,
      },
    },
  });
}

async function init() {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.GET_SYNC_JOB });
  activeJob = resp?.job || null;
  if (!activeJob) {
    metaEl.textContent = "No active synchronization job found. Start synchronization from the LeetSync popup.";
    saveSyncBtn.disabled = true;
    return;
  }

  const { metadata } = activeJob.extraction;
  titleEl.textContent = `${metadata.problemNumber}. ${metadata.problemTitle}`;
  metaEl.textContent = `Target: ${activeJob.repoFullName} (${activeJob.branch}) · ${activeJob.paths.solutionPath}`;
  diffEl.textContent = metadata.difficulty;
  langEl.textContent = activeJob.extraction.languageDisplay || activeJob.language;
  verEl.textContent =
    activeJob.extraction.codeSource === "accepted_submission" ? "Accepted Submission" : "Unverified Editor Code";

  const draftResp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.GET_EXPLANATION_DRAFT,
    payload: { draftKey: `${activeJob.problemNumber}:${activeJob.language}` },
  });

  const sourceExp = activeJob.explanation || draftResp?.draft || {};
  approachInput.value = sourceExp.approach || "";
  timeInput.value = sourceExp.timeComplexity || "";
  spaceInput.value = sourceExp.spaceComplexity || "";
  notesInput.value = sourceExp.notes || "";

  if (activeJob.aiError) {
    showBanner(`AI generation failed (${activeJob.aiError.message}). You can retry AI or complete your explanation manually.`, true);
    retryAiBtn.classList.remove("hidden");
  }

  updatePreview();
}

[approachInput, timeInput, spaceInput, notesInput].forEach((el) => {
  el.addEventListener("input", () => {
    updatePreview();
    persistDraft();
  });
});

saveSyncBtn.addEventListener("click", async () => {
  if (!activeJob) return;
  if (!approachInput.value.trim()) {
    showBanner("Approach explanation is required before syncing.", true);
    return;
  }
  saveSyncBtn.disabled = true;
  saveSyncBtn.textContent = "Syncing...";

  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SUBMIT_EXPLANATION,
    payload: {
      jobId: activeJob.jobId,
      explanation: {
        approach: approachInput.value,
        timeComplexity: timeInput.value,
        spaceComplexity: spaceInput.value,
        notes: notesInput.value,
      },
    },
  });

  saveSyncBtn.disabled = false;
  saveSyncBtn.textContent = "Save & Sync to GitHub";

  if (!resp?.success) {
    showBanner(resp?.job?.error?.message || resp?.message || "Synchronization failed.", true);
    return;
  }

  activeJob = resp.job;
  showBanner(`Published commit ${activeJob.result.commitSha.slice(0, 7)} to ${activeJob.repoFullName}!`);
});

retryAiBtn.addEventListener("click", async () => {
  if (!activeJob) return;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.RETRY_AI_EXPLANATION,
    payload: { jobId: activeJob.jobId },
  });
  if (resp?.job) {
    activeJob = resp.job;
    await init();
  }
});

document.getElementById("btn-cancel-job").addEventListener("click", async () => {
  if (!activeJob) return;
  await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CANCEL_SYNC_JOB,
    payload: { jobId: activeJob.jobId },
  });
  showBanner("Synchronization cancelled. No repository changes were made.");
  saveSyncBtn.disabled = true;
});

init();
