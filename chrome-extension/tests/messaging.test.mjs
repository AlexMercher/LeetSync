import test from "node:test";
import assert from "node:assert/strict";
import { MESSAGE_TYPES, validateRuntimeMessage } from "../utils/messaging.js";

test("validateRuntimeMessage accepts trusted extension pages both in popup and in browser tabs (with sender.tab)", () => {
  const extId = "abcdefghijklmnop";

  // Popup (no sender.tab)
  const popupRes = validateRuntimeMessage(
    { type: MESSAGE_TYPES.GET_STATUS },
    { id: extId, url: `chrome-extension://${extId}/popup/popup.html` },
    extId
  );
  assert.equal(popupRes.valid, true);
  assert.equal(popupRes.trustedContext, true);

  // Extension pages opened in browser tabs (sender.tab IS populated by Chrome!)
  for (const pagePath of ["/onboarding/onboarding.html", "/options/options.html", "/editor/editor.html"]) {
    const pageUrl = `chrome-extension://${extId}${pagePath}`;
    const tabRes = validateRuntimeMessage(
      { type: MESSAGE_TYPES.START_GITHUB_DEVICE_FLOW, payload: { clientId: "Ov23liTest" } },
      {
        id: extId,
        url: pageUrl,
        frameId: 0,
        tab: { id: 42, url: pageUrl },
      },
      extId
    );
    assert.equal(tabRes.valid, true, `Expected ${pagePath} with sender.tab to be trusted`);
    assert.equal(tabRes.trustedContext, true);
  }
});

test("validateRuntimeMessage rejects content scripts, iframes, other extensions, and untrusted origins", () => {
  const extId = "abcdefghijklmnop";

  // Wrong extension ID
  const wrongExt = validateRuntimeMessage(
    { type: MESSAGE_TYPES.GET_STATUS },
    { id: "other_extension_id", url: "chrome-extension://other_extension_id/popup.html" },
    extId
  );
  assert.equal(wrongExt.valid, false);

  // Content script on leetcode.com attempting privileged action
  for (const privType of [
    MESSAGE_TYPES.GET_STATUS,
    MESSAGE_TYPES.SIGN_OUT_GITHUB,
    MESSAGE_TYPES.START_SYNC,
    MESSAGE_TYPES.COMPLETE_ONBOARDING,
    MESSAGE_TYPES.SAVE_AI_CREDENTIALS,
  ]) {
    const fromContent = validateRuntimeMessage(
      { type: privType },
      {
        id: extId,
        tab: { id: 1, url: "https://leetcode.com/problems/two-sum/" },
        url: "https://leetcode.com/problems/two-sum/",
      },
      extId
    );
    assert.equal(fromContent.valid, false, `Content script must not invoke ${privType}`);
  }

  // Unauthorized website
  const evilSite = validateRuntimeMessage(
    { type: MESSAGE_TYPES.GET_STATUS },
    { id: extId, tab: { id: 2, url: "https://evil.com/" }, url: "https://evil.com/" },
    extId
  );
  assert.equal(evilSite.valid, false);

  // Non-top-level iframe
  const iframeSender = validateRuntimeMessage(
    { type: MESSAGE_TYPES.GET_STATUS },
    {
      id: extId,
      url: `chrome-extension://${extId}/onboarding/onboarding.html`,
      frameId: 5,
      tab: { id: 3, url: "https://evil.com/" },
    },
    extId
  );
  assert.equal(iframeSender.valid, false);
});
