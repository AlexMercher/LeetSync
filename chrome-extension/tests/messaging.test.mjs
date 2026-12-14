import test from "node:test";
import assert from "node:assert/strict";
import { MESSAGE_TYPES, validateRuntimeMessage } from "../utils/messaging.js";

test("validateRuntimeMessage allows trusted extension pages and rejects untrusted senders", () => {
  const extId = "abcdefghijklmnop";

  const ok = validateRuntimeMessage(
    { type: MESSAGE_TYPES.GET_STATUS },
    { id: extId, url: `chrome-extension://${extId}/popup/popup.html` },
    extId
  );
  assert.equal(ok.valid, true);
  assert.equal(ok.trustedContext, true);

  const wrongExt = validateRuntimeMessage(
    { type: MESSAGE_TYPES.GET_STATUS },
    { id: "other_extension_id", url: "chrome-extension://other_extension_id/popup.html" },
    extId
  );
  assert.equal(wrongExt.valid, false);

  const fromContentScript = validateRuntimeMessage(
    { type: MESSAGE_TYPES.SIGN_OUT_GITHUB },
    { id: extId, tab: { id: 1, url: "https://leetcode.com/problems/two-sum/" }, url: "https://leetcode.com/problems/two-sum/" },
    extId
  );
  assert.equal(fromContentScript.valid, false);
});
