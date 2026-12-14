# LeetSync Chrome Extension — Release Checklist

## Pre-Release Blockers (Must Complete Before Chrome Web Store Submission)

- [ ] Register production GitHub OAuth App with **Enable Device Flow** checked and set `PRODUCTION_GITHUB_CLIENT_ID` in `core/oauth-config.js`.
- [ ] Complete all live browser, GitHub, LeetCode, and AI verification steps in `MANUAL_TESTING.md`.
- [ ] Capture Chrome Web Store screenshots per `store/screenshot-guide.md`.

## Automated & Packaging Verification

- [x] `node --test tests/*.test.mjs` passes (33/33) without `--test-force-exit`.
- [x] Python desktop compatibility tests pass (`test_phase16`: 64/64 with `test_phase20_interop`, `test_readme_manager.py`: 12/12).
- [x] `manifest.json` uses Manifest V3, local icons (`16/32/48/128`), and strict CSP.
- [x] Zero secrets, tokens, API keys, `.git`, or dev test files included in release ZIP.

## Reproducible Packaging Procedure

Run from the repository root (`LeetSync/`):
```powershell
python -c "
import os, zipfile
root = 'chrome-extension'
exclude_dirs = {'tests', 'store', 'docs', '.git', '__pycache__'}
exclude_exts = {'.md'}
with zipfile.ZipFile('leetsync-chrome-extension-v1.0.0.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in exclude_dirs]
        for f in sorted(filenames):
            if any(f.endswith(ext) for ext in exclude_exts):
                continue
            full = os.path.join(dirpath, f)
            arc = os.path.relpath(full, root)
            zf.write(full, arc)
"
```
Verify `manifest.json` is at the ZIP root and all referenced files (`background.js`, `icons/*.png`, `popup/*`, `options/*`, `onboarding/*`, `editor/*`, `content/*`, `styles/*`) are present.
