import { CopilotClient, RuntimeConnection, defineTool } from "@microsoft/copilot-sdk";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const screens = [
  { surface: "browser", label: "Begin setup", bounds: [20, 40, 220, 100] },
  { surface: "native", label: "Accept", bounds: [20, 120, 220, 180] },
  { surface: "native", label: "Finish", bounds: [20, 200, 220, 260] },
  { surface: "native", label: "Setup complete" },
];

export function syntheticScenario() {
  let step = 0;
  const actions = [];
  let finished = false;
  const noArgs = { type: "object", properties: {}, additionalProperties: false };
  const indexArg = {
    type: "object",
    properties: { index: { type: "integer", minimum: 0 } },
    required: ["index"],
    additionalProperties: false,
  };
  const coordinateArgs = {
    type: "object",
    properties: { x: { type: "integer" }, y: { type: "integer" } },
    required: ["x", "y"],
    additionalProperties: false,
  };
  const inspect = () => ({ ...screens[step], index: step < 3 ? 0 : null });
  const advance = (name, expectedStep) => {
    if (step !== expectedStep) {
      return { success: false, error: "Action is not valid on the current synthetic screen." };
    }
    actions.push(name);
    step += 1;
    return { success: true, screen: inspect() };
  };
  const tools = [
    defineTool("synthetic_inspect", {
      description: "Read the current synthetic screen. There is no real device.",
      parameters: noArgs,
      skipPermission: true,
      handler: async () => inspect(),
    }),
    defineTool("synthetic_browser_click", {
      description: "Simulate a browser/CDP click on the current synthetic element index.",
      parameters: indexArg,
      skipPermission: true,
      handler: async ({ index }) => index === 0
        ? advance("browser", 0)
        : { success: false, error: "Unknown current synthetic element index." },
    }),
    defineTool("synthetic_appium_click", {
      description: "Simulate an Appium native click on the current synthetic element index.",
      parameters: indexArg,
      skipPermission: true,
      handler: async ({ index }) => index === 0
        ? advance("appium", 1)
        : { success: false, error: "Unknown current synthetic element index." },
    }),
    defineTool("synthetic_mobile_tap", {
      description: "Simulate a Mobile MCP tap at the centre of the current synthetic bounds.",
      parameters: coordinateArgs,
      skipPermission: true,
      handler: async ({ x, y }) => {
        if (step !== 2 || x !== 120 || y !== 230) {
          return { success: false, error: "Coordinates are not the current synthetic target centre." };
        }
        return advance("mobile", 2);
      },
    }),
    defineTool("synthetic_finish", {
      description: "Finish only when the synthetic screen shows Setup complete.",
      parameters: noArgs,
      skipPermission: true,
      handler: async () => {
        if (step !== 3) {
          return { success: false, error: "The synthetic goal has not been reached." };
        }
        finished = true;
        return { success: true };
      },
    }),
  ];
  return {
    tools,
    result: () => ({ finished, actions: [...actions], screen: inspect() }),
  };
}

export async function runSynthetic(client, model = "auto") {
  const scenario = syntheticScenario();
  const session = await client.createSession({
    model,
    enableConfigDiscovery: false,
    github: { telemetryEnabled: false },
    inference: { allowMultipleToolCalls: false },
    instructions: { skipCustomInstructions: true },
    skills: { enabled: false },
    mcp: { servers: {} },
    tools: {
      availableTools: scenario.tools.map(tool => tool.name),
      definitions: scenario.tools,
    },
  });
  try {
    await session.rpc.tools.initializeAndValidate();
    const metadata = await session.rpc.tools.getCurrentMetadata();
    const expected = new Set(scenario.tools.map(tool => tool.name));
    const actual = new Set(metadata.tools?.map(tool => tool.name));
    if (!metadata.tools || metadata.tools.length !== expected.size ||
        actual.size !== expected.size || [...actual].some(name => !expected.has(name))) {
      throw new Error("SDK tool isolation failed; refusing to send the synthetic prompt.");
    }
    const response = await session.sendAndWait({
      prompt: "This is a fictional simulation, not a real device. Inspect the screen. " +
        "Click Begin setup using synthetic_browser_click, click Accept using " +
        "synthetic_appium_click, then tap Finish using synthetic_mobile_tap at the " +
        "centre of its current bounds. Inspect as needed, and call synthetic_finish " +
        "only after Setup complete is visible.",
    }, 180000);
    const result = scenario.result();
    if (!response || !result.finished ||
        result.actions.join(",") !== "browser,appium,mobile") {
      throw new Error("Synthetic goal was not verified through all three simulated tools.");
    }
    return result;
  } finally {
    await session.disconnect();
  }
}

async function main() {
  const env = {};
  for (const name of ["PATH", "SystemRoot", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH", "COMSPEC"]) {
    if (process.env[name]) env[name] = process.env[name];
  }
  env.COPILOT_TELEMETRY_DISABLED = "true";
  const client = new CopilotClient({
    mode: "coding-agent",
    github: { useLoggedInUser: true },
    runtime: RuntimeConnection.forSpawnedStdio({
      env, baseDirectory: join(homedir(), ".copilot"),
      workingDirectory: join(process.env.SystemRoot || "C:\\Windows", "Temp"),
    }),
  });
  try {
    await client.start();
    const auth = await client.getAuthStatus();
    if (!auth.isAuthenticated) {
      throw new Error("Copilot SDK cannot access the signed-in CLI account");
    }
    const result = await runSynthetic(client, process.env.COPILOT_SYNTHETIC_MODEL || "auto");
    console.log(`Synthetic pilot passed: ${result.actions.join(" -> ")}`);
  } finally {
    const errors = await client.stop();
    if (errors.length) throw new AggregateError(errors, "Copilot runtime cleanup failed");
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  main().catch(error => {
    console.error(`Synthetic pilot failed: ${error.message}`);
    process.exitCode = 1;
  });
}
