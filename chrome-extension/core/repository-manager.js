/**
 * @fileoverview GitHub repository listing, creation, branch detection, and
 * LeetSync repository detection (Phase 18 — no solution pushing).
 */

import { IDENTITY_FILE_NAME, STATE_FILE_NAME, VALID_DIFFICULTIES } from "./contracts.js";
import { emptyState, parseState } from "./state-manager.js";

const GITHUB_API_BASE = "https://api.github.com";
const EXT_TO_LANG = Object.freeze({
  cpp: "cpp",
  py: "python",
  java: "java",
  js: "javascript",
  cs: "csharp",
});
const SOLUTION_TREE_REGEX = /^(\d{4,})-([a-z0-9][a-z0-9-]*)\/solution\.(cpp|py|java|js|cs)$/;

export function encodeUtf8Base64(text) {
  const bytes = new TextEncoder().encode(String(text ?? ""));
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

export function decodeUtf8Base64(b64) {
  const clean = String(b64 || "").replace(/\s+/g, "");
  const binary = atob(clean);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new TextDecoder("utf-8").decode(bytes);
}

export class RepositoryManager {
  /**
   * @param {import('../storage/storage-manager.js').StorageManager} storageManager
   * @param {typeof fetch} [fetchImpl]
   */
  constructor(storageManager, fetchImpl = null) {
    this.storage = storageManager;
    this._fetch = fetchImpl || globalThis.fetch.bind(globalThis);
  }

  async _requireToken() {
    const auth = await this.storage.getAuth();
    if (!auth.accessToken) {
      throw new Error("UNAUTHENTICATED");
    }
    return auth.accessToken;
  }

  _headers(token) {
    return {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
    };
  }

  /**
   * Lists repositories accessible to the authenticated user with pagination.
   * Includes private repositories where authorized.
   *
   * @param {{ page?: number, perPage?: number, fetchAll?: boolean }} [options]
   */
  async listRepositories(options = {}) {
    let token;
    try {
      token = await this._requireToken();
    } catch {
      return { success: false, message: "Sign in to GitHub first.", repos: [] };
    }

    const perPage = Math.min(100, Math.max(1, Number(options.perPage) || 50));
    const startPage = Math.max(1, Number(options.page) || 1);
    const fetchAll = Boolean(options.fetchAll);

    const repos = [];
    let page = startPage;
    let hasNext = false;

    try {
      while (true) {
        const url = `${GITHUB_API_BASE}/user/repos?sort=updated&affiliation=owner,collaborator&per_page=${perPage}&page=${page}`;
        const response = await this._fetch(url, { headers: this._headers(token) });

        if (response.status === 401) {
          return {
            success: false,
            errorCode: "REVOKED_OR_EXPIRED",
            message: "GitHub authorization expired or was revoked. Please sign in again.",
            repos: [],
          };
        }

        if (!response.ok) {
          return {
            success: false,
            errorCode: "GITHUB_API_ERROR",
            message: `Failed to list repositories (HTTP ${response.status}).`,
            repos: [],
          };
        }

        const items = await response.json();
        for (const item of items) {
          repos.push({
            id: item.id,
            fullName: item.full_name,
            owner: item.owner?.login || "",
            name: item.name,
            isPrivate: Boolean(item.private),
            defaultBranch: item.default_branch || "main",
            htmlUrl: item.html_url || "",
            canPush: item.permissions ? Boolean(item.permissions.push || item.permissions.admin || item.permissions.maintain) : true,
          });
        }

        const linkHeader = response.headers?.get?.("link") || "";
        hasNext = linkHeader.includes('rel="next"');

        if (!fetchAll || !hasNext || items.length < perPage) {
          break;
        }
        page += 1;
      }

      return {
        success: true,
        repos,
        page,
        hasNext,
      };
    } catch (err) {
      return {
        success: false,
        errorCode: "NETWORK_ERROR",
        message: `Network error listing repositories: ${err.message}`,
        repos: [],
      };
    }
  }

  /**
   * Creates a new GitHub repository for the authenticated user.
   * @param {{ name: string, description?: string, isPrivate?: boolean, autoInit?: boolean }} params
   */
  async createRepository({ name, description = "LeetCode solutions synced with LeetSync", isPrivate = true, autoInit = true }) {
    let token;
    try {
      token = await this._requireToken();
    } catch {
      return { success: false, message: "Sign in to GitHub first." };
    }

    const cleanName = typeof name === "string" ? name.trim() : "";
    if (!cleanName || !/^[a-zA-Z0-9._-]+$/.test(cleanName)) {
      return {
        success: false,
        errorCode: "INVALID_REPO_NAME",
        message: "Repository name must contain only letters, numbers, '.', '_', or '-'.",
      };
    }

    try {
      const response = await this._fetch(`${GITHUB_API_BASE}/user/repos`, {
        method: "POST",
        headers: {
          ...this._headers(token),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          name: cleanName,
          description,
          private: Boolean(isPrivate),
          auto_init: Boolean(autoInit),
        }),
      });

      const data = await response.json().catch(() => ({}));
      if (response.status === 401) {
        return {
          success: false,
          errorCode: "REVOKED_OR_EXPIRED",
          message: "GitHub authorization expired or was revoked. Please sign in again.",
        };
      }

      if (!response.ok) {
        const msg =
          data.errors?.[0]?.message || data.message || `Failed to create repository (HTTP ${response.status}).`;
        return { success: false, errorCode: "CREATE_FAILED", message: msg };
      }

      const repo = {
        id: data.id,
        fullName: data.full_name,
        owner: data.owner?.login || "",
        name: data.name,
        isPrivate: Boolean(data.private),
        defaultBranch: data.default_branch || "main",
        selectedBranch: data.default_branch || "main",
        htmlUrl: data.html_url || "",
        isLeetSyncRepo: false,
      };

      await this.selectRepository(repo);
      return { success: true, repo };
    } catch (err) {
      return {
        success: false,
        errorCode: "NETWORK_ERROR",
        message: `Network error creating repository: ${err.message}`,
      };
    }
  }

  /**
   * Checks whether a repository already contains LeetSync marker files
   * (.leetsync.json and/or .leetsync-state.json) and detects default branch.
   *
   * @param {string} owner
   * @param {string} repoName
   * @param {string} [branch]
   */
  async detectLeetSyncRepository(owner, repoName, branch = "") {
    let token;
    try {
      token = await this._requireToken();
    } catch {
      return { success: false, message: "Sign in to GitHub first." };
    }

    try {
      const repoResp = await this._fetch(`${GITHUB_API_BASE}/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repoName)}`, {
        headers: this._headers(token),
      });

      if (!repoResp.ok) {
        return {
          success: false,
          message: `Unable to inspect repository ${owner}/${repoName} (HTTP ${repoResp.status}).`,
        };
      }

      const repoData = await repoResp.json();
      if (repoData.permissions && !repoData.permissions.push && !repoData.permissions.admin && !repoData.permissions.maintain) {
        return {
          success: false,
          errorCode: "INSUFFICIENT_REPO_PERMISSIONS",
          message: `Authenticated GitHub user does not have push/write permission for ${owner}/${name}.`,
        };
      }
      const targetBranch = branch || repoData.default_branch || "main";

      const [identityExists, stateExists] = await Promise.all([
        this._fileExists(token, owner, repoName, IDENTITY_FILE_NAME, targetBranch),
        this._fileExists(token, owner, repoName, STATE_FILE_NAME, targetBranch),
      ]);

      return {
        success: true,
        defaultBranch: repoData.default_branch || "main",
        checkedBranch: targetBranch,
        hasIdentityFile: identityExists,
        hasStateFile: stateExists,
        isLeetSyncRepo: identityExists || stateExists,
      };
    } catch (err) {
      return {
        success: false,
        message: `Error checking LeetSync repository markers: ${err.message}`,
      };
    }
  }

  async _fileExists(token, owner, repoName, path, ref) {
    const url = `${GITHUB_API_BASE}/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repoName)}/contents/${encodeURIComponent(path)}?ref=${encodeURIComponent(ref)}`;
    const resp = await this._fetch(url, { headers: this._headers(token) });
    return resp.status === 200;
  }

  /**
   * Persists the selected repository and branch in storage.
   * @param {{ fullName: string, owner: string, name: string, defaultBranch?: string, selectedBranch?: string, isPrivate?: boolean, isLeetSyncRepo?: boolean }} repo
   */
  async selectRepository(repo) {
    try {
      await this._requireToken();
    } catch {
      return { success: false, errorCode: "UNAUTHENTICATED", message: "Sign in to GitHub before selecting a repository." };
    }

    if (!repo || !repo.owner || !repo.name) {
      return { success: false, message: "Invalid repository selection." };
    }
    if (repo.canPush === false) {
      return {
        success: false,
        errorCode: "INSUFFICIENT_REPO_PERMISSIONS",
        message: `You do not have write permission to ${repo.fullName || `${repo.owner}/${repo.name}`}.`,
      };
    }

    const defaultBranch = repo.defaultBranch || "main";
    const selected = {
      fullName: repo.fullName || `${repo.owner}/${repo.name}`,
      owner: repo.owner,
      name: repo.name,
      defaultBranch,
      selectedBranch: repo.selectedBranch || defaultBranch,
      isPrivate: Boolean(repo.isPrivate),
      isLeetSyncRepo: Boolean(repo.isLeetSyncRepo),
    };

    await this.storage.saveAuth({ selectedRepo: selected });
    return { success: true, selectedRepo: selected };
  }

  /**
   * Reads a file's UTF-8 content at a specific commit/ref, or returns null if 404.
   */
  async readFileAtRef(token, owner, repoName, filePath, ref) {
    const encodedPath = filePath
      .split("/")
      .map((s) => encodeURIComponent(s))
      .join("/");
    const url = `${GITHUB_API_BASE}/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repoName)}/contents/${encodedPath}?ref=${encodeURIComponent(ref)}`;
    const resp = await this._fetch(url, { headers: this._headers(token) });
    if (resp.status === 404) {
      return { exists: false, content: null, sha: null };
    }
    if (resp.status === 401) {
      const err = new Error("GitHub authorization expired or revoked.");
      err.errorCode = "REVOKED_OR_EXPIRED";
      throw err;
    }
    if (resp.status === 403) {
      const err = new Error(`Permission denied or rate-limited reading ${filePath} (HTTP 403).`);
      err.errorCode = "PERMISSION_ERROR";
      throw err;
    }
    if (!resp.ok) {
      const err = new Error(`HTTP ${resp.status} reading ${filePath}`);
      err.errorCode = "GITHUB_API_ERROR";
      throw err;
    }
    const data = await resp.json();
    const content = data.encoding === "base64" ? decodeUtf8Base64(data.content) : String(data.content || "");
    return { exists: true, content, sha: data.sha || null };
  }

  _validateIdentityMarker(rawContent) {
    try {
      const parsed = JSON.parse(rawContent);
      return Boolean(
        parsed &&
          typeof parsed === "object" &&
          Number(parsed.version) === 1 &&
          parsed.created_by === "LeetSync"
      );
    } catch {
      return false;
    }
  }

  async _scanSolutionFilesInTree(token, owner, repoName, treeSha) {
    const url = `${GITHUB_API_BASE}/repos/${encodeURIComponent(owner)}/${encodeURIComponent(repoName)}/git/trees/${encodeURIComponent(treeSha)}?recursive=1`;
    const resp = await this._fetch(url, { headers: this._headers(token) });
    if (resp.status === 401) {
      const err = new Error("GitHub authorization expired or revoked.");
      err.errorCode = "REVOKED_OR_EXPIRED";
      throw err;
    }
    if (resp.status === 403) {
      const err = new Error("Permission denied or rate-limited inspecting repository tree.");
      err.errorCode = "PERMISSION_ERROR";
      throw err;
    }
    if (!resp.ok) {
      const err = new Error(`Failed to inspect repository tree (HTTP ${resp.status}).`);
      err.errorCode = "TREE_READ_FAILED";
      throw err;
    }
    const data = await resp.json();
    const entries = Array.isArray(data.tree) ? data.tree : [];
    const solutions = [];
    for (const item of entries) {
      if (item.type !== "blob" || typeof item.path !== "string") continue;
      const m = item.path.match(SOLUTION_TREE_REGEX);
      if (m) {
        solutions.push({
          path: item.path,
          folderName: `${m[1]}-${m[2]}`,
          problemNumber: Number.parseInt(m[1], 10),
          problemSlug: m[2],
          language: EXT_TO_LANG[m[3]],
          sha: item.sha || "",
        });
      }
    }
    return { solutions, truncated: Boolean(data.truncated) };
  }

  /**
   * Inspects target repository at a consistent commit revision (headSha) and
   * classifies it into one of the 9 explicit repository states (A-I).
   */
  async inspectRepositoryAtRevision({ owner, name, branch, solutionPath, readmePath }) {
    let token;
    try {
      token = await this._requireToken();
    } catch {
      return { success: false, repoStatus: "network_or_permission_error", errorCode: "UNAUTHENTICATED", message: "Sign in to GitHub first." };
    }

    const encOwner = encodeURIComponent(owner);
    const encRepo = encodeURIComponent(name);
    const encBranch = encodeURIComponent(branch);

    try {
      const refResp = await this._fetch(
        `${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/ref/heads/${encBranch}`,
        { headers: this._headers(token) }
      );

      if (refResp.status === 401) {
        return { success: false, repoStatus: "network_or_permission_error", errorCode: "REVOKED_OR_EXPIRED", message: "GitHub authorization expired or revoked." };
      }
      if (refResp.status === 403) {
        return { success: false, repoStatus: "network_or_permission_error", errorCode: "PERMISSION_ERROR", message: `Permission denied or rate-limited accessing ${owner}/${name}.` };
      }

      if (refResp.status === 404 || refResp.status === 409) {
        // Distinguish genuinely empty repo from a missing/deleted branch
        if (refResp.status === 404) {
          const branchesResp = await this._fetch(
            `${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/branches?per_page=1`,
            { headers: this._headers(token) }
          );
          if (branchesResp.ok) {
            const branchList = await branchesResp.json().catch(() => []);
            if (Array.isArray(branchList) && branchList.length > 0) {
              return {
                success: false,
                repoStatus: "network_or_permission_error",
                errorCode: "BRANCH_NOT_FOUND",
                message: `Branch '${branch}' does not exist in ${owner}/${name}. Update your selected branch in Settings.`,
              };
            }
          }
        }
        return {
          success: true,
          repoStatus: "empty_repo",
          headSha: null,
          baseTreeSha: null,
          hasIdentityFile: false,
          hasStateFile: false,
          hasRootReadme: false,
          state: null,
          existingRootReadme: "",
          existingSolution: { exists: false, content: null, sha: null },
          existingProblemReadme: { exists: false, content: null, sha: null },
        };
      }

      if (!refResp.ok) {
        return {
          success: false,
          repoStatus: "network_or_permission_error",
          errorCode: "REF_READ_FAILED",
          message: `Failed to read branch '${branch}' (HTTP ${refResp.status}).`,
        };
      }

      const refData = await refResp.json();
      const headSha = refData?.object?.sha;
      if (!headSha) {
        return { success: false, repoStatus: "network_or_permission_error", errorCode: "REF_INVALID", message: "Branch reference missing commit SHA." };
      }

      const commitResp = await this._fetch(
        `${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/commits/${headSha}`,
        { headers: this._headers(token) }
      );
      if (commitResp.status === 401 || commitResp.status === 403) {
        return { success: false, repoStatus: "network_or_permission_error", errorCode: "PERMISSION_ERROR", message: `Permission denied reading HEAD commit (HTTP ${commitResp.status}).` };
      }
      if (!commitResp.ok) {
        return { success: false, repoStatus: "network_or_permission_error", errorCode: "COMMIT_READ_FAILED", message: `Failed to read HEAD commit (HTTP ${commitResp.status}).` };
      }
      const commitData = await commitResp.json();
      const baseTreeSha = commitData?.tree?.sha;

      const [identityFile, stateFile, rootReadmeFile, existingSolution, existingProblemReadme] =
        await Promise.all([
          this.readFileAtRef(token, owner, name, IDENTITY_FILE_NAME, headSha),
          this.readFileAtRef(token, owner, name, STATE_FILE_NAME, headSha),
          this.readFileAtRef(token, owner, name, "README.md", headSha),
          solutionPath ? this.readFileAtRef(token, owner, name, solutionPath, headSha) : { exists: false, content: null, sha: null },
          readmePath ? this.readFileAtRef(token, owner, name, readmePath, headSha) : { exists: false, content: null, sha: null },
        ]);

      const validIdentity = identityFile.exists && this._validateIdentityMarker(identityFile.content);

      // State B: neither marker nor state file
      if (!identityFile.exists && !stateFile.exists) {
        return {
          success: true,
          repoStatus: "non_empty_uninitialized",
          headSha,
          baseTreeSha,
          hasIdentityFile: false,
          hasStateFile: false,
          hasRootReadme: rootReadmeFile.exists,
          state: null,
          existingRootReadme: rootReadmeFile.content || "",
          existingSolution,
          existingProblemReadme,
        };
      }

      // State D / E: marker exists, state file missing -> scan tree for existing solution files!
      if (identityFile.exists && !stateFile.exists) {
        if (!validIdentity) {
          return {
            success: false,
            repoStatus: "invalid_marker",
            errorCode: "INVALID_IDENTITY_MARKER",
            message: `${IDENTITY_FILE_NAME} exists but is not a valid LeetSync v1 marker. Refusing to overwrite repository.`,
          };
        }

        const scan = await this._scanSolutionFilesInTree(token, owner, name, baseTreeSha);
        const repoStatus = scan.solutions.length === 0 ? "incomplete_marker_only" : "legacy_missing_state";

        return {
          success: true,
          repoStatus,
          headSha,
          baseTreeSha,
          hasIdentityFile: true,
          hasStateFile: false,
          hasRootReadme: rootReadmeFile.exists,
          state: null,
          discoveredSolutions: scan.solutions,
          treeTruncated: scan.truncated,
          existingRootReadme: rootReadmeFile.content || "",
          existingSolution,
          existingProblemReadme,
        };
      }

      // State F / G: state file exists -> parse & validate schema strictly
      const parsedState = parseState(stateFile.content);
      if (!parsedState.success) {
        const repoStatus =
          parsedState.errorCode === "UNSUPPORTED_SCHEMA_VERSION"
            ? "unsupported_schema"
            : "malformed_state";
        return {
          success: false,
          repoStatus,
          errorCode: parsedState.errorCode,
          message: parsedState.message,
        };
      }

      // State H: state file valid, but .leetsync.json marker missing
      if (!identityFile.exists) {
        return {
          success: true,
          repoStatus: "missing_marker_has_state",
          headSha,
          baseTreeSha,
          hasIdentityFile: false,
          hasStateFile: true,
          hasRootReadme: rootReadmeFile.exists,
          state: parsedState.state,
          existingRootReadme: rootReadmeFile.content || "",
          existingSolution,
          existingProblemReadme,
        };
      }

      // State C: valid marker and valid state file
      return {
        success: true,
        repoStatus: "compatible_leetsync",
        headSha,
        baseTreeSha,
        hasIdentityFile: true,
        hasStateFile: true,
        hasRootReadme: rootReadmeFile.exists,
        state: parsedState.state,
        existingRootReadme: rootReadmeFile.content || "",
        existingSolution,
        existingProblemReadme,
      };
    } catch (err) {
      return {
        success: false,
        repoStatus: "network_or_permission_error",
        errorCode: err.errorCode || "NETWORK_ERROR",
        message: err.errorCode ? err.message : `Error inspecting repository: ${err.message}`,
      };
    }
  }

  /**
   * Analyzes a legacy/incomplete repository missing .leetsync-state.json:
   *   1. Checks Git commit history for a previously valid .leetsync-state.json.
   *   2. Otherwise inspects discovered problem folders and README.md metadata.
   * Never fabricates missing difficulty or synchronization dates.
   */
  async analyzeLegacyRecovery({ owner, name, branch, headSha, discoveredSolutions = [] }) {
    let token;
    try {
      token = await this._requireToken();
    } catch {
      return { success: false, errorCode: "UNAUTHENTICATED", message: "Sign in to GitHub first." };
    }

    try {
      // 1. Check Git history for a previous valid .leetsync-state.json
      const commitsUrl = `${GITHUB_API_BASE}/repos/${encodeURIComponent(owner)}/${encodeURIComponent(name)}/commits?path=${encodeURIComponent(STATE_FILE_NAME)}&sha=${encodeURIComponent(branch)}&per_page=5`;
      const commitsResp = await this._fetch(commitsUrl, { headers: this._headers(token) });
      if (commitsResp.ok) {
        const commits = await commitsResp.json().catch(() => []);
        for (const c of commits) {
          if (!c?.sha) continue;
          const histFile = await this.readFileAtRef(token, owner, name, STATE_FILE_NAME, c.sha);
          if (histFile.exists) {
            const parsed = parseState(histFile.content);
            if (parsed.success) {
              const histProblems = Object.values(parsed.state.problems || {});
              return {
                success: true,
                strategy: "git_history",
                safeToRecover: true,
                sourceCommitSha: c.sha,
                problemsDiscovered: histProblems.map((p) => ({
                  problemNumber: p.problem_number,
                  folderName: p.folder_name,
                  problemTitle: p.problem_title,
                  difficulty: p.difficulty,
                  languages: p.languages,
                  missingMetadata: [],
                })),
                solutionFiles: discoveredSolutions.map((s) => s.path),
                languageCounts: parsed.state.language_counts,
                difficultyCounts: {
                  Easy: parsed.state.easy_count,
                  Medium: parsed.state.medium_count,
                  Hard: parsed.state.hard_count,
                },
                missingOrAmbiguous: [],
                proposedState: parsed.state,
              };
            }
          }
        }
      }

      // 2. Reconstruct from discovered solution folders & their README.md files
      const byProblem = new Map();
      for (const sol of discoveredSolutions) {
        if (!byProblem.has(sol.problemNumber)) {
          byProblem.set(sol.problemNumber, {
            problemNumber: sol.problemNumber,
            problemSlug: sol.problemSlug,
            folderName: sol.folderName,
            languages: new Set(),
            files: [],
          });
        }
        const entry = byProblem.get(sol.problemNumber);
        entry.languages.add(sol.language);
        entry.files.push(sol.path);
      }

      const problemsDiscovered = [];
      const missingOrAmbiguous = [];
      const proposed = emptyState();
      const difficultyCounts = { Easy: 0, Medium: 0, Hard: 0, Unknown: 0 };

      for (const [, item] of [...byProblem.entries()].sort((a, b) => a[0] - b[0])) {
        const readmeFile = await this.readFileAtRef(
          token,
          owner,
          name,
          `${item.folderName}/README.md`,
          headSha
        );

        let problemTitle = "";
        let difficulty = "";
        let notes = "";
        const missing = [];

        if (readmeFile.exists && readmeFile.content) {
          const titleMatch = readmeFile.content.match(/^#\s+\d+\.\s+(.+)$/m);
          if (titleMatch) problemTitle = titleMatch[1].trim();
          const diffMatch = readmeFile.content.match(/Difficulty-(Easy|Medium|Hard)-/i);
          if (diffMatch) {
            difficulty = diffMatch[1].charAt(0).toUpperCase() + diffMatch[1].slice(1).toLowerCase();
          }
          const notesMatch = readmeFile.content.match(/## My Notes\s+([\s\S]*?)(?:\n---\n|\n\*Generated by LeetSync|$)/);
          if (notesMatch) notes = notesMatch[1].trim();
        } else {
          missing.push("README.md");
        }

        if (!problemTitle) missing.push("problemTitle");
        if (!VALID_DIFFICULTIES.includes(difficulty)) missing.push("difficulty");

        const langs = [...item.languages].sort();
        if (missing.length > 0) {
          missingOrAmbiguous.push(`${item.folderName} (missing: ${missing.join(", ")})`);
        }

        problemsDiscovered.push({
          problemNumber: item.problemNumber,
          folderName: item.folderName,
          problemTitle: problemTitle || "(Unavailable)",
          difficulty: difficulty || "Unknown",
          languages: langs,
          missingMetadata: missing,
        });

        if (VALID_DIFFICULTIES.includes(difficulty)) {
          difficultyCounts[difficulty] += 1;
          if (difficulty === "Easy") proposed.easy_count += 1;
          else if (difficulty === "Medium") proposed.medium_count += 1;
          else if (difficulty === "Hard") proposed.hard_count += 1;
        } else {
          difficultyCounts.Unknown += 1;
        }

        for (const l of langs) {
          proposed.language_counts[l] = (proposed.language_counts[l] || 0) + 1;
        }
        proposed.total_solved += 1;
        proposed.problems[String(item.problemNumber)] = {
          problem_number: item.problemNumber,
          problem_slug: item.problemSlug,
          problem_title: problemTitle,
          difficulty,
          languages: langs,
          folder_name: item.folderName,
          last_synced: "",
          notes,
        };
      }

      const safeToRecover = missingOrAmbiguous.length === 0 && problemsDiscovered.length > 0;
      return {
        success: true,
        strategy: safeToRecover ? "reconstructed_from_files" : "unrecoverable",
        safeToRecover,
        problemsDiscovered,
        solutionFiles: discoveredSolutions.map((s) => s.path),
        languageCounts: proposed.language_counts,
        difficultyCounts,
        missingOrAmbiguous,
        proposedState: safeToRecover ? proposed : null,
      };
    } catch (err) {
      return {
        success: false,
        errorCode: err.errorCode || "RECOVERY_ANALYSIS_FAILED",
        message: `Failed to analyze repository for recovery: ${err.message}`,
      };
    }
  }

  /**
   * Initializes a genuinely empty GitHub repository by creating .leetsync.json
   * via the Contents API so a branch ref exists for subsequent atomic Git Data API commits.
   */
  async bootstrapEmptyRepository({ owner, name, branch }) {
    let token;
    try {
      token = await this._requireToken();
    } catch {
      return { success: false, errorCode: "UNAUTHENTICATED", message: "Sign in to GitHub first." };
    }

    const identityContent = '{\n  "version": 1,\n  "created_by": "LeetSync"\n}\n';
    try {
      const resp = await this._fetch(
        `${GITHUB_API_BASE}/repos/${encodeURIComponent(owner)}/${encodeURIComponent(name)}/contents/${IDENTITY_FILE_NAME}`,
        {
          method: "PUT",
          headers: {
            ...this._headers(token),
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            message: "Initialize LeetSync repository",
            content: encodeUtf8Base64(identityContent),
            branch,
          }),
        }
      );

      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        return {
          success: false,
          errorCode: "BOOTSTRAP_FAILED",
          message: data.message || `Failed to initialize empty repository (HTTP ${resp.status}).`,
        };
      }

      return {
        success: true,
        commitSha: data?.commit?.sha || "",
        message: "Initialized empty repository with .leetsync.json.",
      };
    } catch (err) {
      return {
        success: false,
        errorCode: "NETWORK_ERROR",
        message: `Network error bootstrapping repository: ${err.message}`,
      };
    }
  }

  /**
   * Publishes multiple files in a single atomic commit using GitHub's Git Data API.
   * Never uses force-push. Handles branch conflicts, protected branches, and
   * ambiguous network failures after reference updates.
   */
  async publishAtomicCommit({ owner, name, branch, expectedHeadSha, baseTreeSha, files, commitMessage }) {
    let token;
    try {
      token = await this._requireToken();
    } catch {
      return { success: false, errorCode: "UNAUTHENTICATED", message: "Sign in to GitHub first." };
    }

    const encOwner = encodeURIComponent(owner);
    const encRepo = encodeURIComponent(name);
    const encBranch = encodeURIComponent(branch);

    try {
      // 1. Create blobs
      const treeEntries = [];
      for (const file of files) {
        const blobResp = await this._fetch(`${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/blobs`, {
          method: "POST",
          headers: { ...this._headers(token), "Content-Type": "application/json" },
          body: JSON.stringify({
            content: encodeUtf8Base64(file.content),
            encoding: "base64",
          }),
        });
        const blobData = await blobResp.json().catch(() => ({}));
        if (!blobResp.ok || !blobData.sha) {
          return {
            success: false,
            errorCode: "BLOB_CREATE_FAILED",
            message: blobData.message || `Failed to create Git blob for ${file.path}.`,
          };
        }
        treeEntries.push({
          path: file.path,
          mode: "100644",
          type: "blob",
          sha: blobData.sha,
        });
      }

      // 2. Create tree based on existing tree
      const treeResp = await this._fetch(`${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/trees`, {
        method: "POST",
        headers: { ...this._headers(token), "Content-Type": "application/json" },
        body: JSON.stringify({
          base_tree: baseTreeSha,
          tree: treeEntries,
        }),
      });
      const treeData = await treeResp.json().catch(() => ({}));
      if (!treeResp.ok || !treeData.sha) {
        return {
          success: false,
          errorCode: "TREE_CREATE_FAILED",
          message: treeData.message || "Failed to create Git tree.",
        };
      }

      // 3. Create commit
      const commitResp = await this._fetch(`${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/commits`, {
        method: "POST",
        headers: { ...this._headers(token), "Content-Type": "application/json" },
        body: JSON.stringify({
          message: commitMessage,
          tree: treeData.sha,
          parents: [expectedHeadSha],
        }),
      });
      const commitData = await commitResp.json().catch(() => ({}));
      if (!commitResp.ok || !commitData.sha) {
        return {
          success: false,
          errorCode: "COMMIT_CREATE_FAILED",
          message: commitData.message || "Failed to create Git commit.",
        };
      }

      const newCommitSha = commitData.sha;

      // 4. Update branch ref without force
      try {
        const patchResp = await this._fetch(
          `${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/refs/heads/${encBranch}`,
          {
            method: "PATCH",
            headers: { ...this._headers(token), "Content-Type": "application/json" },
            body: JSON.stringify({
              sha: newCommitSha,
              force: false,
            }),
          }
        );
        const patchData = await patchResp.json().catch(() => ({}));

        if (!patchResp.ok) {
          const msg = String(patchData.message || "");
          if (patchResp.status === 403 || /protected/i.test(msg)) {
            return {
              success: false,
              errorCode: "PROTECTED_BRANCH",
              message: `Branch '${branch}' is protected or write access was denied: ${msg}`,
            };
          }
          if (patchResp.status === 409 || patchResp.status === 422 || /fast[- ]forward|reference/i.test(msg)) {
            return {
              success: false,
              errorCode: "BRANCH_CONFLICT",
              message: `Branch '${branch}' was updated concurrently: ${msg}`,
            };
          }
          return {
            success: false,
            errorCode: "REF_UPDATE_FAILED",
            message: msg || `Failed to update branch '${branch}' (HTTP ${patchResp.status}).`,
          };
        }

        return {
          success: true,
          commitSha: newCommitSha,
          commitUrl: `https://github.com/${owner}/${name}/commit/${newCommitSha}`,
        };
      } catch (refErr) {
        // Ambiguous network error during PATCH ref: verify whether commit landed or is an ancestor of current HEAD
        try {
          const verifyResp = await this._fetch(
            `${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/ref/heads/${encBranch}`,
            { headers: this._headers(token) }
          );
          if (verifyResp.ok) {
            const verifyData = await verifyResp.json();
            const currentHead = verifyData?.object?.sha;
            if (currentHead === newCommitSha) {
              return {
                success: true,
                commitSha: newCommitSha,
                commitUrl: `https://github.com/${owner}/${name}/commit/${newCommitSha}`,
                recoveredFromAmbiguousUpdate: true,
              };
            }
            if (currentHead) {
              const cmpResp = await this._fetch(
                `${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/compare/${encodeURIComponent(newCommitSha)}...${encodeURIComponent(currentHead)}`,
                { headers: this._headers(token) }
              );
              if (cmpResp.ok) {
                const cmpData = await cmpResp.json();
                if (cmpData.status === "identical" || cmpData.status === "ahead") {
                  return {
                    success: true,
                    commitSha: newCommitSha,
                    commitUrl: `https://github.com/${owner}/${name}/commit/${newCommitSha}`,
                    recoveredFromAmbiguousUpdate: true,
                    ancestorOfHead: currentHead,
                  };
                }
                if (cmpData.status === "behind" || cmpData.status === "diverged") {
                  return {
                    success: false,
                    errorCode: "COMMIT_NOT_PUBLISHED",
                    commitSha: newCommitSha,
                    message: `Branch '${branch}' moved without publishing your commit. Please retry synchronization.`,
                  };
                }
              }
            }
          }
        } catch {
          // Verification itself failed; report ambiguous state without blind retry.
        }
        return {
          success: false,
          errorCode: "AMBIGUOUS_COMMIT_RESULT",
          commitSha: newCommitSha,
          message: `Network interrupted while updating branch '${branch}' (${refErr.message}). Verify repository state before retrying.`,
        };
      }
    } catch (err) {
      return {
        success: false,
        errorCode: "NETWORK_ERROR",
        message: `Network error during GitHub synchronization: ${err.message}`,
      };
    }
  }
}
