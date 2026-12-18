import assert from "node:assert/strict";
import test from "node:test";
import { runSynthetic, syntheticScenario } from "./pilot.js";

function toolsByName(scenario) {
  return Object.fromEntries(scenario.tools.map(tool => [tool.name, tool.handler]));
}

test("synthetic actions require the current screen and bounds", async () => {
  const scenario = syntheticScenario();
  const tools = toolsByName(scenario);
  assert.equal((await tools.synthetic_finish({})).success, false);
  assert.equal((await tools.synthetic_appium_click({ index: 0 })).success, false);
  assert.equal((await tools.synthetic_browser_click({ index: 1 })).success, false);
  assert.equal((await tools.synthetic_browser_click({ index: 0 })).success, true);
  assert.equal((await tools.synthetic_appium_click({ index: 0 })).success, true);
  assert.equal((await tools.synthetic_mobile_tap({ x: 120, y: 229 })).success, false);
  assert.equal((await tools.synthetic_mobile_tap({ x: 120, y: 230 })).success, true);
  assert.equal((await tools.synthetic_finish({})).success, true);
  assert.deepEqual(scenario.result().actions, ["browser", "appium", "mobile"]);
});

test("pilot fails if the agent reports completion without completing the scenario", async () => {
  let disconnected = false;
  const client = {
    createSession: async ({ tools }) => ({
      rpc: { tools: {
        initializeAndValidate: async () => ({}),
        getCurrentMetadata: async () => ({ tools: tools.definitions.map(({ name }) => ({ name })) }),
      } },
      sendAndWait: async () => ({ data: { content: "Done" } }),
      disconnect: async () => { disconnected = true; },
    }),
  };
  await assert.rejects(runSynthetic(client), /not verified/);
  assert.equal(disconnected, true);
});

test("pilot rejects unexpected runtime tools before sending a prompt", async () => {
  let sent = false;
  const client = {
    createSession: async ({ tools }) => ({
      rpc: { tools: {
        initializeAndValidate: async () => ({}),
        getCurrentMetadata: async () => ({
          tools: [...tools.definitions.map(({ name }) => ({ name })), { name: "shell" }],
        }),
      } },
      sendAndWait: async () => { sent = true; },
      disconnect: async () => {},
    }),
  };
  await assert.rejects(runSynthetic(client), /tool isolation failed/);
  assert.equal(sent, false);
});
