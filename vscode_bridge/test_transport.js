"use strict";
const assert = require("node:assert/strict");
const {EventEmitter} = require("node:events");
const {ExistingConnection, OwnerRouter} = require("./transport");
const tid = "a1234567-1234-1234-1234-123456789abc";
const did = "b1234567-1234-1234-1234-123456789abc";

async function main() {
  const child = new EventEmitter();
  child.exitCode = null;
  child.stdout = new EventEmitter();
  let originalBytes = Buffer.alloc(0);
  child.stdout.on("data", chunk => {originalBytes = Buffer.concat([originalBytes, chunk]);});
  child.stdin = {destroyed: false, write(line, encoding, callback) {
    const frame = JSON.parse(line);
    const response = Buffer.from(JSON.stringify({id: frame.id, result: {text: "中文消息"}}) + "\n");
    const split = response.indexOf(Buffer.from("中文")) + 1;
    setImmediate(() => {
      child.stdout.emit("data", response.subarray(0, split));
      child.stdout.emit("data", response.subarray(split));
      callback();
    });
  }};
  const connection = new ExistingConnection(child);
  const result = await connection.call("thread/read", {threadId: tid});
  assert.equal(result.text, "中文消息");
  assert.equal(JSON.parse(originalBytes.toString("utf8")).result.text, "中文消息");
  connection.dispose();

  for (const status of [{type: "active", activeFlags: []},
                        {type: "active", activeFlags: ["waitingOnApproval"]}]) {
    const calls = [];
    const owner = {async call(method) {
      calls.push(method);
      if (method === "thread/loaded/list") return {data: [tid]};
      if (method === "thread/read") return {thread: {id: tid, status}};
      throw new Error("Must not start another running turn");
    }};
    const router = new OwnerRouter(() => [owner]);
    await assert.rejects(router.send({threadId: tid, text: "reply", deliveryId: did}),
      error => ["busy", "waiting"].includes(error.code));
    assert.deepEqual(calls, ["thread/loaded/list", "thread/read"]);
  }
  const calls = [];
  const owner = {async call(method) {
    calls.push(method);
    if (method === "thread/loaded/list") return {data: [tid]};
    if (method === "thread/read") return {thread: {id: tid, status: {type: "idle"}}};
    return {turn: {id: "new-turn"}};
  }};
  const router = new OwnerRouter(() => [owner]);
  const input = {threadId: tid, text: "reply", deliveryId: did};
  const first = await router.send(input);
  assert.deepEqual(await router.send(input), first);
  assert.equal(calls.filter(method => method === "turn/start").length, 1);
  await assert.rejects(router.send({...input, text: "different"}), error => error.code === "invalid");
  console.log("PASS: UTF-8 split, original stream preserved, busy/waiting rejected, delivery deduplicated");
}
main().catch(error => {console.error(error); process.exitCode = 1;});
