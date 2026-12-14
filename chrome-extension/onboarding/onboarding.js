import { MESSAGE_TYPES } from "../utils/messaging.js";
import { listAiProviders } from "../ai/provider.js";
import { resolveGitHubClientId } from "../core/oauth-config.js";

const banner = document.getElementById("ob-banner");
let cachedRepos = [];

function showBanner(msg, isError = false) {
  banner.textContent = msg;
  banner.className = isError ? "banner banner-error" : "banner banner-success";
}

function goToStep(stepNum) {
  document.querySelectorAll(".step-panel").forEach((panel) => {
    panel.classList.toggle("hidden", Number(panel.dataset.panel) !== stepNum);
  });
  document.querySelectorAll(".step").forEach((el) => {
    el.classList.toggle("active", Number(el.dataset.step) === stepNum);
  });
  if (stepNum === 5) {
    renderSummary();
  }
}

async function renderSummary() {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.GET_STATUS });
  if (!resp?.success) return;
  const { auth, preferences, ai } = resp.status;
  const summary = document.getElementById("ob-summary");
  summary.innerHTML = "";
  const items = [
    `GitHub: ${auth.isConnected && auth.user ? `@${auth.user.login}` : "Not connected yet"}`,
    `Repository: ${auth.selectedRepo ? auth.selectedRepo.fullName : "Not selected yet"}`,
    `Code Source: ${preferences.codeSource}`,
    `AI Explanations: ${ai.enabled ? `${ai.provider} (${ai.model})` : "Disabled (default)"}`,
  ];
  for (const text of items) {
    const li = document.createElement("li");
    li.textContent = text;
    summary.appendChild(li);
  }
}

async function refreshState() {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.GET_STATUS });
  if (!resp?.success) return;
  const { auth, preferences, ai } = resp.status;

  document.getElementById("ob-client-id").value = preferences.githubClientId || "";
  const oauthResolved = resolveGitHubClientId(preferences.githubClientId || "");
  const obModeEl = document.getElementById("ob-oauth-mode");
  if (obModeEl) {
    obModeEl.textContent =
      oauthResolved.mode === "production"
        ? "OAuth Mode: Production (Built-in Client ID)"
        : oauthResolved.mode === "development_override"
          ? "OAuth Mode: Development Override"
          : "OAuth Mode: Unconfigured — enter a Development Client ID below.";
  }

  if (auth.isConnected && auth.user) {
    document.getElementById("ob-gh-connected").classList.remove("hidden");
    document.getElementById("ob-gh-user").textContent = `@${auth.user.login}`;
    document.getElementById("ob-gh-form").classList.add("hidden");
  }

  if (auth.deviceFlow) {
    document.getElementById("ob-device-uri").href = auth.deviceFlow.verificationUri;
    document.getElementById("ob-device-uri").textContent = auth.deviceFlow.verificationUri;
    document.getElementById("ob-device-code").textContent = auth.deviceFlow.userCode;
    document.getElementById("ob-device-box").classList.remove("hidden");
  }

  if (auth.selectedRepo) {
    document.getElementById("ob-repo-chosen").textContent = `Selected: ${auth.selectedRepo.fullName} (${auth.selectedRepo.selectedBranch})`;
  }

  document.getElementById("ob-code-source").value = preferences.codeSource;
  document.getElementById("ob-ai-enabled").checked = Boolean(ai.enabled);
  document.getElementById("ob-ai-provider").value = ai.provider || "";
  document.getElementById("ob-ai-model").value = ai.model || "";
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

document.querySelectorAll(".next-btn").forEach((btn) => {
  btn.addEventListener("click", () => goToStep(Number(btn.dataset.next)));
});

document.querySelectorAll(".prev-btn").forEach((btn) => {
  btn.addEventListener("click", () => goToStep(Number(btn.dataset.prev)));
});

document.getElementById("ob-start-flow").addEventListener("click", async () => {
  const clientId = document.getElementById("ob-client-id").value;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.START_GITHUB_DEVICE_FLOW,
    payload: { clientId },
  });
  if (!resp?.success) {
    showBanner(resp?.message || "Failed to start GitHub sign-in.", true);
    return;
  }
  showBanner("Enter the code on GitHub, then click I Authorized — Verify.");
  await refreshState();
});

document.getElementById("ob-poll-flow").addEventListener("click", async () => {
  const resp = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.POLL_GITHUB_DEVICE_FLOW });
  if (!resp?.success) {
    showBanner(resp?.message || "Still waiting for authorization.", resp?.status !== "authorization_pending");
    return;
  }
  showBanner(`Connected as @${resp.user.login}.`);
  await refreshState();
});

document.getElementById("ob-load-repos").addEventListener("click", async () => {
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.LIST_GITHUB_REPOS,
    payload: { fetchAll: true },
  });
  if (!resp?.success) {
    showBanner(resp?.message || "Could not load repositories.", true);
    return;
  }
  cachedRepos = resp.repos;
  const select = document.getElementById("ob-repo-select");
  select.innerHTML = "";
  for (const r of cachedRepos) {
    const opt = document.createElement("option");
    opt.value = r.fullName;
    opt.textContent = `${r.fullName}${r.isPrivate ? " (private)" : ""}`;
    select.appendChild(opt);
  }
});

document.getElementById("ob-select-repo").addEventListener("click", async () => {
  const fullName = document.getElementById("ob-repo-select").value;
  const found = cachedRepos.find((r) => r.fullName === fullName);
  if (!found) {
    showBanner("Load and choose a repository first.", true);
    return;
  }
  await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.SELECT_GITHUB_REPO,
    payload: { repo: found },
  });
  showBanner(`Selected ${found.fullName}.`);
  await refreshState();
});

document.getElementById("ob-create-repo").addEventListener("click", async () => {
  const name = document.getElementById("ob-new-repo-name").value;
  const isPrivate = document.getElementById("ob-new-repo-private").checked;
  const resp = await chrome.runtime.sendMessage({
    type: MESSAGE_TYPES.CREATE_GITHUB_REPO,
    payload: { name, isPrivate, autoInit: true },
  });
  if (!resp?.success) {
    showBanner(resp?.message || "Failed to create repository.", true);
    return;
  }
  showBanner(`Created ${resp.repo.fullName}.`);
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
  await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.COMPLETE_ONBOARDING });
  showBanner("Onboarding complete! You can close this tab or open any LeetCode problem.");
});

refreshState();
