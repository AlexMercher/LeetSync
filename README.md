# LeetSync

LeetSync is a Python desktop application that automatically syncs LeetCode solutions to a GitHub repository.

## Folder Structure
- `assets/`: Static assets (images, icons, etc.)
- `chrome-extension/`: Standalone Manifest V3 Chrome extension (Phase 18)
- `config/`: Configuration files and settings
- `core/`: Core business logic (Git, LeetCode fetching)
- `models/`: Data classes representing entities
- `ui/`: Reusable UI components
- `views/`: Main windows and screens

## Chrome Extension (Phases 18–20)

LeetSync also includes a standalone, zero-build Manifest V3 Chrome extension in [`chrome-extension/`](chrome-extension/README.md) with one-click toolbar synchronization, LeetCode extraction, GitHub OAuth Device Flow, manual/BYOK AI explanations, and atomic desktop-compatible GitHub commits. To install it, open `chrome://extensions/`, enable **Developer mode**, click **Load unpacked**, and select `chrome-extension/`. See [`chrome-extension/README.md`](chrome-extension/README.md) for setup, privacy policy, and release checklist.

## Setup Instructions

1. **Activate the Environment**:
   ```bash
   conda activate ./venv
   ```

2. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

## Running the Application

Before running, ensure the conda environment is active.
```bash
conda activate ./venv
python app.py
```
