/**
 * @fileoverview Centralized Phase 19 synchronization coordinator & persistable job state machine.
 *
 * Guarantees:
 *   - Enforces repositoryCompatible languages at engine level
 *   - Prevents concurrent duplicate jobs for the same target solution
 *   - Binds overwrite approval to exact revision/blob SHA (no stale overwrites)
 *   - Supports bounded optimistic concurrency retries on branch conflicts
 *   - Preserves user drafts & supports manual-only workflow without AI keys
 */

import { IDENTITY_FILE_NAME, STATE_FILE_NAME, buildCommitMessage } from "./contracts.js";
import { validateAndBuildSolutionPaths } from "./solution-manager.js";
import {
  applySyncCaseA,
  applySyncCaseB,
  applySyncCaseC,
  detectSyncCase,
  emptyState,
  isNoopUpdate,
  serializeState,
  utcNowIso,
} from "./state-manager.js";
import { generateProblemReadme } from "./readme-manager.js";
import { generateRepoReadme } from "./repo-readme-manager.js";
import { generateAiExplanation, validateAiConfiguration } from "../ai/provider.js";

export const JOB_STATES = Object.freeze({
  EXTRACTING: "extracting",
  VALIDATING: "validating",
  CHECKING_REPOSITORY: "checking_repository",
  AWAITING_CODE_SOURCE: "awaiting_code_source",
  AWAITING_REPO_INIT_APPROVAL: "awaiting_repo_init_approval",
  AWAITING_STATE_INIT_APPROVAL: "awaiting_state_init_approval",
  AWAITING_LEGACY_RECOVERY: "awaiting_legacy_recovery",
  AWAITING_OVERWRITE: "awaiting_overwrite",
  GENERATING_EXPLANATION: "generating_explanation",
  AWAITING_MANUAL_EXPLANATION: "awaiting_manual_explanation",
  AWAITING_EXPLANATION_REVIEW: "awaiting_explanation_review",
  PREPARING_COMMIT: "preparing_commit",
  PUBLISHING: "publishing",
  VERIFYING: "verifying",
  COMPLETED: "completed",
  FAILED: "failed",
  CANCELLED: "cancelled",
});

const TERMINAL_STATES = new Set([JOB_STATES.COMPLETED, JOB_STATES.FAILED, JOB_STATES.CANCELLED]);
const MAX_CONCURRENCY_RETRIES = 2;

/**
 * Verifies that a persisted job still matches the currently connected GitHub account,
 * selected repository, and target branch.
 */
export function isJobTargetValid(job, auth) {
  if (!job || !auth || !auth.isConnected && !auth.accessToken) {
    return false;
  }
  const currentLogin = auth.user?.login || "";
  if (job.accountLogin && currentLogin && job.accountLogin !== currentLogin) {
    return false;
  }
  const repo = auth.selectedRepo;
  if (!repo || repo.fullName !== job.repoFullName) {
    return false;
  }
  const branch = repo.selectedBranch || repo.defaultBranch || "main";
  if (job.branch && branch !== job.branch) {
    return false;
  }
  return true;
}

/**
 * Determines whether opening the popup on a LeetCode problem page should
 * automatically start one-click synchronization.
 */
export function shouldAutoStartSync({ auth, preferences, currentJob, problemSlug }) {
  if (!problemSlug) {
    return { autoStart: false, reason: "not_leetcode_problem" };
  }
  if (!auth?.isConnected || !auth?.selectedRepo) {
    return { autoStart: false, reason: "not_configured" };
  }
  if (preferences?.codeSource === "ask") {
    return { autoStart: false, reason: "awaiting_code_source" };
  }
  if (
    currentJob &&
    !TERMINAL_STATES.has(currentJob.status) &&
    currentJob.problemSlug === problemSlug &&
    isJobTargetValid(currentJob, auth)
  ) {
    return { autoStart: false, reason: "resume_existing_job" };
  }
  return { autoStart: true, reason: "configured_one_click" };
}

export class SyncManager {
  /**
   * @param {{
   *   storage: import('../storage/storage-manager.js').StorageManager,
   *   repositoryManager: import('./repository-manager.js').RepositoryManager,
   *   aiFetchImpl?: typeof fetch
   * }} deps
   */
  constructor({ storage, repositoryManager, aiFetchImpl = null }) {
    this.storage = storage;
    this.repo = repositoryManager;
    this._aiFetch = aiFetchImpl;
  }

  _newJobId() {
    return `sync_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  }

  _draftKey(problemNumber, language) {
    return `${problemNumber}:${language}`;
  }

  async _persistJob(job) {
    const updated = { ...job, updatedAt: new Date().toISOString() };
    await this.storage.saveSyncJob(updated);
    return updated;
  }

  async getCurrentJob() {
    return this.storage.getSyncJob();
  }

  async cancelJob(jobId) {
    const job = await this.storage.getSyncJob();
    if (!job || (jobId && job.jobId !== jobId)) {
      return { success: false, message: "No matching active job to cancel." };
    }
    const cancelled = await this._persistJob({
      ...job,
      status: JOB_STATES.CANCELLED,
      error: null,
    });
    return { success: true, job: cancelled };
  }

  /**
   * Starts or resumes a synchronization job for an extracted problem.
   * Prevents concurrent duplicate jobs targeting the same solution.
   */
  async startSync({ extraction, tabId = null }) {
    if (!extraction || !extraction.metadata) {
      return { success: false, errorCode: "MISSING_EXTRACTION", message: "Extract a LeetCode problem first." };
    }

    const auth = await this.storage.getAuth();
    if (!auth.accessToken) {
      return { success: false, errorCode: "UNAUTHENTICATED", message: "Connect your GitHub account first." };
    }
    if (!auth.selectedRepo) {
      return { success: false, errorCode: "NO_REPO_SELECTED", message: "Select a GitHub repository in Settings or Onboarding." };
    }

    const { metadata } = extraction;
    const pathCheck = validateAndBuildSolutionPaths({
      problemNumber: metadata.problemNumber,
      problemSlug: metadata.problemSlug,
      problemTitle: metadata.problemTitle,
      language: extraction.language,
      difficulty: metadata.difficulty,
    });

    if (!pathCheck.valid) {
      return {
        success: false,
        errorCode: pathCheck.errorCode,
        message: pathCheck.message,
      };
    }

    const repo = auth.selectedRepo;
    const branch = repo.selectedBranch || repo.defaultBranch || "main";
    const accountLogin = auth.user?.login || "";

    // Prevent repeated toolbar clicks from creating duplicate concurrent jobs
    const existingJob = await this.storage.getSyncJob();
    if (
      existingJob &&
      !TERMINAL_STATES.has(existingJob.status) &&
      existingJob.accountLogin === accountLogin &&
      existingJob.repoFullName === repo.fullName &&
      existingJob.branch === branch &&
      existingJob.problemNumber === metadata.problemNumber &&
      existingJob.language === extraction.language &&
      existingJob.codeSource === extraction.codeSource
    ) {
      return { success: true, reusedExisting: true, job: existingJob };
    }

    let job = await this._persistJob({
      jobId: this._newJobId(),
      status: JOB_STATES.CHECKING_REPOSITORY,
      tabId,
      accountLogin,
      installationId: repo.installationId ?? null,
      repoFullName: repo.fullName,
      owner: repo.owner,
      repoName: repo.name,
      branch,
      problemNumber: metadata.problemNumber,
      problemSlug: metadata.problemSlug,
      language: extraction.language,
      codeSource: extraction.codeSource,
      paths: pathCheck.paths,
      extraction,
      inspection: null,
      repoInitApproved: false,
      stateInitApproved: false,
      recoveredState: null,
      recoveryPreview: null,
      overwriteApproval: null,
      explanation: null,
      aiError: null,
      result: null,
      error: null,
    });

    return this._inspectAndAdvance(job);
  }

  async _inspectAndAdvance(job) {
    let inspection = await this.repo.inspectRepositoryAtRevision({
      owner: job.owner,
      name: job.repoName,
      branch: job.branch,
      solutionPath: job.paths.solutionPath,
      readmePath: job.paths.readmePath,
    });

    if (!inspection.success) {
      return {
        success: false,
        job: await this._persistJob({
          ...job,
          status: JOB_STATES.FAILED,
          error: { code: inspection.errorCode, message: inspection.message },
        }),
      };
    }

    // Empty GitHub repo: bootstrap .leetsync.json automatically (distinct initial commit), then re-inspect
    if (inspection.repoStatus === "empty_repo") {
      const boot = await this.repo.bootstrapEmptyRepository({
        owner: job.owner,
        name: job.repoName,
        branch: job.branch,
      });
      if (!boot.success) {
        return {
          success: false,
          job: await this._persistJob({
            ...job,
            status: JOB_STATES.FAILED,
            error: { code: boot.errorCode, message: boot.message },
          }),
        };
      }
      inspection = await this.repo.inspectRepositoryAtRevision({
        owner: job.owner,
        name: job.repoName,
        branch: job.branch,
        solutionPath: job.paths.solutionPath,
        readmePath: job.paths.readmePath,
      });
      if (!inspection.success) {
        return {
          success: false,
          job: await this._persistJob({
            ...job,
            status: JOB_STATES.FAILED,
            error: { code: inspection.errorCode, message: inspection.message },
          }),
        };
      }
    }

    // State B: Non-empty repo without LeetSync markers requires explicit user authorization
    if (inspection.repoStatus === "non_empty_uninitialized" && !job.repoInitApproved) {
      const paused = await this._persistJob({
        ...job,
        status: JOB_STATES.AWAITING_REPO_INIT_APPROVAL,
        inspection,
      });
      return { success: true, job: paused };
    }

    // State H: Valid state exists, but .leetsync.json marker is missing -> require explicit authorization to restore marker
    if (inspection.repoStatus === "missing_marker_has_state" && !job.repoInitApproved) {
      const paused = await this._persistJob({
        ...job,
        status: JOB_STATES.AWAITING_REPO_INIT_APPROVAL,
        inspection,
      });
      return { success: true, job: paused };
    }

    // State D: Valid .leetsync.json marker, missing .leetsync-state.json, zero existing solutions
    if (inspection.repoStatus === "incomplete_marker_only" && !job.stateInitApproved) {
      const paused = await this._persistJob({
        ...job,
        status: JOB_STATES.AWAITING_STATE_INIT_APPROVAL,
        inspection,
      });
      return { success: true, job: paused };
    }

    // State E: Valid .leetsync.json marker, missing .leetsync-state.json, existing solutions found -> legacy recovery
    if (inspection.repoStatus === "legacy_missing_state" && !job.stateInitApproved) {
      const paused = await this._persistJob({
        ...job,
        status: JOB_STATES.AWAITING_LEGACY_RECOVERY,
        inspection,
      });
      return { success: true, job: paused };
    }

    const baseState = inspection.state || job.recoveredState || emptyState();
    const syncCase = detectSyncCase(job.problemNumber, job.language, baseState);
    const draft = await this.storage.getExplanationDraft(this._draftKey(job.problemNumber, job.language));

    // Check identical content (Case B no-op): only skip if code matches AND no new draft/explanation differs
    const hasPendingDraftApproach = Boolean(draft?.approach && draft.approach.trim());
    if (
      syncCase === "B" &&
      !hasPendingDraftApproach &&
      inspection.existingSolution?.exists &&
      isNoopUpdate({
        problemNumber: job.problemNumber,
        language: job.language,
        incomingCode: job.extraction.sourceCode,
        notes: draft?.notes || "",
        state: baseState,
        existingDiskCode: inspection.existingSolution.content,
      })
    ) {
      const completed = await this._persistJob({
        ...job,
        status: JOB_STATES.COMPLETED,
        inspection,
        result: {
          skippedNoop: true,
          message: "Solution and notes are already identical in GitHub. No new commit needed.",
          commitSha: inspection.headSha,
          solutionUrl: `https://github.com/${job.owner}/${job.repoName}/blob/${job.branch}/${job.paths.solutionPath}`,
          readmeUrl: `https://github.com/${job.owner}/${job.repoName}/blob/${job.branch}/${job.paths.readmePath}`,
        },
      });
      return { success: true, job: completed };
    }

    // State vs files consistency check: if state says Case B, but solution file is missing on disk -> report inconsistency
    if (syncCase === "B" && !inspection.existingSolution?.exists) {
      const failed = await this._persistJob({
        ...job,
        status: JOB_STATES.FAILED,
        inspection,
        error: {
          code: "STATE_FILE_INCONSISTENCY",
          message: `Repository state lists ${job.paths.solutionPath}, but the file is missing at HEAD (${inspection.headSha.slice(0, 7)}).`,
        },
      });
      return { success: false, job: failed };
    }

    // Duplicate overwrite confirmation required when existing solution or problem README exists for same language
    const currentSolSha = inspection.existingSolution?.sha || "";
    const currentReadmeSha = inspection.existingProblemReadme?.sha || "";
    const needsOverwrite =
      (inspection.existingSolution?.exists || (syncCase === "B" && inspection.existingProblemReadme?.exists)) &&
      (!job.overwriteApproval ||
        job.overwriteApproval.approvedSolutionSha !== currentSolSha ||
        job.overwriteApproval.approvedReadmeSha !== currentReadmeSha ||
        job.overwriteApproval.approvedHeadSha !== inspection.headSha);

    if (needsOverwrite) {
      const paused = await this._persistJob({
        ...job,
        status: JOB_STATES.AWAITING_OVERWRITE,
        inspection,
      });
      return { success: true, job: paused };
    }

    job = await this._persistJob({ ...job, inspection });
    return this._advanceToExplanation(job);
  }

  async confirmRepoInit(jobId, approved) {
    const job = await this.storage.getSyncJob();
    if (!job || job.jobId !== jobId || job.status !== JOB_STATES.AWAITING_REPO_INIT_APPROVAL) {
      return { success: false, message: "No matching repository initialization request." };
    }
    if (!approved) {
      return this.cancelJob(jobId);
    }
    const updated = await this._persistJob({ ...job, repoInitApproved: true });
    return this._inspectAndAdvance(updated);
  }

  async confirmStateInit(jobId, approved) {
    const job = await this.storage.getSyncJob();
    if (!job || job.jobId !== jobId || job.status !== JOB_STATES.AWAITING_STATE_INIT_APPROVAL) {
      return { success: false, message: "No matching state initialization request." };
    }
    if (!approved) {
      return this.cancelJob(jobId);
    }
    const updated = await this._persistJob({
      ...job,
      stateInitApproved: true,
      recoveredState: emptyState(),
    });
    return this._inspectAndAdvance(updated);
  }

  async analyzeLegacyRecovery(jobId) {
    const job = await this.storage.getSyncJob();
    if (!job || job.jobId !== jobId || job.status !== JOB_STATES.AWAITING_LEGACY_RECOVERY) {
      return { success: false, message: "No matching legacy recovery job." };
    }
    const analysis = await this.repo.analyzeLegacyRecovery({
      owner: job.owner,
      name: job.repoName,
      branch: job.branch,
      headSha: job.inspection?.headSha,
      discoveredSolutions: job.inspection?.discoveredSolutions || [],
    });
    if (!analysis.success) {
      return {
        success: false,
        job: await this._persistJob({
          ...job,
          status: JOB_STATES.FAILED,
          error: { code: analysis.errorCode, message: analysis.message },
        }),
      };
    }
    const updated = await this._persistJob({
      ...job,
      recoveryPreview: analysis,
    });
    return { success: true, job: updated };
  }

  async confirmLegacyRecovery(jobId, approved) {
    const job = await this.storage.getSyncJob();
    if (!job || job.jobId !== jobId || job.status !== JOB_STATES.AWAITING_LEGACY_RECOVERY) {
      return { success: false, message: "No matching legacy recovery request." };
    }
    if (!approved) {
      return this.cancelJob(jobId);
    }
    if (!job.recoveryPreview?.safeToRecover || !job.recoveryPreview?.proposedState) {
      return {
        success: false,
        message:
          "Safe automatic state reconstruction is not possible due to missing problem metadata. Restore .leetsync-state.json via Git history or LeetSync Desktop.",
      };
    }
    const updated = await this._persistJob({
      ...job,
      stateInitApproved: true,
      recoveredState: job.recoveryPreview.proposedState,
    });
    return this._inspectAndAdvance(updated);
  }

  async confirmOverwrite(jobId, approved) {
    const job = await this.storage.getSyncJob();
    if (!job || job.jobId !== jobId || job.status !== JOB_STATES.AWAITING_OVERWRITE) {
      return { success: false, message: "No matching overwrite confirmation request." };
    }
    if (!approved) {
      return this.cancelJob(jobId);
    }
    const updated = await this._persistJob({
      ...job,
      overwriteApproval: {
        approvedSolutionSha: job.inspection?.existingSolution?.sha || "",
        approvedReadmeSha: job.inspection?.existingProblemReadme?.sha || "",
        approvedHeadSha: job.inspection?.headSha || "",
        approvedAt: new Date().toISOString(),
      },
    });
    return this._advanceToExplanation(updated);
  }

  async _advanceToExplanation(job) {
    const prefs = await this.storage.getPreferences();
    const aiCreds = await this.storage.getAiCredentials();
    const draft = await this.storage.getExplanationDraft(this._draftKey(job.problemNumber, job.language));

    const aiConfigCheck = validateAiConfiguration({
      enabled: prefs.aiEnabled,
      provider: prefs.aiProvider,
      model: prefs.aiModel,
      apiKey: aiCreds.apiKey,
    });

    if (prefs.explanationMode === "ai_optional" && prefs.aiEnabled && aiConfigCheck.valid && aiConfigCheck.enabled) {
      job = await this._persistJob({ ...job, status: JOB_STATES.GENERATING_EXPLANATION, aiError: null });
      const aiRes = await generateAiExplanation({
        providerId: prefs.aiProvider,
        model: prefs.aiModel,
        apiKey: aiCreds.apiKey,
        input: {
          problemNumber: job.extraction.metadata.problemNumber,
          problemTitle: job.extraction.metadata.problemTitle,
          difficulty: job.extraction.metadata.difficulty,
          isPaidOnly: job.extraction.metadata.isPaidOnly,
          problemStatement: job.extraction.metadata.problemStatement,
          language: job.language,
          languageDisplay: job.extraction.languageDisplay,
          codeSource: job.extraction.codeSource,
          sourceCode: job.extraction.sourceCode,
        },
        fetchImpl: this._aiFetch,
      });

      if (!aiRes.success) {
        const paused = await this._persistJob({
          ...job,
          status: JOB_STATES.AWAITING_MANUAL_EXPLANATION,
          aiError: { code: aiRes.errorCode, message: aiRes.message },
          explanation: draft || { approach: "", timeComplexity: "", spaceComplexity: "", notes: "" },
        });
        return { success: true, job: paused };
      }

      if (prefs.reviewAiBeforePush) {
        const paused = await this._persistJob({
          ...job,
          status: JOB_STATES.AWAITING_EXPLANATION_REVIEW,
          explanation: aiRes.explanation,
          aiError: null,
        });
        return { success: true, job: paused };
      }

      return this._publishWithRetries(job, aiRes.explanation);
    }

    const paused = await this._persistJob({
      ...job,
      status: JOB_STATES.AWAITING_MANUAL_EXPLANATION,
      explanation: draft || { approach: "", timeComplexity: "", spaceComplexity: "", notes: "" },
      aiError: null,
    });
    return { success: true, job: paused };
  }

  async retryAiExplanation(jobId) {
    const job = await this.storage.getSyncJob();
    if (!job || job.jobId !== jobId) {
      return { success: false, message: "Sync job not found." };
    }
    return this._advanceToExplanation(job);
  }

  async submitExplanation(jobId, explanation) {
    const job = await this.storage.getSyncJob();
    if (
      !job ||
      job.jobId !== jobId ||
      ![JOB_STATES.AWAITING_MANUAL_EXPLANATION, JOB_STATES.AWAITING_EXPLANATION_REVIEW].includes(job.status)
    ) {
      return { success: false, message: "Sync job is not awaiting explanation input." };
    }

    const clean = {
      approach: String(explanation?.approach || "").trim(),
      timeComplexity: String(explanation?.timeComplexity || "").trim(),
      spaceComplexity: String(explanation?.spaceComplexity || "").trim(),
      notes: String(explanation?.notes || "").trim(),
    };

    if (!clean.approach) {
      return { success: false, errorCode: "VALIDATION_ERROR", message: "Solution approach explanation is required." };
    }

    await this.storage.saveExplanationDraft(this._draftKey(job.problemNumber, job.language), clean);
    return this._publishWithRetries(job, clean);
  }

  async _publishWithRetries(job, explanation) {
    // Verify job target still matches active account, repository, and branch before publishing
    const auth = await this.storage.getAuth();
    if (!isJobTargetValid(job, auth)) {
      const failed = await this._persistJob({
        ...job,
        status: JOB_STATES.FAILED,
        error: {
          code: "STALE_JOB_TARGET",
          message: "Your GitHub account, selected repository, or branch changed since this sync started. Start a fresh sync.",
        },
      });
      return { success: false, job: failed };
    }

    // Revalidate GitHub App installation access before publishing commits
    if (job.installationId !== null && typeof this.repo.verifyInstallationAccess === "function") {
      const accessCheck = await this.repo.verifyInstallationAccess(job.owner, job.repoName);
      if (!accessCheck.success) {
        const failed = await this._persistJob({
          ...job,
          status: JOB_STATES.FAILED,
          error: {
            code: accessCheck.errorCode || "REPO_ACCESS_REVOKED",
            message: accessCheck.message,
          },
        });
        return { success: false, job: failed };
      }
    }

    let currentJob = await this._persistJob({
      ...job,
      status: JOB_STATES.PREPARING_COMMIT,
      explanation,
    });

    for (let attempt = 0; attempt <= MAX_CONCURRENCY_RETRIES; attempt += 1) {
      const inspection = currentJob.inspection;
      const baseState = inspection.state || currentJob.recoveredState || emptyState();
      const syncCase = detectSyncCase(currentJob.problemNumber, currentJob.language, baseState);
      const syncedAt = utcNowIso();

      let nextState;
      if (syncCase === "A") {
        nextState = applySyncCaseA(
          {
            problem_number: currentJob.problemNumber,
            problem_slug: currentJob.problemSlug,
            problem_title: currentJob.extraction.metadata.problemTitle,
            difficulty: currentJob.extraction.metadata.difficulty,
            languages: [currentJob.language],
            folder_name: currentJob.paths.folderName,
            last_synced: syncedAt,
            notes: explanation.notes || "",
          },
          baseState,
          syncedAt
        );
      } else if (syncCase === "B") {
        nextState = applySyncCaseB(currentJob.problemNumber, currentJob.language, explanation.notes || "", baseState, syncedAt);
      } else {
        nextState = applySyncCaseC(currentJob.problemNumber, currentJob.language, baseState, syncedAt, explanation.notes || "");
      }

      const problemEntry = nextState.problems[String(currentJob.problemNumber)];
      const problemReadme = generateProblemReadme({
        metadata: currentJob.extraction.metadata,
        language: currentJob.language,
        allLanguages: problemEntry.languages,
        codeSource: currentJob.extraction.codeSource,
        submissionStatus: currentJob.extraction.submissionStatus,
        explanation,
        existingReadme: inspection.existingProblemReadme?.content || "",
      });

      const rootReadme = generateRepoReadme(nextState, inspection.existingRootReadme || "");
      const stateContent = serializeState(nextState);

      const files = [
        { path: currentJob.paths.solutionPath, content: currentJob.extraction.sourceCode },
        { path: currentJob.paths.readmePath, content: problemReadme },
        { path: STATE_FILE_NAME, content: stateContent },
        { path: "README.md", content: rootReadme },
      ];

      if (!inspection.hasIdentityFile) {
        files.push({
          path: IDENTITY_FILE_NAME,
          content: '{\n  "version": 1,\n  "created_by": "LeetSync"\n}\n',
        });
      }

      currentJob = await this._persistJob({ ...currentJob, status: JOB_STATES.PUBLISHING });

      const pubRes = await this.repo.publishAtomicCommit({
        owner: currentJob.owner,
        name: currentJob.repoName,
        branch: currentJob.branch,
        expectedHeadSha: inspection.headSha,
        baseTreeSha: inspection.baseTreeSha,
        files,
        commitMessage: buildCommitMessage(currentJob.problemNumber, currentJob.extraction.metadata.problemTitle),
      });

      if (pubRes.success) {
        await this.storage.clearExplanationDraft(this._draftKey(currentJob.problemNumber, currentJob.language));
        const completed = await this._persistJob({
          ...currentJob,
          status: JOB_STATES.COMPLETED,
          result: {
            skippedNoop: false,
            syncCase,
            commitSha: pubRes.commitSha,
            commitUrl: pubRes.commitUrl,
            solutionUrl: `https://github.com/${currentJob.owner}/${currentJob.repoName}/blob/${currentJob.branch}/${currentJob.paths.solutionPath}`,
            readmeUrl: `https://github.com/${currentJob.owner}/${currentJob.repoName}/blob/${currentJob.branch}/${currentJob.paths.readmePath}`,
            recoveredFromAmbiguousUpdate: Boolean(pubRes.recoveredFromAmbiguousUpdate),
          },
        });
        return { success: true, job: completed };
      }

      if (pubRes.errorCode === "BRANCH_CONFLICT" && attempt < MAX_CONCURRENCY_RETRIES) {
        const refreshed = await this.repo.inspectRepositoryAtRevision({
          owner: currentJob.owner,
          name: currentJob.repoName,
          branch: currentJob.branch,
          solutionPath: currentJob.paths.solutionPath,
          readmePath: currentJob.paths.readmePath,
        });
        if (!refreshed.success) {
          const failed = await this._persistJob({
            ...currentJob,
            status: JOB_STATES.FAILED,
            error: { code: refreshed.errorCode, message: refreshed.message },
          });
          return { success: false, job: failed };
        }

        // If the target solution OR problem README changed on remote, require fresh overwrite approval
        const prevSolSha = currentJob.inspection?.existingSolution?.sha || "";
        const newSolSha = refreshed.existingSolution?.sha || "";
        const prevReadmeSha = currentJob.inspection?.existingProblemReadme?.sha || "";
        const newReadmeSha = refreshed.existingProblemReadme?.sha || "";
        if (
          (refreshed.existingSolution?.exists && newSolSha !== prevSolSha) ||
          (refreshed.existingProblemReadme?.exists && newReadmeSha !== prevReadmeSha)
        ) {
          const paused = await this._persistJob({
            ...currentJob,
            status: JOB_STATES.AWAITING_OVERWRITE,
            inspection: refreshed,
            overwriteApproval: null,
          });
          return { success: true, job: paused };
        }

        currentJob = await this._persistJob({ ...currentJob, inspection: refreshed });
        continue;
      }

      const failed = await this._persistJob({
        ...currentJob,
        status: JOB_STATES.FAILED,
        error: { code: pubRes.errorCode, message: pubRes.message },
      });
      return { success: false, job: failed };
    }

    const failed = await this._persistJob({
      ...currentJob,
      status: JOB_STATES.FAILED,
      error: {
        code: "CONCURRENCY_RETRY_EXHAUSTED",
        message: "Repository branch changed repeatedly during synchronization. Please retry.",
      },
    });
    return { success: false, job: failed };
  }
}
