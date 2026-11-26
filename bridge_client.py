"""Authenticated loopback client for the bridge in each VS Code extension host."""

import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path


class BridgeError(RuntimeError):
    def __init__(self, message, code="bridge_error"):
        super().__init__(message)
        self.code = code


MESSAGES = {
    "not_owner": "还没连接到这条聊天的原会话，请确认本机通信桥已启用。",
    "busy": "Codex 还在执行上一轮。等回复结束后，可以直接在小窗继续发送。",
    "waiting": "当前等待特定问题或审批，请先处理该请求，草稿已保留。",
    "unconfirmed": "发送结果未确认。请先等待记录更新，不要重复发送。",
    "timeout": "原会话连接暂时没有响应，草稿已保留。",
    "closed": "原会话连接已关闭，草稿已保留。",
    "ambiguous_owner": "原会话连接不唯一，草稿已保留。",
}


def records():
    folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CodexPixelWatchtower/bridge-v1"
    for record in folder.glob("*.json"):
        try:
            info = json.loads(record.read_text(encoding="utf8"))
            port, token = info.get("port"), info.get("token")
            if info.get("version") == 1 and isinstance(port, int) and 1 <= port <= 65535 and (
                    isinstance(token, str) and len(token) == 64):
                yield info
        except (OSError, ValueError, AttributeError):
            continue


def request(info, route, payload, *, timeout=5):
    req = urllib.request.Request(
        f"http://127.0.0.1:{info['port']}/{route}", data=json.dumps(payload).encode("utf8"),
        headers={"Authorization": "Bearer " + info["token"], "Content-Type": "application/json"},
        method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as reply:
            result = json.loads(reply.read(64 * 1024))
    except urllib.error.HTTPError as exc:
        try:
            result = json.loads(exc.read(64 * 1024))
        except (ValueError, OSError):
            result = {"error": "bridge_error"}
    except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
        raise BridgeError("通信桥暂时不可用。", "connection") from exc
    if not isinstance(result, dict):
        raise BridgeError("通信桥返回了无效响应。", "invalid")
    if result.get("error"):
        code = result["error"]
        raise BridgeError(MESSAGES.get(code, "原会话拒绝了本次发送，草稿已保留。"), code)
    return result


def find_owner(thread_id):
    matches = []
    found = False
    for info in records():
        try:
            result = request(info, "owner", {"threadId": thread_id})
            found = True
            if result.get("owner") and result.get("threadId") == thread_id:
                matches.append(info)
        except BridgeError as exc:
            if exc.code != "connection":
                found = True
    if len(matches) > 1:
        raise BridgeError(MESSAGES["ambiguous_owner"], "ambiguous_owner")
    if not matches:
        raise BridgeError(
            MESSAGES["not_owner"] if found else "本机通信桥尚未启用。请安装后等待 VS Code 加载扩展。",
            "not_owner" if found else "not_installed")
    return matches[0]


def send_reply(thread_id, text, *, cancelled=None):
    owner = find_owner(thread_id)
    if cancelled and cancelled.is_set():
        raise BridgeError("发送已取消。", "cancelled")
    delivery_id = str(uuid.uuid4())
    # Never retry a POST: a lost reply may still mean Codex accepted the message.
    try:
        result = request(owner, "send", {"threadId": thread_id, "text": text,
                                        "deliveryId": delivery_id}, timeout=40)
    except BridgeError as exc:
        if exc.code == "connection":
            raise BridgeError(MESSAGES["unconfirmed"], "unconfirmed") from exc
        raise
    if result.get("status") != "sent" or result.get("threadId") != thread_id or (
            result.get("deliveryId") != delivery_id):
        raise BridgeError(MESSAGES["unconfirmed"], "unconfirmed")
    return result
