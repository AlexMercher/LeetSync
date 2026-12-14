/**
 * @fileoverview GitHub repository listing, creation, branch detection, and
 * LeetSync repository detection (Phase 18 — no solution pushing).
 */

import { IDENTITY_FILE_NAME, STATE_FILE_NAME } from "./contracts.js";
import { parseState } from "./state-manager.js";

const GITHUB_API_BASE = "https://api.github.com";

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
    if (!repo || !repo.owner || !repo.name) {
      return { success: false, message: "Invalid repository selection." };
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
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status} reading ${filePath}`);
    }
    const data = await resp.json();
    const content = data.encoding === "base64" ? decodeUtf8Base64(data.content) : String(data.content || "");
    return { exists: true, content, sha: data.sha || null };
  }

  /**
   * Inspects target repository at a consistent commit revision (headSha).
   * Classifies repository as:
   *   - "empty_repo"
   *   - "compatible_leetsync"
   *   - "non_empty_uninitialized"
   *   - "invalid_state"
   */
  async inspectRepositoryAtRevision({ owner, name, branch, solutionPath, readmePath }) {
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
      const refResp = await this._fetch(
        `${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/ref/heads/${encBranch}`,
        { headers: this._headers(token) }
      );

      if (refResp.status === 401) {
        return { success: false, errorCode: "REVOKED_OR_EXPIRED", message: "GitHub authorization expired or revoked." };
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
          errorCode: "REF_READ_FAILED",
          message: `Failed to read branch '${branch}' (HTTP ${refResp.status}).`,
        };
      }

      const refData = await refResp.json();
      const headSha = refData?.object?.sha;
      if (!headSha) {
        return { success: false, errorCode: "REF_INVALID", message: "Branch reference missing commit SHA." };
      }

      const commitResp = await this._fetch(
        `${GITHUB_API_BASE}/repos/${encOwner}/${encRepo}/git/commits/${headSha}`,
        { headers: this._headers(token) }
      );
      if (!commitResp.ok) {
        return { success: false, errorCode: "COMMIT_READ_FAILED", message: `Failed to read HEAD commit (HTTP ${commitResp.status}).` };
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

      if (!stateFile.exists) {
        return {
          success: false,
          repoStatus: "invalid_state",
          errorCode: "STATE_FILE_MISSING",
          message: `Repository has ${IDENTITY_FILE_NAME} but is missing ${STATE_FILE_NAME}. Refusing to overwrite repository state.`,
        };
      }

      const parsedState = parseState(stateFile.content);
      if (!parsedState.success) {
        return {
          success: false,
          repoStatus: "invalid_state",
          errorCode: parsedState.errorCode,
          message: parsedState.message,
        };
      }

      return {
        success: true,
        repoStatus: "compatible_leetsync",
        headSha,
        baseTreeSha,
        hasIdentityFile: identityFile.exists,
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
        errorCode: "NETWORK_ERROR",
        message: `Error inspecting repository: ${err.message}`,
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
