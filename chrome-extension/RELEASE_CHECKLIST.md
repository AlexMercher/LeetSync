# LeetSync Chrome Extension — Release Checklist

## Pre-Release Blockers (Must Complete Before Chrome Web Store Submission)

- [ ] Register production GitHub App (`LeetSync`) with **Device Flow** enabled, **Expire user authorization tokens** enabled, **Contents: Read and write**, **Metadata: Read-only**, and **Any account** installation.
- [ ] Run `scripts/package-release.py` with `--client-id` and `--install-url` (injects into temporary staging copy only; tracked source stays empty).
- [ ] Complete all live browser, GitHub App, LeetCode, and AI verification steps in `MANUAL_TESTING.md`.
- [ ] Capture Chrome Web Store screenshots per `store/screenshot-guide.md`.

## Automated & Packaging Verification

- [x] `node --test tests/*.test.mjs` passes without `--test-force-exit`.
- [x] Python desktop compatibility tests pass (`test_phase16` + `test_phase20_interop`).
- [x] `manifest.json` uses Manifest V3, local icons (`16/32/48/128`), and strict CSP.
- [x] Zero secrets, tokens, API keys, `.git`, or dev test files included in release ZIP.

## Reproducible Packaging Procedure

Run from `chrome-extension/`:
```bash
python scripts/package-release.py \
  --client-id "Iv23li..." \
  --install-url "https://github.com/apps/leetsync/installations/new" \
  --out leetsync-chrome-extension-v1.0.0.zip
```
Verify `manifest.json` is at the ZIP root and all referenced files (`background.js`, `icons/*.png`, `popup/*`, `options/*`, `onboarding/*`, `editor/*`, `content/*`, `styles/*`) are present.
