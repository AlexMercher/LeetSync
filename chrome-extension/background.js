/**
 * @fileoverview LeetSync Manifest V3 Background Service Worker.
 *
 * Responsibilities:
 *   - Message routing & strict sender validation
 *   - Orchestrating GitHub Auth, Repository, Metadata, and Extraction managers
 *   - Injecting content/editor bridges on demand
 *   - Opening onboarding on initial install
 *
 * Designed for MV3 service worker suspension: holds no required long-lived
 * in-memory state; all persistent/transient state lives in chrome.storage.local.
 */

import { StorageManager, evaluateSetupHealth } from "./storage/storage-manager.js";
import { AuthManager } from "./core/auth-manager.js";
import { RepositoryManager } from "./core/repository-manager.js";
import { SyncManager } from "./core/sync-manager.js";
import { MetadataManager, normalizeProblemMetadata } from "./core/metadata-manager.js";
import { fetchLatestAcceptedSubmission } from "./content/submission.js";
import { normalizeLanguage } from "./core/language-normalizer.js";
import {
  buildCommitMessage,
  generateFolderName,
  generateSolutionFilename,
} from "./core/contracts.js";
import { parseLeetCodeProblemUrl } from "./utils/url-parser.js";
import { MESSAGE_TYPES, validateRuntimeMessage } from "./utils/messaging.js";

const storage = new StorageManager();
const authManager = new AuthManager(storage);
const repositoryManager = new RepositoryManager(storage, null, authManager);
const syncManager = new SyncManager({ storage, repositoryManager });
const metadataManager = new MetadataManager();

chrome.runtime.onInstalled.addListener(async (details) => {
  if (details.reason === "install") {
    const onboarding = await storage.getOnboarding();
    if (!onboarding.completed) {
      await chrome.tabs.create({ url: chrome.runtime.getURL("onboarding/onboarding.html") });
    }
  }
});

async function getActiveLeetCodeTab(explicitTabId = null) {
  if (Number.isInteger(explicitTabId)) {
    return chrome.tabs.get(explicitTabId);
  }
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  return tabs[0] || null;
}

async function queryContentHints(tabId) {
  try {
    return await chrome.tabs.sendMessage(tabId, { type: MESSAGE_TYPES.CONTENT_EXTRACT_PROBLEM });
  } catch {
    // Tab may have been open before extension install/reload; inject extractor on demand.
    try {
      await chrome.scripting.executeScript({
        target: { tabId },
        files: ["content/extractor.js"],
      });
      return await chrome.tabs.sendMessage(tabId, { type: MESSAGE_TYPES.CONTENT_EXTRACT_PROBLEM });
    } catch {
      return null;
    }
  }
}

async function extractEditorCodeFromTab(tabId) {
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId },
      world: "MAIN",
      files: ["content/editor-bridge.js"],
    });
    const bridgeResult = results?.[0]?.result;
    if (!bridgeResult) {
      return {
        success: false,
        errorCode: "EDITOR_BRIDGE_FAILED",
        message: "Editor bridge did not return a result.",
      };
    }
    if (!bridgeResult.success) {
      return bridgeResult;
    }

    const langInfo = normalizeLanguage(bridgeResult.rawLanguage);
    if (!langInfo.recognized) {
      return {
        success: false,
        errorCode: "UNSUPPORTED_LANGUAGE",
        message: `Unrecognized editor language: ${bridgeResult.rawLanguage || "(unknown)"}.`,
      };
    }

    return {
      success: true,
      submission: {
        submissionId: "",
        sourceCode: bridgeResult.sourceCode,
        codeSource: "editor",
        submissionStatus: "unverified_editor",
        language: langInfo.canonical,
        languageDisplay: langInfo.displayName,
        desktopSupportedLanguage: langInfo.desktopSupported,
        rawLanguage: langInfo.raw,
        editorType: bridgeResult.editorType,
        timestamp: null,
        runtime: null,
        memory: null,
      },
    };
  } catch (err) {
    return {
      success: false,
      errorCode: "EDITOR_EXECUTION_ERROR",
      message: `Unable to read LeetCode editor: ${err.message}`,
    };
  }
}

async function handleExtractActiveProblem(payload = {}) {
  const tab = await getActiveLeetCodeTab(payload.tabId);
  if (!tab || !tab.url) {
    return {
      success: false,
      errorCode: "NO_ACTIVE_TAB",
      message: "No active browser tab found.",
    };
  }

  const parsedUrl = parseLeetCodeProblemUrl(tab.url);
  if (!parsedUrl.valid) {
    return {
      success: false,
      errorCode: "NOT_LEETCODE_PROBLEM",
      message: "Open a LeetCode problem page (https://leetcode.com/problems/<slug>/) to extract.",
    };
  }

  const prefs = await storage.getPreferences();
  const codeSource =
    payload.codeSource && ["accepted_submission", "editor"].includes(payload.codeSource)
      ? payload.codeSource
      : prefs.codeSource === "ask"
        ? "accepted_submission"
        : prefs.codeSource;

  const contentResp = await queryContentHints(tab.id);
  const domHints = contentResp?.domHints || {};

  // 1. Fetch Metadata via GraphQL (with DOM fallback if GraphQL fails)
  let metaResult = await metadataManager.fetchByUrlOrSlug(parsedUrl.slug);
  let metadataSource = "graphql";

  if (!metaResult.success && domHints.problemNumber && domHints.problemTitle && domHints.difficulty) {
    const fallback = normalizeProblemMetadata({
      questionFrontendId: domHints.problemNumber,
      titleSlug: parsedUrl.slug,
      title: domHints.problemTitle,
      difficulty: domHints.difficulty,
      isPaidOnly: false,
      content: "",
    });
    if (fallback.success) {
      metaResult = fallback;
      metadataSource = "dom_fallback";
    }
  }

  if (!metaResult.success) {
    return {
      success: false,
      errorCode: metaResult.errorCode || "METADATA_FAILED",
      message: metaResult.message,
      slug: parsedUrl.slug,
      url: parsedUrl.canonicalUrl,
    };
  }

  const metadata = metaResult.metadata;

  // 2. Extract Code via Mode A or Mode B (no silent fallback from Mode A -> Mode B)
  const codeResult =
    codeSource === "editor"
      ? await extractEditorCodeFromTab(tab.id)
      : await fetchLatestAcceptedSubmission(parsedUrl.slug);

  if (!codeResult.success) {
    return {
      success: false,
      errorCode: codeResult.errorCode || "CODE_EXTRACTION_FAILED",
      message: codeResult.message,
      metadata,
      metadataSource,
      codeSource,
      domHints,
    };
  }

  const sub = codeResult.submission;
  const repositoryCompatible = Boolean(sub.desktopSupportedLanguage);
  const compatibilityPreview = repositoryCompatible
    ? {
        folderName: generateFolderName(metadata.problemNumber, metadata.problemSlug),
        solutionFilename: generateSolutionFilename(sub.language),
        commitMessage: buildCommitMessage(metadata.problemNumber, metadata.problemTitle),
      }
    : null;

  const extraction = {
    extractedAt: new Date().toISOString(),
    metadataSource,
    metadata,
    codeSource: sub.codeSource,
    submissionStatus: sub.submissionStatus,
    submissionId: sub.submissionId,
    language: sub.language,
    languageDisplay: sub.languageDisplay,
    desktopSupportedLanguage: sub.desktopSupportedLanguage,
    repositoryCompatible,
    compatibilityWarning: repositoryCompatible
      ? ""
      : `${sub.languageDisplay || sub.rawLanguage} is recognized for extraction only and is not yet repository-compatible (supported sync languages: C++, Python, Java, JavaScript, C#).`,
    rawLanguage: sub.rawLanguage,
    sourceCode: sub.sourceCode,
    codeLength: sub.sourceCode.length,
    lineCount: sub.sourceCode.split("\n").length,
    runtime: sub.runtime,
    memory: sub.memory,
    compatibilityPreview,
  };

  await storage.saveExtractionCache(extraction);

  return {
    success: true,
    extraction,
  };
}

async function dispatchTrustedMessage(message) {
  const payload = message.payload || {};

  switch (message.type) {
    case MESSAGE_TYPES.GET_STATUS:
      return { success: true, status: await storage.getRedactedStatus() };

    case MESSAGE_TYPES.START_GITHUB_DEVICE_FLOW:
      return authManager.startDeviceFlow(payload.clientId, payload.installUrl);

    case MESSAGE_TYPES.POLL_GITHUB_DEVICE_FLOW:
      return authManager.pollDeviceFlow();

    case MESSAGE_TYPES.CANCEL_GITHUB_DEVICE_FLOW:
      return authManager.cancelDeviceFlow();

    case MESSAGE_TYPES.VALIDATE_GITHUB_TOKEN:
      return authManager.validateStoredToken();

    case MESSAGE_TYPES.SIGN_OUT_GITHUB:
      return authManager.signOut();

    case MESSAGE_TYPES.LIST_GITHUB_REPOS:
      return repositoryManager.listRepositories(payload);

    case MESSAGE_TYPES.CREATE_GITHUB_REPO:
      return repositoryManager.createRepository(payload);

    case MESSAGE_TYPES.SELECT_GITHUB_REPO:
      return repositoryManager.selectRepository(payload.repo);

    case MESSAGE_TYPES.CHECK_LEETSYNC_REPO:
      return repositoryManager.detectLeetSyncRepository(
        payload.owner,
        payload.name,
        payload.branch
      );

    case MESSAGE_TYPES.EXTRACT_ACTIVE_PROBLEM:
      return handleExtractActiveProblem(payload);

    case MESSAGE_TYPES.SAVE_PREFERENCES:
      return { success: true, preferences: await storage.savePreferences(payload) };

    case MESSAGE_TYPES.SAVE_AI_CREDENTIALS:
      return {
        success: true,
        ...(await storage.saveAiCredentials(payload.provider, payload.apiKey)),
      };

    case MESSAGE_TYPES.CLEAR_AI_CREDENTIALS:
      return { success: true, ...(await storage.clearAiCredentials()) };

    case MESSAGE_TYPES.COMPLETE_ONBOARDING: {
      const tokenCheck = await authManager.validateStoredToken();
      if (!tokenCheck.success) {
        return {
          success: false,
          errorCode: "GITHUB_AUTH_REQUIRED",
          message: tokenCheck.message || "GitHub authentication is required before finishing onboarding.",
        };
      }
      const [prefs, auth, onboarding] = await Promise.all([
        storage.getPreferences(),
        storage.getAuth(),
        storage.getOnboarding(),
      ]);
      const health = evaluateSetupHealth({ preferences: prefs, auth, onboarding });
      if (!health.isConfigured) {
        return {
          success: false,
          errorCode: "INCOMPLETE_CONFIGURATION",
          missingItems: health.missingItems,
          recommendedStep: health.recommendedStep,
          message: `Cannot complete onboarding. Missing: ${health.missingItems.join(", ")}.`,
        };
      }
      return {
        success: true,
        onboarding: await storage.saveOnboarding({
          completed: true,
          currentStep: 5,
          completedAt: new Date().toISOString(),
          ...(payload && typeof payload === "object" ? payload : {}),
        }),
      };
    }

    case MESSAGE_TYPES.OPEN_OPTIONS:
      await chrome.runtime.openOptionsPage();
      return { success: true };

    case MESSAGE_TYPES.OPEN_ONBOARDING:
      await chrome.tabs.create({ url: chrome.runtime.getURL("onboarding/onboarding.html") });
      return { success: true };

    case MESSAGE_TYPES.OPEN_EDITOR:
      await chrome.tabs.create({ url: chrome.runtime.getURL("editor/editor.html") });
      return { success: true };

    case MESSAGE_TYPES.START_SYNC: {
      let extraction = payload.extraction;
      if (!extraction) {
        const extRes = await handleExtractActiveProblem({
          tabId: payload.tabId,
          codeSource: payload.codeSource,
        });
        if (!extRes.success) {
          return extRes;
        }
        extraction = extRes.extraction;
      }
      return syncManager.startSync({ extraction, tabId: payload.tabId || null });
    }

    case MESSAGE_TYPES.CONFIRM_REPO_INIT:
      return syncManager.confirmRepoInit(payload.jobId, Boolean(payload.approved));

    case MESSAGE_TYPES.CONFIRM_STATE_INIT:
      return syncManager.confirmStateInit(payload.jobId, Boolean(payload.approved));

    case MESSAGE_TYPES.ANALYZE_LEGACY_RECOVERY:
      return syncManager.analyzeLegacyRecovery(payload.jobId);

    case MESSAGE_TYPES.CONFIRM_LEGACY_RECOVERY:
      return syncManager.confirmLegacyRecovery(payload.jobId, Boolean(payload.approved));

    case MESSAGE_TYPES.CONFIRM_OVERWRITE:
      return syncManager.confirmOverwrite(payload.jobId, Boolean(payload.approved));

    case MESSAGE_TYPES.SUBMIT_EXPLANATION:
      return syncManager.submitExplanation(payload.jobId, payload.explanation);

    case MESSAGE_TYPES.RETRY_AI_EXPLANATION:
      return syncManager.retryAiExplanation(payload.jobId);

    case MESSAGE_TYPES.USE_MANUAL_EXPLANATION: {
      const job = await syncManager.getCurrentJob();
      if (!job || (payload.jobId && job.jobId !== payload.jobId)) {
        return { success: false, message: "No active sync job." };
      }
      const draft = await storage.getExplanationDraft(`${job.problemNumber}:${job.language}`);
      const updated = await storage.saveSyncJob({
        ...job,
        status: "awaiting_manual_explanation",
        explanation: draft || job.explanation || { approach: "", timeComplexity: "", spaceComplexity: "", notes: "" },
        aiError: null,
        updatedAt: new Date().toISOString(),
      });
      return { success: true, job: updated };
    }

    case MESSAGE_TYPES.CANCEL_SYNC_JOB:
      return syncManager.cancelJob(payload.jobId);

    case MESSAGE_TYPES.GET_SYNC_JOB:
      return { success: true, job: await syncManager.getCurrentJob() };

    case MESSAGE_TYPES.SAVE_EXPLANATION_DRAFT:
      return {
        success: true,
        draft: await storage.saveExplanationDraft(payload.draftKey, payload.draft),
      };

    case MESSAGE_TYPES.GET_EXPLANATION_DRAFT:
      return {
        success: true,
        draft: await storage.getExplanationDraft(payload.draftKey),
      };

    default:
      return { success: false, message: `Unhandled message type: ${message.type}` };
  }
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const validation = validateRuntimeMessage(message, sender, chrome.runtime.id);
  if (!validation.valid || !validation.trustedContext) {
    sendResponse({
      success: false,
      errorCode: "UNAUTHORIZED_MESSAGE",
      message: validation.reason || "Rejected untrusted runtime message.",
    });
    return false;
  }

  dispatchTrustedMessage(message)
    .then((result) => sendResponse(result))
    .catch((err) =>
      sendResponse({
        success: false,
        errorCode: "INTERNAL_ERROR",
        message: err?.message || "Unexpected background worker error.",
      })
    );

  return true;
});
