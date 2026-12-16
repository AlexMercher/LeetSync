"""
Reproducible Chrome Web Store release packager for LeetSync.

Copies runtime files into a temporary staging directory, injects the
production public GitHub App Client ID and installation URL into the staged
copy (leaving tracked source files untouched), validates manifest.json and
asset references, scans for secrets, and produces a ZIP with manifest.json at root.

Usage:
  python scripts/package-release.py --client-id Iv23li... --install-url https://github.com/apps/leetsync/installations/new --out leetsync-chrome-extension-v1.0.0.zip
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

EXCLUDE_DIRS = {"tests", "store", "docs", "scripts", ".git", "__pycache__"}
EXCLUDE_EXTS = {".md"}
SECRET_PATTERN = re.compile(
    r"(gho_[A-Za-z0-9]{10,}|ghp_[A-Za-z0-9]{10,}|ghu_[A-Za-z0-9]{10,}|ghr_[A-Za-z0-9]{10,}|sk-[A-Za-z0-9]{16,}|client_secret\s*[:=]\s*[\"'][^\"']+[\"']|BEGIN [A-Z ]*PRIVATE KEY)"
)


def build_release_zip(
    ext_root: Path,
    out_zip: Path,
    client_id: str = "",
    install_url: str = "",
    require_prod_config: bool = True,
) -> int:
    if require_prod_config and (not client_id.strip() or not install_url.strip()):
        raise ValueError(
            "Both --client-id and --install-url (or LEETSYNC_PROD_CLIENT_ID / LEETSYNC_PROD_INSTALL_URL) are required for a production release ZIP."
        )

    with tempfile.TemporaryDirectory(prefix="leetsync_release_") as tmp:
        stage_dir = Path(tmp) / "stage"
        stage_dir.mkdir(parents=True, exist_ok=True)

        for dirpath, dirnames, filenames in os.walk(ext_root):
            dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
            rel_dir = Path(dirpath).relative_to(ext_root)
            (stage_dir / rel_dir).mkdir(parents=True, exist_ok=True)
            for fname in sorted(filenames):
                if any(fname.endswith(ext) for ext in EXCLUDE_EXTS):
                    continue
                shutil.copy2(Path(dirpath) / fname, stage_dir / rel_dir / fname)

        # Inject production public GitHub App Client ID & Install URL into staged copy ONLY
        if client_id.strip() or install_url.strip():
            oauth_cfg = stage_dir / "core" / "oauth-config.js"
            text = oauth_cfg.read_text(encoding="utf-8")
            text = re.sub(
                r'export const PRODUCTION_GITHUB_CLIENT_ID = ".*?";',
                f'export const PRODUCTION_GITHUB_CLIENT_ID = {json.dumps(client_id.strip())};',
                text,
            )
            text = re.sub(
                r'export const PRODUCTION_GITHUB_APP_INSTALL_URL = ".*?";',
                f'export const PRODUCTION_GITHUB_APP_INSTALL_URL = {json.dumps(install_url.strip())};',
                text,
            )
            oauth_cfg.write_text(text, encoding="utf-8")

        out_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for dirpath, _dirnames, filenames in os.walk(stage_dir):
                for fname in sorted(filenames):
                    full = Path(dirpath) / fname
                    arc = full.relative_to(stage_dir).as_posix()
                    zf.write(full, arc)

    # Validate output ZIP
    with zipfile.ZipFile(out_zip, "r") as zf:
        names = set(zf.namelist())
        if "manifest.json" not in names:
            raise RuntimeError("manifest.json missing at ZIP root.")
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        for icon_path in manifest["icons"].values():
            if icon_path not in names:
                raise RuntimeError(f"Missing icon in ZIP: {icon_path}")
        if manifest["background"]["service_worker"] not in names:
            raise RuntimeError("Missing service_worker in ZIP.")
        if manifest["action"]["default_popup"] not in names:
            raise RuntimeError("Missing default_popup in ZIP.")
        if manifest["options_page"] not in names:
            raise RuntimeError("Missing options_page in ZIP.")
        for cs in manifest.get("content_scripts", []):
            for js in cs.get("js", []):
                if js not in names:
                    raise RuntimeError(f"Missing content script in ZIP: {js}")
        for name in names:
            if name.startswith(("tests/", "scripts/", "docs/", "store/", ".git/")) or name.endswith(".py"):
                raise RuntimeError(f"Forbidden dev/test file in ZIP: {name}")
            if name.endswith((".js", ".html", ".css", ".json")):
                content = zf.read(name).decode("utf-8", errors="ignore")
                if SECRET_PATTERN.search(content):
                    raise RuntimeError(f"Potential secret detected in {name}")
        return len(names)


def main() -> None:
    parser = argparse.ArgumentParser(description="Package LeetSync Chrome extension release ZIP.")
    parser.add_argument("--client-id", default=os.environ.get("LEETSYNC_PROD_CLIENT_ID", ""))
    parser.add_argument("--install-url", default=os.environ.get("LEETSYNC_PROD_INSTALL_URL", ""))
    parser.add_argument("--out", default="leetsync-chrome-extension-v1.0.0.zip")
    parser.add_argument("--allow-unconfigured", action="store_true")
    args = parser.parse_args()

    ext_root = Path(__file__).resolve().parent.parent
    count = build_release_zip(
        ext_root=ext_root,
        out_zip=Path(args.out).resolve(),
        client_id=args.client_id,
        install_url=args.install_url,
        require_prod_config=not args.allow_unconfigured,
    )
    print(f"Packaged {count} runtime files -> {Path(args.out).resolve()}")


if __name__ == "__main__":
    main()
