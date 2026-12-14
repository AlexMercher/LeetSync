import { MESSAGE_TYPES } from "../utils/messaging.js";
import { listAiProviders } from "../ai/provider.js";
import { resolveGitHubClientId } from "../core/oauth-config.js";

const statusBanner = document.getElementById("status-banner");
const ghAccount = document.getElementById("gh-account");
const ghRepo = document.getElementById("gh-repo");
const ghBranch = document.getElementById("gh-branch");
const ghClientId = document.getElementById("gh-client-id");
const ghSignInBox = document.getElementById("gh-signin-box");
const ghConnectedActions = document.getElementById("gh-connected-actions");
const deviceFlowBox = document.getElementById("device-flow-box");
const deviceUri = document.getElementById("device-uri");
const deviceCode = document.getElementById("device-code");

const repoPicker = document.getElementById("repo-picker");
const repoSelect = document.getElementById("repo-select");
const branchInput = document.getElementById("branch-input");
const leetsyncRepoBadge = document.getElementById("leetsync-repo-badge");

const prefCodeSource = document.getElementById("pref-code-source");
const prefExplanationMode = document.getElementById("pref-explanation-mode");
const prefReviewAi = document.getElementById("pref-review-ai");

const aiEnabled = document.getElementById("ai-enabled");
const aiProvider = document.getElementById("ai-provider");
const aiModel = document.getElementById("ai-model");
const aiApiKey = document.getElementById("ai-api-key");
const aiKeyStatus = document.getElementById("ai-key-status");

let loadedRepos = [];

function showBanner(message, isError = false) {
  statusBanner.textContent = message;
  statusBanner.className = isError ? "banner banner-error" : "banner banner-success";
}

function populateProviders() {
  const providers = listAiProviders();
  for (const p of providers) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.displayName;
    aiProvider.appendChild(opt);
  }
}

async function refreshStatus() {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.GET_STATUS });
  if (!resp?.success || !resp.status) {
    const oauthModeEl = document.getElementById("gh-oauth-mode");
    if (oauthModeEl) oauthModeEl.textContent = resp?.message || "Failed to load OAuth status.";
    showBanner(resp?.message || "Failed to load extension status.", true);
    return;
  }
  const { auth, preferences, ai } = resp.status;

  ghClientId.value = preferences.githubClientId || "";
  const oauthResolved = resolveGitHubClientId(preferences.githubClientId || "");
  const oauthModeEl = document.getElementById("gh-oauth-mode");
  if (oauthModeEl) {
    oauthModeEl.textContent =
      oauthResolved.mode === "production"
        ? "Production (Built-in Client ID)"
        : oauthResolved.mode === "development_override"
          ? "Development Override"
          : "Unconfigured (Enter Development Client ID)";
  }

  if (auth.isConnected && auth.user) {
    ghAccount.textContent = `@${auth.user.login}`;
    ghSignInBox.classList.add("hidden");
    ghConnectedActions.classList.remove("hidden");
  } else {
    ghAccount.textContent = "Not connected";
    ghSignInBox.classList.remove("hidden");
    ghConnectedActions.classList.add("hidden");
  }

  if (auth.deviceFlow) {
    deviceUri.href = auth.deviceFlow.verificationUri;
    deviceUri.textContent = auth.deviceFlow.verificationUri;
    deviceCode.textContent = auth.deviceFlow.userCode;
    deviceFlowBox.classList.remove("hidden");
  } else {
    deviceFlowBox.classList.add("hidden");
  }

  if (auth.selectedRepo) {
    ghRepo.textContent = auth.selectedRepo.fullName + (auth.selectedRepo.isPrivate ? " (Private)" : "");
    ghBranch.textContent = auth.selectedRepo.selectedBranch || auth.selectedRepo.defaultBranch;
  } else {
    ghRepo.textContent = "None selected";
    ghBranch.textContent = "—";
  }

  prefCodeSource.value = preferences.codeSource;
  prefExplanationMode.value = preferences.explanationMode;
  prefReviewAi.checked = Boolean(preferences.reviewAiBeforePush);

  aiEnabled.checked = Boolean(ai.enabled);
  aiProvider.value = ai.provider || "";
  aiModel.value = ai.model || "";
  aiKeyStatus.textContent = ai.hasApiKey ? `Saved (${ai.keyProvider || "configured"})` : "Not saved";
}

document.getElementById("btn-open-onboarding").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: MESSAGE_TYPES.OPEN_ONBOARDING });
});

document.getElementById("btn-gh-signin").addEventListener("click", async () => {
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.START_GITHUB_DEVICE_FLOW,
    payload: { clientId: ghClientId.value },
  });
  if (!resp?.success) {
    showBanner(resp?.message || "Failed to start GitHub sign-in.", true);
    return;
  }
  showBanner("Device code generated. Authorize on GitHub, then click Check Authorization.");
  await refreshStatus();
});

document.getElementById("btn-poll-device").addEventListener("click", async () => {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.POLL_GITHUB_DEVICE_FLOW });
  if (!resp?.success) {
    showBanner(resp?.message || "Authorization still pending.", resp?.status !== "authorization_pending");
    await refreshStatus();
    return;
  }
  showBanner(`Connected to GitHub as @${resp.user.login}.`);
  await refreshStatus();
});

document.getElementById("btn-cancel-device").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.CANCEL_GITHUB_DEVICE_FLOW });
  await refreshStatus();
});

document.getElementById("btn-validate-token").addEventListener("click", async () => {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.VALIDATE_GITHUB_TOKEN });
  showBanner(resp?.success ? `Token valid for @${resp.user.login}.` : resp?.message || "Token invalid.", !resp?.success);
  await refreshStatus();
});

document.getElementById("btn-signout").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.SIGN_OUT_GITHUB });
  repoPicker.classList.add("hidden");
  showBanner("Signed out of GitHub.");
  await refreshStatus();
});

document.getElementById("btn-load-repos").addEventListener("click", async () => {
  repoPicker.classList.remove("hidden");
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.LIST_GITHUB_REPOS,
    payload: { fetchAll: true },
  });
  if (!resp?.success) {
    showBanner(resp?.message || "Failed to load repositories.", true);
    return;
  }
  loadedRepos = resp.repos;
  repoSelect.innerHTML = "";
  for (const r of loadedRepos) {
    const opt = document.createElement("option");
    opt.value = r.fullName;
    opt.textContent = `${r.fullName}${r.isPrivate ? " (private)" : ""}`;
    repoSelect.appendChild(opt);
  }
  if (loadedRepos[0]) {
    branchInput.value = loadedRepos[0].defaultBranch;
  }
});

repoSelect.addEventListener("change", () => {
  const found = loadedRepos.find((r) => r.fullName === repoSelect.value);
  if (found) {
    branchInput.value = found.defaultBranch;
  }
});

document.getElementById("btn-save-repo").addEventListener("click", async () => {
  const found = loadedRepos.find((r) => r.fullName === repoSelect.value);
  if (!found) {
    showBanner("Select a repository from the list.", true);
    return;
  }
  const branch = branchInput.value.trim() || found.defaultBranch;
  const check = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CHECK_LEETSYNC_REPO,
    payload: { owner: found.owner, name: found.name, branch },
  });
  const isLeetSyncRepo = Boolean(check?.success && check.isLeetSyncRepo);
  leetsyncRepoBadge.textContent = isLeetSyncRepo
    ? "Existing LeetSync repository detected (.leetsync.json / .leetsync-state.json)."
    : "New repository (will initialize LeetSync files in Phase 19).";

  await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SELECT_GITHUB_REPO,
    payload: { repo: { ...found, selectedBranch: branch, isLeetSyncRepo } },
  });
  showBanner(`Selected repository ${found.fullName} (${branch}).`);
  await refreshStatus();
});

document.getElementById("btn-create-repo").addEventListener("click", async () => {
  const name = document.getElementById("new-repo-name").value.trim();
  const isPrivate = document.getElementById("new-repo-private").checked;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CREATE_GITHUB_REPO,
    payload: { name, isPrivate, autoInit: true },
  });
  if (!resp?.success) {
    showBanner(resp?.message || "Failed to create repository.", true);
    return;
  }
  showBanner(`Created and selected ${resp.repo.fullName}.`);
  await refreshStatus();
});

document.getElementById("btn-save-prefs").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SAVE_PREFERENCES,
    payload: {
      codeSource: prefCodeSource.value,
      explanationMode: prefExplanationMode.value,
      reviewAiBeforePush: prefReviewAi.checked,
    },
  });
  showBanner("Preferences saved.");
});

aiProvider.addEventListener("change", () => {
  const match = listAiProviders().find((p) => p.id === aiProvider.value);
  if (match && !aiModel.value.trim()) {
    aiModel.value = match.defaultModel;
  }
});

document.getElementById("btn-save-ai").addEventListener("click", async () => {
  const selectedProvider = listAiProviders().find((p) => p.id === aiProvider.value);
  if (aiEnabled.checked && selectedProvider && chrome.permissions?.request) {
    const granted = await chrome.permissions.request({
      origins: [selectedProvider.originPermission],
    });
    if (!granted) {
      showBanner(`Permission for ${selectedProvider.displayName} API was declined.`, true);
      return;
    }
  }
  await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SAVE_PREFERENCES,
    payload: {
      aiEnabled: aiEnabled.checked,
      aiProvider: aiProvider.value,
      aiModel: aiModel.value.trim(),
    },
  });
  if (aiApiKey.value.trim()) {
    await chrome.runtime.sendMessage({
      type: MESSAGE_TYPES.SAVE_AI_CREDENTIALS,
      payload: { provider: aiProvider.value, apiKey: aiApiKey.value },
    });
    aiApiKey.value = "";
  }
  showBanner("AI configuration saved locally (no data sent in Phase 18).");
  await refreshStatus();
});

document.getElementById("btn-clear-ai").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.CLEAR_AI_CREDENTIALS });
  aiApiKey.value = "";
  showBanner("Saved AI API key removed.");
  await refreshStatus();
});

populateProviders();
refreshStatus();
