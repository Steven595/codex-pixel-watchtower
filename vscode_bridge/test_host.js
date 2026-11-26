"use strict";
// A disposable host fixture using the SAME modules as the installed extension.
const {spawn} = require("node:child_process");
const crypto = require("node:crypto");
const readline = require("node:readline");
const {ExistingConnection, OwnerRouter} = require("./transport");
const {createServer} = require("./server");

const child = spawn(process.argv[2], ["app-server", "--stdio"], {
  env: {...process.env, CODEX_HOME: process.argv[3], NO_PROXY: "127.0.0.1,localhost",
        no_proxy: "127.0.0.1,localhost", HTTP_PROXY: "", HTTPS_PROXY: "", ALL_PROXY: ""},
  windowsHide: true, stdio: ["pipe", "pipe", "ignore"]
});
const original = new ExistingConnection(child);
const bridge = new ExistingConnection(child);
const router = new OwnerRouter(() => [bridge]);
const token = crypto.randomBytes(32).toString("hex");
const server = createServer(router, token, () => ({version: 1, connections: 1}));
const completions = new Map();
let incoming = "";
child.stdout.on("data", bytes => {
  incoming += bytes.toString("utf8");
  let nl;
  while ((nl = incoming.indexOf("\n")) >= 0) {
    let frame;
    try { frame = JSON.parse(incoming.slice(0, nl)); } catch {}
    incoming = incoming.slice(nl + 1);
    if (frame && frame.method === "turn/completed")
      completions.set(frame.params.turn.id, frame.params.turn);
  }
});
function say(value) { process.stdout.write(JSON.stringify(value) + "\n"); }
async function completed(id) {
  for (let i = 0; i < 200; i++) {
    if (completions.has(id)) return completions.get(id);
    await new Promise(resolve => setTimeout(resolve, 50));
  }
  throw new Error("Turn did not complete");
}
(async () => {
  await original.call("initialize", {clientInfo: {name: "watchtower-test-host", version: "1"},
                                    capabilities: {experimentalApi: true}});
  child.stdin.write(JSON.stringify({method: "initialized"}) + "\n");
  const started = await original.call("thread/start", {cwd: process.argv[3]});
  const threadId = started.thread.id;
  const seeded = await original.call("turn/start", {
    threadId, input: [{type: "text", text: "SEED_TEST_CONTEXT", text_elements: []}]
  });
  const seedResult = await completed(seeded.turn.id);
  if (seedResult.status !== "completed") throw new Error("Seed failed: " + JSON.stringify(seedResult));
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  say({port: server.address().port, token, threadId, version: 1});
  const lines = readline.createInterface({input: process.stdin});
  for await (const line of lines) {
    const input = JSON.parse(line);
    if (input.method === "check") {
      const turn = await completed(input.turnId);
      const result = await original.call("thread/read", {threadId, includeTurns: true});
      say({status: turn.status, thread: result.thread});
    } else if (input.method === "quit") break;
  }
  server.close();
  original.dispose();
  bridge.dispose();
  child.stdin.end();
  setTimeout(() => {child.kill(); process.exit(0);}, 1000).unref();
})().catch(error => {say({error: String(error)}); child.kill(); process.exitCode = 1;});
