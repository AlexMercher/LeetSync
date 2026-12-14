import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const bridgeSource = fs.readFileSync(path.resolve(__dirname, "../content/editor-bridge.js"), "utf8");

function runBridge(context) {
  return vm.runInNewContext(bridgeSource, context);
}

test("editor-bridge extracts full code from Monaco models without DOM line scraping", () => {
  const result = runBridge({
    window: {
      monaco: {
        editor: {
          getModels: () => [
            { getLanguageId: () => "plaintext", getValue: () => "" },
            { getLanguageId: () => "python", getValue: () => "class Solution:\n    def twoSum(self):\n        return []\n" },
          ],
        },
      },
    },
    document: {
      querySelectorAll: () => [],
      querySelector: () => null,
    },
  });

  assert.equal(result.success, true);
  assert.equal(result.editorType, "monaco");
  assert.equal(result.rawLanguage, "python");
  assert.match(result.sourceCode, /def twoSum/);
});

test("editor-bridge returns structured errors when editor is missing or empty", () => {
  const missing = runBridge({
    window: {},
    document: { querySelectorAll: () => [], querySelector: () => null },
  });
  assert.equal(missing.success, false);
  assert.equal(missing.errorCode, "EDITOR_NOT_FOUND");

  const empty = runBridge({
    window: {
      monaco: {
        editor: {
          getModels: () => [{ getLanguageId: () => "cpp", getValue: () => "   \n" }],
        },
      },
    },
    document: { querySelectorAll: () => [], querySelector: () => null },
  });
  assert.equal(empty.success, false);
  assert.equal(empty.errorCode, "EMPTY_EDITOR_CODE");
});
