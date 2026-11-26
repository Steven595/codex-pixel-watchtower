"use strict";
const http = require("node:http");
const {BridgeError} = require("./transport");

function createServer(router, token, health) {
  return http.createServer(async (request, response) => {
    response.setHeader("Content-Type", "application/json; charset=utf-8");
    response.setHeader("Cache-Control", "no-store");
    const reply = (code, value) => { response.writeHead(code); response.end(JSON.stringify(value)); };
    if (request.headers.origin || request.headers.authorization !== "Bearer " + token)
      return reply(403, {error: "unauthorized"});
    if (request.method !== "POST" || !["/owner", "/send", "/health"].includes(request.url))
      return reply(404, {error: "not_found"});
    let size = 0;
    const parts = [];
    try {
      for await (const chunk of request) {
        size += chunk.length;
        if (size > 256 * 1024) throw new BridgeError("Request too large", "invalid");
        parts.push(chunk);
      }
      const params = JSON.parse(Buffer.concat(parts).toString("utf8") || "{}");
      if (request.url === "/health") return reply(200, health());
      if (request.url === "/owner") {
        await router.owner(params.threadId);
        return reply(200, {owner: true, threadId: params.threadId});
      }
      return reply(200, await router.send(params));
    } catch (error) {
      reply(409, {error: error.code || "bridge_error", message: error.message});
    }
  });
}
module.exports = {createServer};
