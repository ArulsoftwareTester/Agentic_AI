import { CopilotClient, RuntimeConnection, defineTool } from "@microsoft/copilot-sdk";
import { homedir } from "node:os";
import { mkdtemp, rm } from "node:fs/promises";
import { join } from "node:path";
import { createInterface } from "node:readline";

const stages = new Set(["get_started", "next", "generic_click", "generic_assert",
  "generic_navigate", "generic_compound"]);
const allowedResults = {
  observe: new Set(["browser_ready", "setup_ready", "consent_ready", "native_ready",
    "navigation_ready", "next_ready", "goal_met", "unavailable"]),
  wait: new Set(["waited", "rejected"]),
  browser_click: new Set(["acted", "rejected", "failed"]),
  appium_tap: new Set(["acted", "rejected", "failed"]),
  mobile_tap: new Set(["acted", "rejected", "failed"]),
  navigate: new Set(["acted", "rejected", "failed"]),
  advance: new Set(["advanced", "rejected"]),
  finish: new Set(["verified", "rejected"]),
};

async function main() {
  const stage = process.argv[2];
  if (!stages.has(stage)) throw new Error("Unsupported work-profile stage");
  let operations = ["observe", "wait", "browser_click", "appium_tap", "mobile_tap", "finish"];
  if (stage === "generic_navigate") operations = ["observe", "wait", "navigate", "finish"];
  if (stage === "generic_assert") operations = ["observe", "finish"];
  if (stage === "generic_click") operations = ["observe", "wait", "browser_click", "appium_tap", "mobile_tap", "finish"];
  if (stage === "generic_compound") operations = ["observe", "wait", "browser_click", "appium_tap", "mobile_tap", "advance", "finish"];
  const lines = createInterface({ input: process.stdin, crlfDelay: Infinity })[Symbol.asyncIterator]();
  let serial = 0;
  const call = async operation => {
    const id = ++serial;
    process.stdout.write(JSON.stringify({ id, operation }) + "\n");
    const reply = await lines.next();
    if (reply.done) throw new Error("Harness disconnected");
    const result = JSON.parse(reply.value);
    if (result.id !== id || !allowedResults[operation].has(result.status)) {
      throw new Error("Invalid harness response");
    }
    return { status: result.status };
  };
  const generic = stage.startsWith("generic_");
  const descriptions = {
    observe: generic
      ? "Inspect the locally checked target and expected state; returns only an allowlisted status."
      : "Inspect the current approved work-profile screen, returning only an allowlisted screen status.",
    wait: "Wait briefly for an approved screen transition before observing again.",
    browser_click: generic
      ? "Click the locally selected current browser target; its label remains local."
      : "Click Get started in the approved browser page, only during the get_started stage.",
    appium_tap: generic
      ? "Click the locally selected current native target through Appium."
      : "Tap Next on the approved setup screen through Appium, only during the next stage.",
    mobile_tap: generic
      ? "Click the locally selected native target through Mobile MCP using verified bounds."
      : "Retry the last approved action through Mobile MCP only if the harness permits it.",
    navigate: "Open the locally approved URL in the approved browser; the URL stays local.",
    advance: "Advance to the next locally approved action after next_ready.",
    finish: "Request completion; the harness verifies the expected current screen and action.",
  };
  const tools = operations.map(name => defineTool(name, {
    description: descriptions[name],
    parameters: { type: "object", properties: {}, additionalProperties: false },
    skipPermission: true,
    handler: async () => call(name),
  }));
  const env = {};
  for (const name of ["PATH", "SystemRoot", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH", "COMSPEC"]) {
    if (process.env[name]) env[name] = process.env[name];
  }
  env.COPILOT_TELEMETRY_DISABLED = "true";
  const workingDirectory = await mkdtemp(join(process.env.SystemRoot || "C:\\Windows", "Temp", "copilot-work-profile-"));
  const client = new CopilotClient({
    mode: "coding-agent",
    github: { useLoggedInUser: true },
    runtime: RuntimeConnection.forSpawnedStdio({
      env, baseDirectory: join(homedir(), ".copilot"), workingDirectory,
    }),
  });
  const stopOnInputEnd = () => {
    client.stop().catch(error => console.error(`Runtime shutdown failed: ${error.message}`));
  };
  process.stdin.on("end", stopOnInputEnd);
  try {
    await client.start();
    const auth = await client.getAuthStatus();
    if (!auth.isAuthenticated) throw new Error("Copilot account is not signed in");
    const session = await client.createSession({
      model: process.env.COPILOT_WORK_PROFILE_MODEL || "auto",
      enableConfigDiscovery: false,
      github: { telemetryEnabled: false },
      inference: { allowMultipleToolCalls: false },
      instructions: { skipCustomInstructions: true },
      skills: { enabled: false },
      mcp: { servers: {} },
      tools: { availableTools: operations, definitions: tools },
    });
    try {
      await session.rpc.tools.initializeAndValidate();
      const metadata = await session.rpc.tools.getCurrentMetadata();
      const actual = new Set(metadata.tools?.map(tool => tool.name));
      if (!metadata.tools || metadata.tools.length !== operations.length ||
          actual.size !== operations.length || operations.some(name => !actual.has(name))) {
        throw new Error("SDK tool isolation failed");
      }
      const goal = stage === "get_started"
        ? "Click Get started on browser_ready, then verify setup_ready."
        : stage === "next"
          ? "Tap Next on setup_ready, then verify consent_ready."
          : stage === "generic_navigate"
            ? "Call navigate once on navigation_ready and verify goal_met."
          : stage === "generic_compound"
            ? "Perform each locally selected target action in order. When observe returns next_ready, call advance; after the last action verify goal_met."
          : stage === "generic_click"
            ? "Perform the locally selected target action on browser_ready or native_ready; verify goal_met."
            : "Verify the locally selected assertion only when observe returns goal_met.";
      await session.sendAndWait({
        prompt: `You are operating one approved test step. ${goal} ` +
          "Call observe before acting and after each action. Never perform actions outside this step. " +
          (generic
            ? "Use browser_click for browser_ready or appium_tap for native_ready. " +
              "mobile_tap is an alternative initial native action, not a retry. " +
              "After an action, wait and observe if necessary. Do not retry or guess. "
            : "Use browser_click for Get started or appium_tap for Next. If an action does not advance, " +
              "wait and observe again; call mobile_tap only when the harness accepts it. ") +
          "Call finish only after the expected screen is observed. If blocked, stop without guessing.",
      }, 180000);
    } finally {
      await session.disconnect();
    }
  } finally {
    try {
      const errors = await client.stop();
      if (errors.length) throw new AggregateError(errors, "Copilot runtime cleanup failed");
    } finally {
      await rm(workingDirectory, { recursive: true, force: true });
    }
  }
  process.stdin.off("end", stopOnInputEnd);
  process.stdout.write(JSON.stringify({ done: true }) + "\n");
}

main().catch(error => {
  console.error(`Work-profile bridge failed: ${error.message}`);
  process.stdin.destroy();
  process.exitCode = 1;
});
