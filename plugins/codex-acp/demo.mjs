import { createInterface } from "node:readline";

function send(frame) {
  process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...frame }) + "\n");
}

for await (const line of createInterface({ input: process.stdin })) {
  const { id, method, params } = JSON.parse(line);
  if (id === undefined) continue;
  if (method === "initialize") {
    send({ id, result: { protocolVersion: 1, agentCapabilities: {}, agentInfo: { name: "offline-check", version: "1" } } });
  } else if (method === "session/new") {
    send({ id, result: { sessionId: "demo" } });
  } else if (method === "session/prompt") {
    for (const text of ["ACP 自检成功。\n", params.prompt.at(-1).text]) {
      send({ method: "session/update", params: { sessionId: "demo", update: {
        sessionUpdate: "agent_message_chunk", content: { type: "text", text }
      } } });
    }
    send({ id, result: { stopReason: "end_turn" } });
  } else {
    send({ id, error: { code: -32601, message: "Method not found" } });
  }
}
