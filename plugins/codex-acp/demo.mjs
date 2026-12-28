import { createInterface } from "node:readline";

function send(frame) {
  process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...frame }) + "\n");
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function update(sessionId, update) {
  send({ method: "session/update", params: { sessionId, update } });
}

function textChunk(sessionId, text) {
  update(sessionId, { sessionUpdate: "agent_message_chunk", content: { type: "text", text } });
}

const sessions = new Map();

async function handlePrompt(id, sessionId, prompt) {
  const last = prompt.at(-1).text;

  if (last.includes("[demo-tool-progress]")) {
    update(sessionId, {
      sessionUpdate: "tool_call",
      toolCallId: "t-1",
      title: "运行离线自检命令",
      kind: "execute",
      status: "in_progress",
      rawInput: { cmd: "echo offline-check" },
    });
    await sleep(300);
    update(sessionId, {
      sessionUpdate: "tool_call_update",
      toolCallId: "t-1",
      status: "completed",
      content: [{ type: "content", content: { type: "text", text: "offline-check" } }],
    });
    textChunk(sessionId, "离线工具进度自检通过。");
    send({ id, result: { stopReason: "end_turn" } });
    return;
  }

  if (last.includes("[demo-permission]")) {
    const answer = await new Promise((resolve) => {
      const timer = setTimeout(() => resolve("TIMEOUT_NO_REPLY"), 4000);
      sessions.set(sessionId, (frame) => {
        clearTimeout(timer);
        resolve(frame?.result?.outcome || frame);
      });
      send({
        id: "perm-req-1",
        method: "session/request_permission",
        params: {
          sessionId,
          toolCall: { toolCallId: "perm-tool-1", title: "请求写入工作目录外文件", kind: "edit" },
          options: [
            { optionId: "opt-allow-once", name: "Allow once", kind: "allow_once" },
            { optionId: "opt-reject-once", name: "Reject once", kind: "reject_once" },
          ],
        },
      });
    });
    textChunk(sessionId, `PERMISSION_OUTCOME_JSON=${JSON.stringify(answer)}`);
    send({ id, result: { stopReason: "end_turn" } });
    return;
  }

  if (last.includes("[demo-silent-after-work]")) {
    update(sessionId, {
      sessionUpdate: "tool_call",
      toolCallId: "silent-t1",
      title: "完成前置准备命令",
      kind: "execute",
      status: "completed",
      rawInput: { cmd: "echo step-1-ready" },
      content: [{ type: "content", content: { type: "text", text: "step-1-ready" } }],
    });
    textChunk(sessionId, "第一步准备工作已完成，开始深入推理后续实现。\n");
    // 持续保持进程活着但不再发任何协议帧，供测试验证“空闲超时”真正生效
    setInterval(() => {}, 60000);
    return;
  }

  // 默认：本地回显（不调用任何模型）
  for (const text of ["ACP 自检成功。\n", last]) {
    textChunk(sessionId, text);
  }
  send({ id, result: { stopReason: "end_turn" } });
}

const rl = createInterface({ input: process.stdin });
rl.on("line", (line) => {
  let frame;
  try {
    frame = JSON.parse(line);
  } catch {
    return;
  }
  const { id, method, params } = frame;
  if (frame.id === "perm-req-1" && !method) {
    for (const cb of sessions.values()) cb(frame);
    sessions.clear();
    return;
  }
  if (id === undefined) return;
  if (method === "initialize") {
    send({
      id,
      result: { protocolVersion: 1, agentCapabilities: {}, agentInfo: { name: "offline-check", version: "2" } },
    });
  } else if (method === "session/new") {
    send({
      id,
      result: {
        sessionId: "demo",
        configOptions: [
          { id: "model", name: "Model", category: "model", type: "select", currentValue: "demo-model", options: [{ value: "demo-model", name: "Demo" }] },
        ],
      },
    });
  } else if (method === "session/set_mode" || method === "session/set_config_option") {
    send({ id, result: {} });
  } else if (method === "session/prompt") {
    void handlePrompt(id, params.sessionId || "demo", params.prompt || []);
  } else {
    send({ id, error: { code: -32601, message: "Method not found" } });
  }
});
