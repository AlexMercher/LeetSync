import { MESSAGE_TYPES } from "../utils/messaging.js";
import { listAiProviders } from "../ai/provider.js";
import { resolveGitHubAppConfig } from "../core/oauth-config.js";

const banner = document.getElementById("ob-banner");
const clientIdInput = document.getElementById("ob-client-id");
const installUrlInput = document.getElementById("ob-install-url");
const installAppLink = document.getElementById("ob-install-app-link");
const startFlowBtn = document.getElementById("ob-start-flow");
const next1Btn = document.getElementById("ob-next-1");
const next2Btn = document.getElementById("ob-next-2");
const oauthModeEl = document.getElementById("ob-oauth-mode");
const pollStatusEl = document.getElementById("ob-poll-status");

let cachedRepos = [];
let pollTimer = null;
let currentStatus = null;

function showBanner(msg, isError = false) {
  banner.textContent = msg;
  banner.className = isError ? "banner banner-error" : "banner banner-success";
}

function stopPolling() {
  if (pollTimer !== null) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

function updateOAuthReadiness() {
  const resolved = resolveGitHubAppConfig({
    customClientId: clientIdInput.value,
    customInstallUrl: installUrlInput?.value || "",
  });
  if (installAppLink) {
    installAppLink.href = resolved.installUrl || "https://github.com/settings/installations";
  }
  if (resolved.mode === "production") {
    oauthModeEl.textContent = "GitHub App Mode: Production (Built-in Client ID)";
    startFlowBtn.disabled = false;
  } else if (resolved.mode === "development_override") {
    oauthModeEl.textContent = "GitHub App Mode: Custom Client ID";
    startFlowBtn.disabled = false;
  } else {
    oauthModeEl.textContent =
      "GitHub App Client ID required: Register a GitHub App with Device Flow enabled and enter its public Client ID below.";
    startFlowBtn.disabled = true;
  }
}

function goToStep(stepNum) {
  if (stepNum > 1 && !(currentStatus?.auth?.isConnected && currentStatus?.auth?.user)) {
    showBanner("Connect and verify your GitHub account before continuing.", true);
    return;
  }
  if (stepNum > 2 && !currentStatus?.auth?.selectedRepo) {
    showBanner("Select or create a GitHub repository before continuing.", true);
    return;
  }

  document.querySelectorAll(".step-panel").forEach((panel) => {
    panel.classList.toggle("hidden", Number(panel.dataset.panel) !== stepNum);
  });
  document.querySelectorAll(".step").forEach((el) => {
    el.classList.toggle("active", Number(el.dataset.step) === stepNum);
  });

  if (stepNum === 2 && cachedRepos.length === 0 && currentStatus?.auth?.isConnected) {
    loadRepositories();
  }
  if (stepNum === 5) {
    renderSummary();
  }
}

async function renderSummary() {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.GET_STATUS });
  if (!resp?.success) {
    showBanner(resp?.message || "Failed to load configuration summary.", true);
    return;
  }
  currentStatus = resp.status;
  const { auth, preferences, ai } = resp.status;
  const summary = document.getElementById("ob-summary");
  summary.innerHTML = "";
  const items = [
    `GitHub: ${auth.isConnected && auth.user ? `@${auth.user.login}` : "Not connected"}`,
    `Repository: ${auth.selectedRepo ? `${auth.selectedRepo.fullName} (${auth.selectedRepo.selectedBranch})` : "Not selected"}`,
    `Code Source: ${preferences.codeSource}`,
    `AI Explanations: ${ai.enabled ? `${ai.provider} (${ai.model})` : "Disabled (manual editor active)"}`,
  ];
  for (const text of items) {
    const li = document.createElement("li");
    li.textContent = text;
    summary.appendChild(li);
  }
}

async function refreshState({ applyRecovery = false } = {}) {
  let resp;
  try {
    resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.GET_STATUS });
  } catch (err) {
    oauthModeEl.textContent = "Failed to communicate with background service worker.";
    showBanner(`Extension communication error: ${err.message}`, true);
    return;
  }

  if (!resp?.success || !resp.status) {
    oauthModeEl.textContent = resp?.message || "Unable to load OAuth configuration.";
    showBanner(resp?.message || "Failed to load extension status.", true);
    return;
  }

  currentStatus = resp.status;
  const { auth, preferences, ai, setupHealth } = resp.status;

  if (!clientIdInput.value && preferences.githubClientId) {
    clientIdInput.value = preferences.githubClientId;
  }
  if (installUrlInput && !installUrlInput.value && preferences.githubInstallUrl) {
    installUrlInput.value = preferences.githubInstallUrl;
  }
  updateOAuthReadiness();

  const connected = Boolean(auth.isConnected && auth.user) && !setupHealth?.legacyMigrationRequired;
  document.getElementById("ob-gh-connected").classList.toggle("hidden", !connected);
  document.getElementById("ob-gh-form").classList.toggle("hidden", connected);
  if (connected) {
    document.getElementById("ob-gh-user").textContent = `@${auth.user.login}`;
    stopPolling();
  }
  next1Btn.disabled = !connected;

  if (auth.deviceFlow && !connected) {
    document.getElementById("ob-device-uri").href = auth.deviceFlow.verificationUri;
    document.getElementById("ob-device-uri").textContent = auth.deviceFlow.verificationUri;
    document.getElementById("ob-device-code").textContent = auth.deviceFlow.userCode;
    document.getElementById("ob-device-box").classList.remove("hidden");
  } else {
    document.getElementById("ob-device-box").classList.add("hidden");
  }

  const hasRepo = Boolean(auth.selectedRepo);
  next2Btn.disabled = !hasRepo;
  document.getElementById("ob-repo-chosen").textContent = hasRepo
    ? `Selected: ${auth.selectedRepo.fullName} (${auth.selectedRepo.selectedBranch})`
    : "No repository selected yet.";

  document.getElementById("ob-code-source").value = preferences.codeSource;
  document.getElementById("ob-ai-enabled").checked = Boolean(ai.enabled);
  document.getElementById("ob-ai-provider").value = ai.provider || "";
  document.getElementById("ob-ai-model").value = ai.model || "";

  if (applyRecovery && setupHealth?.legacyMigrationRequired) {
    showBanner(
      "Upgrade required: LeetSync now uses repository-scoped GitHub App permissions. Re-authenticate below (your preferences and drafts are preserved). After migrating, you can revoke the old LeetSync OAuth App in GitHub Settings → Applications → Authorized OAuth Apps.",
      true
    );
    goToStep(1);
  } else if (applyRecovery && setupHealth?.onboardingNeedsRepair) {
    showBanner(
      `Previous setup was incomplete (${setupHealth.missingItems.join(", ")}). Complete the missing step below — your existing settings were preserved.`,
      true
    );
    goToStep(setupHealth.recommendedStep);
  }
}

async function pollOnce() {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.POLL_GITHUB_DEVICE_FLOW });
  if (resp?.success) {
    stopPolling();
    showBanner(`Connected to GitHub as @${resp.user.login}.`);
    await refreshState();
    return true;
  }

  if (resp?.status === "authorization_pending" || resp?.status === "slow_down") {
    const waitSec = Math.max(5, Number(resp.interval) || 5);
    pollStatusEl.textContent = `${resp.message} (checking again in ${waitSec}s)`;
    stopPolling();
    pollTimer = setTimeout(pollOnce, waitSec * 1000);
    return false;
  }

  stopPolling();
  showBanner(resp?.message || "GitHub authorization failed.", true);
  await refreshState();
  return false;
}

async function loadRepositories() {
  const btn = document.getElementById("ob-load-repos");
  btn.disabled = true;
  btn.textContent = "Loading repositories...";
  try {
    const resp = await chrome.runtime.sendMessage({
      type: MESSAGE_TYPES.LIST_GITHUB_REPOS,
      payload: { fetchAll: true },
    });
    if (!resp?.success) {
      showBanner(resp?.message || "Could not load repositories.", true);
      return;
    }
    cachedRepos = resp.repos || [];
    const select = document.getElementById("ob-repo-select");
    select.innerHTML = "";
    if (resp.needsAppInstallation || cachedRepos.length === 0) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = resp.needsAppInstallation
        ? "Install the LeetSync GitHub App first, then click Refresh"
        : "No authorized repositories found — grant access on GitHub, then Refresh";
      select.appendChild(opt);
      if (resp.message) showBanner(resp.message, true);
      return;
    }
    for (const r of cachedRepos) {
      const opt = document.createElement("option");
      opt.value = r.fullName;
      opt.textContent = `${r.fullName}${r.isPrivate ? " (private)" : ""}`;
      select.appendChild(opt);
    }
  } finally {
    btn.disabled = false;
    btn.textContent = "Refresh Authorized Repositories";
  }
}

const providerSelect = document.getElementById("ob-ai-provider");
for (const p of listAiProviders()) {
  const opt = document.createElement("option");
  opt.value = p.id;
  opt.textContent = p.displayName;
  providerSelect.appendChild(opt);
}

providerSelect.addEventListener("change", () => {
  const found = listAiProviders().find((p) => p.id === providerSelect.value);
  if (found && !document.getElementById("ob-ai-model").value.trim()) {
    document.getElementById("ob-ai-model").value = found.defaultModel;
  }
});

clientIdInput.addEventListener("input", updateOAuthReadiness);
installUrlInput?.addEventListener("input", updateOAuthReadiness);

document.querySelectorAll(".next-btn").forEach((btn) => {
  btn.addEventListener("click", () => goToStep(Number(btn.dataset.next)));
});

document.querySelectorAll(".prev-btn").forEach((btn) => {
  btn.addEventListener("click", () => goToStep(Number(btn.dataset.prev)));
});

startFlowBtn.addEventListener("click", async () => {
  startFlowBtn.disabled = true;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.START_GITHUB_DEVICE_FLOW,
    payload: {
      clientId: clientIdInput.value,
      installUrl: installUrlInput?.value || "",
    },
  });
  updateOAuthReadiness();
  if (!resp?.success) {
    showBanner(resp?.message || "Failed to start GitHub sign-in.", true);
    return;
  }
  showBanner("Enter the code on GitHub. LeetSync will detect authorization automatically.");
  await refreshState();
  const waitSec = Math.max(5, Number(resp.interval) || 5);
  stopPolling();
  pollTimer = setTimeout(pollOnce, waitSec * 1000);
});

document.getElementById("ob-poll-flow").addEventListener("click", pollOnce);

document.getElementById("ob-cancel-flow").addEventListener("click", async () => {
  stopPolling();
  await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.CANCEL_GITHUB_DEVICE_FLOW });
  showBanner("GitHub sign-in cancelled.");
  await refreshState();
});

document.getElementById("ob-gh-signout").addEventListener("click", async () => {
  stopPolling();
  await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.SIGN_OUT_GITHUB });
  cachedRepos = [];
  showBanner("Signed out of GitHub.");
  await refreshState();
});

document.getElementById("ob-load-repos").addEventListener("click", loadRepositories);

document.getElementById("ob-select-repo").addEventListener("click", async () => {
  const fullName = document.getElementById("ob-repo-select").value;
  const found = cachedRepos.find((r) => r.fullName === fullName);
  if (!found) {
    showBanner("Load and choose a repository first.", true);
    return;
  }
  const check = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CHECK_LEETSYNC_REPO,
    payload: { owner: found.owner, name: found.name, branch: found.defaultBranch },
  });
  if (check && check.success === false && check.errorCode === "INSUFFICIENT_REPO_PERMISSIONS") {
    showBanner(check.message, true);
    return;
  }
  const selResp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SELECT_GITHUB_REPO,
    payload: {
      repo: {
        ...found,
        isLeetSyncRepo: Boolean(check?.success && check.isLeetSyncRepo),
      },
    },
  });
  if (!selResp?.success) {
    showBanner(selResp?.message || "Failed to select repository.", true);
    return;
  }
  showBanner(`Selected ${found.fullName} (${found.defaultBranch}).`);
  await refreshState();
});

document.getElementById("ob-save-source").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SAVE_PREFERENCES,
    payload: { codeSource: document.getElementById("ob-code-source").value },
  });
  goToStep(4);
});

document.getElementById("ob-save-ai").addEventListener("click", async () => {
  const enabled = document.getElementById("ob-ai-enabled").checked;
  const provider = document.getElementById("ob-ai-provider").value;
  const model = document.getElementById("ob-ai-model").value.trim();
  const key = document.getElementById("ob-ai-key").value.trim();

  await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SAVE_PREFERENCES,
    payload: { aiEnabled: enabled, aiProvider: provider, aiModel: model },
  });
  if (key) {
    await chrome.runtime.sendMessage({
      type: MESSAGE_TYPES.SAVE_AI_CREDENTIALS,
      payload: { provider, apiKey: key },
    });
  }
  goToStep(5);
});

document.getElementById("ob-finish").addEventListener("click", async () => {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.COMPLETE_ONBOARDING });
  if (!resp?.success) {
    showBanner(resp?.message || "Cannot finish onboarding until GitHub and repository are configured.", true);
    if (resp?.recommendedStep) {
      goToStep(resp.recommendedStep);
    }
    return;
  }
  showBanner("Onboarding complete! Open any LeetCode problem and click the LeetSync toolbar icon to sync.");
});

refreshState({ applyRecovery: true });
