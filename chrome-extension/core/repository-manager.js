/**
 * @fileoverview GitHub repository listing, creation, branch detection, and
 * LeetSync repository detection (Phase 18 — no solution pushing).
 */

import { IDENTITY_FILE_NAME, STATE_FILE_NAME } from "./contracts.js";

const GITHUB_API_BASE = "https://api.github.com";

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
}
