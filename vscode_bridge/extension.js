"use strict";
const vscode = require("vscode");
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const crypto = require("node:crypto");
const {ExistingConnection, OwnerRouter, BridgeError} = require("./transport");
const {createServer} = require("./server");

function activate(context) {
  const connections = new Map();
  function discover() {
    // Each local extension host owns its own Codex child. Do not attach to
    // terminals, other executables, or processes belonging to another host.
    const extension = vscode.extensions.getExtension("openai.chatgpt");
    if (!extension) return [];
    const root = path.resolve(extension.extensionPath).toLowerCase() + path.sep;
    for (const child of process._getActiveHandles()) {
      if (!child || !Array.isArray(child.spawnargs) || !child.stdout || !child.stdin ||
          child.exitCode != null || child.killed) continue;
      const executable = path.resolve(child.spawnfile || "").toLowerCase();
      if (!executable.startsWith(root) || path.basename(executable) !== "codex.exe" ||
          !child.spawnargs.includes("app-server")) continue;
      if (!connections.has(child)) connections.set(child, new ExistingConnection(child));
    }
    for (const [child, transport] of connections) {
      if (child.exitCode != null || child.killed || child.stdin.destroyed) {
        transport.dispose();
        connections.delete(child);
      }
    }
    return [...connections.values()];
  }
  const router = new OwnerRouter(discover);
  const token = crypto.randomBytes(32).toString("hex");
  const directory = path.join(process.env.LOCALAPPDATA || os.homedir(),
    "CodexPixelWatchtower", "bridge-v1");
  fs.mkdirSync(directory, {recursive: true});
  const record = path.join(directory, String(process.pid) + ".json");
  const server = createServer(router, token, () => ({
    version: 1, connections: discover().length, pid: process.pid
  }));
  server.listen(0, "127.0.0.1", () => {
    fs.writeFileSync(record, JSON.stringify({
      version: 1, pid: process.pid, port: server.address().port, token,
      roots: (vscode.workspace.workspaceFolders || []).map(folder => folder.uri.fsPath)
    }), {mode: 0o600});
  });
  context.subscriptions.push(vscode.commands.registerCommand("codexPixelBridge.status", () => {
    vscode.window.showInformationMessage("Codex Watchtower bridge: " + discover().length + " local connection(s).");
  }));
  context.subscriptions.push({dispose() {
    server.close();
    for (const connection of connections.values()) connection.dispose();
    try { fs.unlinkSync(record); } catch {}
  }});
}
module.exports = {activate};
