import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const extRoot = path.resolve(__dirname, "..");

test("manifest.json is valid Manifest V3 with required fields and local icons", () => {
  const raw = fs.readFileSync(path.join(extRoot, "manifest.json"), "utf8");
  const manifest = JSON.parse(raw);

  assert.equal(manifest.manifest_version, 3);
  assert.equal(manifest.background.type, "module");
  assert.equal(manifest.background.service_worker, "background.js");
  assert.ok(manifest.permissions.includes("storage"));
  assert.ok(manifest.permissions.includes("activeTab"));
  assert.ok(manifest.permissions.includes("scripting"));
  assert.ok(!manifest.permissions.includes("<all_urls>"));

  // Verify icons exist on disk
  for (const iconRel of Object.values(manifest.icons)) {
    const iconPath = path.join(extRoot, iconRel);
    assert.ok(fs.existsSync(iconPath), `Missing icon: ${iconRel}`);
    const header = fs.readFileSync(iconPath).subarray(0, 4);
    assert.deepEqual(header, Buffer.from([0x89, 0x50, 0x4e, 0x47]), `Invalid PNG header: ${iconRel}`);
  }

  // Verify CSP disallows unsafe-eval and remote scripts
  assert.match(manifest.content_security_policy.extension_pages, /script-src 'self'/);
  assert.doesNotMatch(manifest.content_security_policy.extension_pages, /unsafe-eval/);
});

test("HTML pages contain no inline scripts or inline event handlers", () => {
  const htmlFiles = [
    path.join(extRoot, "popup/popup.html"),
    path.join(extRoot, "options/options.html"),
    path.join(extRoot, "onboarding/onboarding.html"),
  ];

  for (const file of htmlFiles) {
    const html = fs.readFileSync(file, "utf8");
    const inlineScriptMatch = html.match(/<script(?![^>]*\bsrc=)[^>]*>/i);
    assert.equal(inlineScriptMatch, null, `Inline script found in ${file}`);
    assert.doesNotMatch(html, /\sonclick\s*=|\bonload\s*=|\bonchange\s*=/i, `Inline handler in ${file}`);
  }
});
