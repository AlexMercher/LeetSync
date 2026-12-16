# LeetSync

LeetSync synchronizes your LeetCode solutions, structured problem READMEs, and repository statistics to GitHub. It offers **two compatible synchronization methods** that share the exact same GitHub repository layout and `.leetsync-state.json` schema:

1. **LeetSync Chrome Extension** (`chrome-extension/`) — Standalone, zero-build Manifest V3 extension loaded directly in Chrome from this repository.
2. **LeetSync Desktop Application** (`app.py`) — Python/PySide6 desktop GUI application.

---

## LeetSync Chrome Extension

### Overview & Features
- **Zero-Build Direct Installation**: Load `chrome-extension/` directly into Chrome with no Python, Node.js, npm, or build step required.
- **One-Click Toolbar Synchronization**: Clicking the LeetSync toolbar icon on any `leetcode.com/problems/*` page starts synchronization automatically when configured.
- **Two Extraction Modes**:
  - **Latest Accepted Submission** *(Recommended)*: Verifies problem slug, `Accepted` status, language, and non-empty code via LeetCode GraphQL.
  - **Current Editor Code**: Reads the complete Monaco/CodeMirror editor buffer (including unsaved edits), clearly labeled as `Unverified Editor Code`.
- **Repository-Scoped GitHub App Auth**: Uses GitHub App Device Flow with expiring user tokens (`ghu_`), rotating refresh tokens (`ghr_`), and least-privilege permissions (`Contents: Read & write`, `Metadata: Read-only`) on repositories you explicitly authorize.
- **Atomic Multi-File Commits & Recovery**: Publishes `NNNN-slug/solution.<ext>`, `NNNN-slug/README.md`, `.leetsync-state.json`, and root `README.md` in a single atomic Git Data API commit, with duplicate overwrite confirmation, optimistic concurrency retries, and legacy repository recovery.
- **Manual & Optional AI Explanations**: Built-in manual explanation editor (with live Markdown preview and persistent drafts) works with zero AI keys; optional experimental BYOK AI support for OpenAI, Anthropic, and Google Gemini (disabled by default).

### Supported Programming Languages
For full compatibility with LeetSync Desktop repositories, synchronization supports:
- `cpp` (`.cpp`)
- `python` (`.py`, including LeetCode `Python3`)
- `java` (`.java`)
- `javascript` (`.js`)
- `csharp` (`.cs`)

*(Other LeetCode languages can be detected/previewed but are blocked from repository sync until desktop compatibility is added.)*

### Chrome Extension Installation

#### Method A — Download the Repository (No Git Required)
1. Visit [https://github.com/AlexMercher/LeetSync](https://github.com/AlexMercher/LeetSync).
2. Click the green **Code** button.
3. Click **Download ZIP** and extract the downloaded archive.
4. Open `chrome://extensions/` in Google Chrome.
5. Enable **Developer mode** (top-right toggle).
6. Click **Load unpacked**.
7. Select the extracted `chrome-extension/` directory containing `manifest.json`.
8. Pin **LeetSync** to the Chrome toolbar.
9. Complete the onboarding wizard (GitHub App setup and repository selection).

#### Method B — Clone the Repository
```bash
git clone https://github.com/AlexMercher/LeetSync.git
```
Then open `chrome://extensions/`, enable **Developer mode**, click **Load unpacked**, and select `LeetSync/chrome-extension/`. No Python, Node.js, npm, or build process is required.

### GitHub App Authentication & Configuration
Because the repository owner does not commit a shared production `client_id` into public source, register your own free personal GitHub App:
1. Go to GitHub **Settings → Developer settings → GitHub Apps → New GitHub App**.
2. Enter an app name (e.g., `My LeetSync`) and Homepage URL (e.g., `https://github.com/AlexMercher/LeetSync`).
3. Uncheck **Webhook → Active**.
4. Under **Identifying and authorizing users**, check **Enable Device Flow** and keep **Expire user authorization tokens** enabled.
5. Under **Repository permissions**, set:
   - **Contents**: `Read and write`
   - **Metadata**: `Read-only`
   *(Leave all other permissions as No access.)*
6. Click **Create GitHub App**, copy your **Client ID** (`Iv23li...`) and **Public link** (`https://github.com/apps/<your-app>/installations/new`).
7. In LeetSync **Onboarding** (or **Settings**), enter your **Client ID** and **Install URL**, click **Start GitHub Sign-In**, and authorize on `github.com/login/device`.
8. Click **Install / Configure GitHub App**, grant access **only to your LeetCode solutions repository** (or create a new repo at `https://github.com/new` first), then click **Refresh Authorized Repositories** and select it.

### Usage
1. Open any problem on `https://leetcode.com/problems/<slug>/`.
2. Click the **LeetSync** toolbar icon.
3. Review or enter your explanation in the manual editor (or review optional AI output) and click **Publish Commit**.
4. Approve overwrite if updating an existing solution with changed content.

### Security & Privacy
- **Zero Telemetry & No Backend**: Communicates only with `leetcode.com`, `github.com` / `api.github.com`, and (only if explicitly enabled) your chosen BYOK AI provider.
- **Credential Isolation**: Tokens and optional AI keys are stored locally in `chrome.storage.local` (not an encrypted vault; never synced or exposed to page scripts).
- **Content Rights**: Problem `README.md` files include permitted metadata and the canonical LeetCode URL by default without redistributing full problem statements.
- See [chrome-extension/SECURITY.md](chrome-extension/SECURITY.md) and [chrome-extension/PRIVACY_POLICY.md](chrome-extension/PRIVACY_POLICY.md) for details.

### Troubleshooting
- **No repositories listed**: Ensure you clicked **Install / Configure GitHub App** and granted access to at least one repository, then click **Refresh Authorized Repositories**.
- **Accepted submission unavailable**: Ensure you are signed in to `leetcode.com` in the same Chrome profile and have an `Accepted` submission, or switch code source to **Current Editor Code**.
- **Legacy repository missing `.leetsync-state.json`**: Follow the on-screen **Initialize State & Continue** or **Analyze Existing Repository** recovery prompt.

### Updating the Extension
- **If cloned**: Run `git pull` inside your `LeetSync` folder, then open `chrome://extensions/` and click the **Reload** icon on **LeetSync**.
- **If downloaded as ZIP**: Download and extract the latest ZIP to the same folder, then click **Reload** on **LeetSync** in `chrome://extensions/`.

---

## Folder Structure
- `assets/`: Static assets (images, icons, etc.)
- `chrome-extension/`: Standalone Manifest V3 Chrome extension
- `config/`: Configuration files and settings
- `core/`: Core business logic (Git, LeetCode fetching)
- `models/`: Data classes representing entities
- `ui/`: Reusable UI components
- `views/`: Main windows and screens

---

## LeetSync Desktop Application

### Setup Instructions

1. **Activate the Environment**:
   ```bash
   conda activate ./venv
   ```

2. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

### Running the Application

Before running, ensure the conda environment is active.
```bash
conda activate ./venv
python app.py
```
