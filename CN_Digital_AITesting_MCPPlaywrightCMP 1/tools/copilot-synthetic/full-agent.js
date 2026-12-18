import { CopilotClient, RuntimeConnection, ToolSet, defineTool } from "@microsoft/copilot-sdk";
import { homedir } from "node:os";
import { mkdtemp, rm } from "node:fs/promises";
import { join } from "node:path";
import { createInterface } from "node:readline";

const readline = createInterface({ input: process.stdin, crlfDelay: Infinity });
const input = readline[Symbol.asyncIterator]();
const output = value => process.stdout.write(JSON.stringify(value) + "\n");
const failure = reason => ({
  textResultForLlm: String(reason || "Tool request was rejected.").slice(0, 4000),
  resultType: "failure",
});

async function main() {
  const first = await input.next();
  if (first.done) return;
  const start = JSON.parse(first.value);
  if (start.type !== "start" || !Array.isArray(start.tools) ||
      typeof start.goal !== "string" || typeof start.system !== "string" ||
      !Number.isSafeInteger(start.timeoutMs) || start.timeoutMs < 1000) {
    throw new Error("Invalid Copilot initialization");
  }

  const requestedModel = process.env.COPILOT_FULL_MODEL?.trim();
  const pending = new Map();
  const definitions = new Map();
  const availableTools = new ToolSet().addBuiltIn("task_complete");
  let activeCallId = null;
  let session;
  let stopped = false;
  let protocolError = null;
  let workingDirectory;

  const resolvePending = result => {
    for (const resolve of pending.values()) resolve(result);
    pending.clear();
    activeCallId = null;
  };

  for (const entry of start.tools) {
    const fn = entry?.function;
    if (entry?.type !== "function" || !fn?.name || definitions.has(fn.name) || !fn.parameters) {
      throw new Error("Invalid or duplicate Copilot tool definition");
    }
    definitions.set(fn.name, defineTool(fn.name, {
      description: fn.description || fn.name,
      parameters: fn.parameters,
      skipPermission: true,
      handler: async args => {
        if (stopped) return failure("The test session is stopping; do not start another action.");
        if (activeCallId !== null) {
          return failure("Only one UI action may run at a time. Wait for the current tool result.");
        }
        const callId = `tool-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
        activeCallId = callId;
        const resultPromise = new Promise(resolve => pending.set(callId, resolve));
        output({ type: "tool_call", callId, name: fn.name, arguments: args || {} });
        try {
          return await resultPromise;
        } finally {
          pending.delete(callId);
          if (activeCallId === callId) activeCallId = null;
        }
      },
    }));
    availableTools.addCustom(fn.name);
  }

  const runtimeEnv = {};
  for (const name of ["PATH", "SystemRoot", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE",
                      "APPDATA", "LOCALAPPDATA", "HOMEDRIVE", "HOMEPATH", "COMSPEC"]) {
    if (process.env[name]) runtimeEnv[name] = process.env[name];
  }
  runtimeEnv.COPILOT_TELEMETRY_DISABLED = "true";
  workingDirectory = await mkdtemp(join(process.env.TEMP || process.env.SystemRoot || "C:\\Windows", "copilot-mobile-"));
  const client = new CopilotClient({
    mode: "coding-agent",
    github: { useLoggedInUser: true },
    runtime: RuntimeConnection.forSpawnedStdio({
      env: runtimeEnv,
      baseDirectory: join(homedir(), ".copilot"),
      workingDirectory,
    }),
  });

  try {
    await client.start();
    const auth = await client.getAuthStatus();
    if (!auth.isAuthenticated) throw new Error("Copilot account is not signed in");
    if (requestedModel) {
      const availableModels = await client.listModels();
      if (!availableModels.some(model => model.id === requestedModel)) {
        throw new Error("Configured Copilot model is unavailable to the signed-in account");
      }
    }
    session = await client.createSession({
      ...(requestedModel ? { model: requestedModel } : {}),
      streaming: true,
      enableConfigDiscovery: false,
      github: { telemetryEnabled: false },
      inference: { allowMultipleToolCalls: false },
      systemMessage: {
        mode: "append",
        content: start.system +
          "\nYou own the full test-case observe, choose-tool, act, inspect, recover, and report loop. " +
          "The provided tools are callable in this session; each handler runs that one requested " +
          "tool through the project's allowlisted MCP bridge and returns its result with a fresh " +
          "UI observation. Continue in this same session until every authored step has an outcome. " +
          "Do not finish a step based only on a tool's transport success.",
      },
      instructions: { skipCustomInstructions: true },
      skills: { enabled: false },
      mcp: { servers: {} },
      tools: { availableTools: availableTools.toArray(), definitions: [...definitions.values()] },
    });

    session.on(event => {
      if (event.type === "tool.execution_start" || event.type === "tool.execution_complete" ||
          event.type === "session.idle") {
        const toolName = typeof event.data?.toolName === "string" ? event.data.toolName : undefined;
        output({ type: "event", eventType: event.type, toolName });
      }
    });
    await session.rpc.tools.initializeAndValidate();
    const metadata = await session.rpc.tools.getCurrentMetadata();
    const actual = new Set(metadata.tools?.map(tool => tool.name));
    const allowedNames = new Set([...definitions.keys(), "task_complete"]);
    if (!metadata.tools || [...definitions.keys()].some(name => !actual.has(name)) ||
        [...actual].some(name => !allowedNames.has(name))) {
      throw new Error("Copilot SDK tool isolation failed");
    }
    const currentModel = await session.rpc.model.getCurrent();
    output({ type: "ready", provider: currentModel.providerId || "github-copilot",
             model: currentModel.modelId || requestedModel || "Copilot account default" });

    const abortSession = async () => {
      try { await session.abort(); } catch { /* session may already be idle */ }
    };
    const inputPump = (async () => {
      while (true) {
        const next = await input.next();
        if (next.done) {
          if (!stopped) {
            stopped = true;
            resolvePending(failure("The host closed the tool bridge."));
            await abortSession();
          }
          return;
        }
        let message;
        try {
          message = JSON.parse(next.value);
        } catch {
          protocolError = "Invalid message received from the tool host";
          stopped = true;
          resolvePending(failure(protocolError));
          await abortSession();
          return;
        }
        if (message.type === "tool_result" && typeof message.callId === "string") {
          const resolve = pending.get(message.callId);
          if (!resolve) {
            protocolError = "Tool result did not match an active request";
            stopped = true;
            resolvePending(failure(protocolError));
            await session.abort().catch(() => {});
            return;
          }
          resolve(message.result || failure("Tool host returned an empty result."));
          continue;
        }
        if (message.type === "stop") {
          stopped = true;
          resolvePending(failure("The host requested that the Copilot session stop."));
          await abortSession();
          return;
        }
        protocolError = "Unexpected message received from the tool host";
        stopped = true;
        resolvePending(failure(protocolError));
        await abortSession();
        return;
      }
    })();

    try {
      await session.sendAndWait({
        prompt: start.goal,
        attachments: Array.isArray(start.attachments) ? start.attachments : [],
        agentMode: "autopilot",
      }, start.timeoutMs);
      if (protocolError) throw new Error(protocolError);
      output(stopped ? { type: "stopped" } : { type: "completed" });
    } finally {
      if (!stopped) {
        stopped = true;
        resolvePending(failure("The Copilot turn has ended."));
      }
      readline.close();
      await inputPump.catch(() => {});
    }
  } finally {
    try {
      if (session) await session.disconnect();
    } finally {
      try {
        await client.stop();
      } finally {
        readline.close();
        if (workingDirectory) await rm(workingDirectory, { recursive: true, force: true });
      }
    }
  }
}

main().catch(error => {
  // Keep prompts, credentials, and tool arguments out of the bridge diagnostics.
  console.error(`Copilot SDK bridge failed (${error?.constructor?.name || "Error"})`);
  output({ error: "Copilot SDK initialization or agent session failed" });
  process.exitCode = 1;
});
