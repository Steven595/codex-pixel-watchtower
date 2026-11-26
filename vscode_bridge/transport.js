"use strict";
const crypto = require("node:crypto");
const {StringDecoder} = require("node:string_decoder");

class BridgeError extends Error {
  constructor(message, code = "bridge_error") { super(message); this.code = code; }
}

// Listen alongside Codex's own JSONL reader. The extension already ignores
// replies whose provider namespace isn't registered; its bytes and listeners
// are never replaced or suppressed.
class ExistingConnection {
  constructor(child) {
    this.child = child;
    this.prefix = "pixel-watchtower-" + crypto.randomUUID() + ":";
    this.pending = new Map();
    this.buffer = "";
    this.decoder = new StringDecoder("utf8");
    this.onData = chunk => this.consume(chunk);
    this.onExit = () => this.fail();
    child.stdout.on("data", this.onData);
    child.once("exit", this.onExit);
  }
  consume(chunk) {
    this.buffer += this.decoder.write(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
    let newline;
    while ((newline = this.buffer.indexOf("\n")) >= 0) {
      const line = this.buffer.slice(0, newline);
      this.buffer = this.buffer.slice(newline + 1);
      let message;
      try { message = JSON.parse(line); } catch { continue; }
      if (typeof message.id !== "string" || !message.id.startsWith(this.prefix) ||
          message.method || !this.pending.has(message.id)) continue;
      const item = this.pending.get(message.id);
      this.pending.delete(message.id);
      clearTimeout(item.timer);
      if (message.error) item.reject(new BridgeError(message.error.message || "Codex request failed", "codex_error"));
      else item.resolve(message.result || {});
    }
    // Codex imposes its own line bound as well. Do not retain unbounded output.
    if (this.buffer.length > 64 * 1024 * 1024) {
      this.buffer = "";
      this.fail();
    }
  }
  call(method, params, timeout = 12000) {
    if (this.child.exitCode != null || this.child.killed || this.child.stdin.destroyed)
      return Promise.reject(new BridgeError("Codex connection closed", "closed"));
    const id = this.prefix + crypto.randomUUID();
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new BridgeError("Codex response timed out",
          method === "turn/start" || method === "turn/steer" ? "unconfirmed" : "timeout"));
      }, timeout);
      this.pending.set(id, {resolve, reject, timer});
      try {
        this.child.stdin.write(JSON.stringify({id, method, params}) + "\n", "utf8", error => {
          if (!error || !this.pending.has(id)) return;
          clearTimeout(timer);
          this.pending.delete(id);
          reject(new BridgeError("Unable to confirm Codex delivery",
            method === "turn/start" ? "unconfirmed" : "closed"));
        });
      } catch {
        clearTimeout(timer);
        this.pending.delete(id);
        reject(new BridgeError("Codex write failed", method === "turn/start" ? "unconfirmed" : "closed"));
      }
    });
  }
  fail() {
    for (const item of this.pending.values()) {
      clearTimeout(item.timer);
      item.reject(new BridgeError("Codex connection closed", "unconfirmed"));
    }
    this.pending.clear();
  }
  dispose() {
    this.child.stdout.removeListener("data", this.onData);
    this.child.removeListener("exit", this.onExit);
    this.fail();
  }
}

class OwnerRouter {
  constructor(connections) {
    this.connections = connections;
    this.deliveries = new Map();
    this.running = new Set();
  }
  async owner(threadId) {
    const matches = [];
    for (const connection of this.connections()) {
      try {
        const loaded = await connection.call("thread/loaded/list", {}, 4000);
        if ((loaded.data || []).includes(threadId)) matches.push(connection);
      } catch { /* another connection can still own this thread */ }
    }
    if (matches.length !== 1) throw new BridgeError(
      matches.length ? "Multiple owners reported this thread" : "This host does not own the selected thread",
      matches.length ? "ambiguous_owner" : "not_owner");
    return matches[0];
  }
  async send(params) {
    const {threadId, text, deliveryId} = params;
    if (!/^[a-f0-9-]{36}$/i.test(threadId || "") || typeof text !== "string" ||
        !text.trim() || text.length > 48000 || !/^[a-f0-9-]{36}$/i.test(deliveryId || ""))
      throw new BridgeError("Invalid message request", "invalid");
    const key = deliveryId;
    const fingerprint = JSON.stringify([threadId, text]);
    const prior = this.deliveries.get(key);
    if (prior) {
      if (prior.fingerprint !== fingerprint) throw new BridgeError("Delivery id reused with another message", "invalid");
      return prior.promise;
    }
    if (this.running.has(threadId)) throw new BridgeError("A send is already pending for this thread", "busy");
    this.running.add(threadId);
    const promise = this.deliver(threadId, text, deliveryId).finally(() => this.running.delete(threadId));
    this.deliveries.set(key, {fingerprint, promise});
    // Retain recent results, including uncertain delivery, so retries never send twice.
    if (this.deliveries.size > 1000) this.deliveries.delete(this.deliveries.keys().next().value);
    return promise;
  }
  async deliver(threadId, text, deliveryId) {
    const connection = await this.owner(threadId);
    const snapshot = await connection.call("thread/read", {threadId});
    const thread = snapshot.thread;
    if (!thread || thread.id !== threadId) throw new BridgeError("Thread identity mismatch", "identity");
    const status = thread.status || {};
    const flags = status.activeFlags || [];
    if (flags.includes("waitingOnApproval") || flags.includes("waitingOnUserInput"))
      throw new BridgeError("The original thread is waiting for a specific approval or answer", "waiting");
    if (status.type === "active")
      throw new BridgeError("The original thread is still running. Wait for its reply before sending again.", "busy");
    const result = await connection.call("turn/start", {
      threadId, clientUserMessageId: deliveryId,
      input: [{type: "text", text, text_elements: []}]
    }, 30000);
    if (!result.turn || !result.turn.id) throw new BridgeError("Delivery was not confirmed", "unconfirmed");
    return {status: "sent", threadId, turnId: result.turn.id, deliveryId};
  }
}
module.exports = {ExistingConnection, OwnerRouter, BridgeError};
