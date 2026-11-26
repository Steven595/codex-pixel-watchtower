"""Conversation transcripts and a stdio client for the Codex app server."""

from __future__ import annotations

import json
import os
import queue
import shutil
import sqlite3
import subprocess
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

from monitor import db_file, read_db, writer_present
from vscode_reply import ReplyError, ReplyUnconfirmed, relay_reply


class ChatError(RuntimeError):
    pass


class ChatUnconfirmed(ChatError):
    pass


@dataclass(frozen=True)
class Message:
    id: str
    role: str
    text: str


MAX_HISTORY = 50
MAX_TEXT = 36_000
MAX_ROLLOUT = 6 * 1024 * 1024


def message_text(content) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    values = []
    for part in content:
        if not isinstance(part, dict):
            continue
        value = part.get("text")
        if isinstance(value, str) and (value := value.strip()):
            values.append(value)
        elif str(part.get("type", "")).lower() in ("image", "input_image", "localimage", "local_image"):
            values.append("[图片]")
    return "\n".join(values)


def message_item(item: dict) -> Message | None:
    kind = str(item.get("type", "")).lower()
    if kind not in ("usermessage", "agentmessage"):
        return None
    role = "user" if kind == "usermessage" else "assistant"
    text = message_text(item.get("text", item.get("content")))
    if text:
        return Message(str(item.get("id") or ""), role,
                       text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "\n[这条消息过长，已截断]")
    return None


def message_event(row: dict, offset: int) -> Message | None:
    event = row.get("payload")
    if row.get("type") != "event_msg" or not isinstance(event, dict):
        return None
    if event.get("type") == "item_completed" and isinstance(event.get("item"), dict):
        return message_item(event["item"])
    if event.get("type") in ("user_message", "agent_message"):
        item = {"type": "usermessage" if event["type"] == "user_message" else "agentmessage",
                "text": event.get("message") or event.get("text"), "id": event.get("item_id") or f"legacy:{offset}"}
        return message_item(item)
    return None


def merge_message(rows: list[Message], message: Message):
    if message.id and any(item.id == message.id for item in rows):
        return
    if rows and (rows[-1].role, rows[-1].text) == (message.role, message.text):
        # Compatibility events on older clients may have no item ID.
        if not message.id or message.id.startswith("legacy:") or rows[-1].id.startswith("legacy:"):
            return
    rows.append(message)


class Transcript:
    def __init__(self, home: Path):
        self.home = home
        self.cache = {}

    def read(self, thread_id: str, rollout: Path | None) -> tuple[Message, ...]:
        history = db_file(self.home, "thread_history")
        plain = []
        projected = 0
        try:
            if history:
                with read_db(history) as db:
                    rows = db.execute("""
                        SELECT item_json FROM thread_items
                        WHERE thread_id=? AND item_type IN ('userMessage','agentMessage')
                        ORDER BY rollout_ordinal DESC LIMIT ?
                    """, (thread_id, MAX_HISTORY)).fetchall()
                    for (raw,) in reversed(rows):
                        item = json.loads(raw)
                        if isinstance(item, dict) and (entry := message_item(item)):
                            merge_message(plain, entry)
                    row = db.execute("select next_rollout_byte_offset from thread_history_projection_state "
                                     "where thread_id=?", (thread_id,)).fetchone()
                    if row and plain:
                        projected = row[0]
        except (sqlite3.Error, ValueError, OSError):
            pass
        if rollout is not None:
            try:
                stat = rollout.stat()
                start = max(0, stat.st_size - MAX_ROLLOUT, min(stat.st_size, projected))
                key = (rollout, start, stat.st_size, stat.st_mtime_ns, stat.st_ino)
                if thread_id not in self.cache or self.cache[thread_id][0] != key:
                    tail: list[Message] = []
                    with rollout.open("rb") as source:
                        if start:
                            source.seek(start - 1)
                            if source.read(1) != b"\n":
                                source.readline(MAX_ROLLOUT)
                        while chunk := source.readline(MAX_ROLLOUT):
                            offset = source.tell() - len(chunk)
                            if not chunk.endswith(b"\n"):
                                break
                            if b'"event_msg"' not in chunk:
                                continue
                            try:
                                row = json.loads(chunk)
                            except ValueError:
                                continue
                            if isinstance(row, dict) and (message := message_event(row, offset)):
                                merge_message(tail, message)
                                if len(tail) > MAX_HISTORY:
                                    del tail[0]
                    if len(self.cache) >= 12:
                        self.cache.pop(next(iter(self.cache)))
                    self.cache[thread_id] = (key, tuple(tail))
                for message in self.cache[thread_id][1]:
                    merge_message(plain, message)
            except OSError:
                pass
        return tuple(plain[-MAX_HISTORY:])


def find_codex() -> str | None:
    configured = os.environ.get("CODEX_PIXEL_CLI")
    if configured:
        path = Path(configured).expanduser()
        return str(path) if path.is_file() else None
    if path := shutil.which("codex.exe" if os.name == "nt" else "codex"):
        return path
    locations = [Path.home() / ".vscode/extensions", Path.home() / ".vscode-insiders/extensions"]
    if os.environ.get("VSCODE_EXTENSIONS"):
        locations.insert(0, Path(os.environ["VSCODE_EXTENSIONS"]))
    for location in locations:
        candidates = sorted(location.glob("openai.chatgpt-*/bin/windows-*/codex.exe"),
                            key=lambda file: file.parent.parent.parent.name, reverse=True)
        if candidates:
            return str(candidates[0])
    apps = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "WindowsApps"
    for install in sorted(apps.glob("OpenAI.Codex_*"), reverse=True):
        bundled = install / "app/resources/codex.exe"
        if bundled.is_file():
            return str(bundled)
    return None


def close_process(proc, lock):
    with lock:
        if proc.stdin and not proc.stdin.closed:
            try:
                proc.stdin.close()
            except OSError:
                pass
    try:
        proc.wait(1.5)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    if proc.stdout:
        proc.stdout.close()


class Rpc:
    """Messages from the reader are delivered on a worker thread, never on Tk."""

    def __init__(self, exe: str, home: Path, observer, *, extra=(), env=None):
        self.observer = observer
        self.pending: dict[int, queue.Queue] = {}
        self.pending_lock = threading.Lock()
        self.send_lock = threading.Lock()
        self.sequence = 0
        self.closed = threading.Event()
        self.proc = subprocess.Popen([exe, "app-server", "--stdio", *extra],
                                     env=(os.environ if env is None else env) | {"CODEX_HOME": str(home.resolve())},
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     encoding="utf-8", errors="replace", bufsize=1,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        try:
            for line in self.proc.stdout:
                try:
                    frame = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(frame, dict):
                    continue
                if "id" in frame and "method" not in frame:
                    with self.pending_lock:
                        target = self.pending.get(frame["id"])
                    if target is not None:
                        target.put(frame)
                else:
                    self.observer(self, frame)
        except (OSError, ValueError):
            pass
        finally:
            with self.pending_lock:
                for shelf in self.pending.values():
                    shelf.put(None)
            if not self.closed.is_set():
                self.observer(self, {"method": "$closed"})

    def write(self, frame):
        with self.send_lock:
            if self.closed.is_set():
                raise ChatError("Codex 连接已关闭。")
            try:
                self.proc.stdin.write(json.dumps(frame, ensure_ascii=True, separators=(",", ":")) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError) as exc:
                raise ChatError("无法向 Codex 发送消息。") from exc

    def call(self, method, params, *, timeout=35):
        box = queue.Queue()
        with self.pending_lock:
            self.sequence += 1
            request_id = self.sequence
            self.pending[request_id] = box
        try:
            try:
                self.write({"id": request_id, "method": method, "params": params})
            except ChatError as exc:
                if method == "turn/start":
                    raise ChatUnconfirmed("发送结果未确认，请先核对聊天记录再重试。") from exc
                raise
            try:
                frame = box.get(timeout=timeout)
            except queue.Empty as exc:
                if method == "turn/start":
                    raise ChatUnconfirmed("发送结果未确认，请先核对聊天记录再重试。") from exc
                raise ChatError("Codex 响应超时。") from exc
            if frame is None:
                if method == "turn/start":
                    raise ChatUnconfirmed("连接断开，发送结果未确认。请先核对聊天记录。")
                raise ChatError("Codex 连接意外断开。")
            if "error" in frame:
                error = frame["error"] or {}
                raise ChatError(str(error.get("message") or "Codex 拒绝了这次请求。")[:500])
            return frame.get("result") or {}
        finally:
            with self.pending_lock:
                self.pending.pop(request_id, None)

    def initialize(self):
        self.call("initialize", {"clientInfo": {"name": "codex-pixel-watchtower",
                                              "title": "Codex Pixel Watchtower", "version": "2.0.0"},
                                 "capabilities": {"experimentalApi": True}}, timeout=20)
        self.write({"method": "initialized"})

    def answer(self, request_id, result=None, error=None):
        self.write({"id": request_id, "error": error} if error else {"id": request_id, "result": result})

    def close(self):
        if self.closed.is_set():
            return
        self.closed.set()
        close_process(self.proc, self.send_lock)


def chat_name(value: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise ChatError("聊天名称不能为空。")
    if len(name) > 120:
        raise ChatError("聊天名称最多 120 个字符。")
    return name


def rename_chat(home: Path, thread_id: str, name: str, rpc_factory=Rpc):
    name = chat_name(name)
    exe = find_codex()
    if not exe:
        raise ChatError("找不到 Codex CLI，请先安装 Codex 扩展。")
    # Renaming is a metadata operation: no resume, writer takeover, model turn,
    # or background UI action is needed, including when VS Code owns the thread.
    rpc = rpc_factory(exe, home, lambda *_: None)
    try:
        rpc.initialize()
        rpc.call("thread/name/set", {"threadId": thread_id, "name": name})
        return name
    finally:
        rpc.close()


class ChatSession:
    """A single write-capable connection, shared by all overlay chat views."""

    def __init__(self, home: Path, events: queue.SimpleQueue, rpc_factory=Rpc):
        self.home, self.events, self.rpc_factory = home, events, rpc_factory
        self.rpc: Rpc | None = None
        self.thread_id = ""
        self.turn_id = ""
        self.lock = threading.RLock()
        self.cancelled = threading.Event()
        self.input_requests = {}

    def publish(self, kind, *args):
        self.events.put(("chat", (kind, *args)))

    def create(self, cwd: str, text: str, name: str = ""):
        """Create and send the first message on the same connection."""
        if self.cancelled.is_set():
            return
        with self.lock:
            if self.thread_id:
                self.publish("new_error", "", "请等哨塔当前一轮发送结束后再新建。")
                return
            self.thread_id = "__new__"
        rpc = None
        tid = ""
        try:
            folder = Path(cwd).expanduser()
            if not folder.is_absolute() or not folder.is_dir():
                raise ChatError("请选择一个存在的本地工作目录。")
            if not text.strip() or len(text) > 48_000:
                raise ChatError("请输入第一条消息，最多 48,000 字符。")
            name = chat_name(name) if name.strip() else ""
            exe = find_codex()
            if not exe:
                raise ChatError("找不到 Codex CLI，请先安装 Codex 扩展。")
            rpc = self.rpc_factory(exe, self.home, self.receive)
            with self.lock:
                self.rpc = rpc
            rpc.initialize()
            if self.cancelled.is_set():
                self.release(rpc)
                return
            result = rpc.call("thread/start", {"cwd": str(folder.resolve())})
            thread = result.get("thread") or {}
            tid = str(thread.get("id") or "")
            if not tid:
                raise ChatError("Codex 没有返回新聊天编号，消息未发送。")
            with self.lock:
                self.thread_id = tid
                self.turn_id = ""
            self.publish("created", tid, str(folder.resolve()), text)
            if name:
                rpc.call("thread/name/set", {"threadId": tid, "name": name})
                self.publish("renamed", tid, name)
            if self.cancelled.is_set():
                self.release(rpc)
                return
            self.start_turn(rpc, tid, text)
        except (ChatError, OSError) as exc:
            self.publish("send_error" if tid else "new_error", tid, str(exc),
                         "unconfirmed" if isinstance(exc, ChatUnconfirmed) else "")
            if rpc:
                self.release(rpc)
            else:
                with self.lock:
                    self.thread_id = self.turn_id = ""

    def start_turn(self, rpc, thread_id, text):
        response = rpc.call("turn/start", {
            "threadId": thread_id, "clientUserMessageId": str(uuid.uuid4()),
            "input": [{"type": "text", "text": text, "text_elements": []}]})
        turn_id = str(response.get("turn", {}).get("id") or "")
        if not turn_id:
            raise ChatUnconfirmed("Codex 未返回回合编号。请先核对聊天记录。")
        with self.lock:
            if self.rpc is rpc:
                self.turn_id = turn_id
        self.publish("sent", thread_id, text)

    def send(self, thread_id: str, text: str, context: dict | None = None):
        # The caller must distinguish an external writer from this tool's own turn.
        if self.cancelled.is_set():
            return
        with self.lock:
            if self.thread_id:
                self.publish("send_error", thread_id, "哨塔正在执行另一轮，请等它结束。")
                return
            if writer_present(self.home, thread_id) is True:
                if context and context.get("source") == "VS Code":
                    self.thread_id = thread_id
                    self.turn_id = "external"
                    self.publish("relay_started", thread_id)
                    threading.Thread(target=self.relay, args=(thread_id, text, context),
                                     daemon=True).start()
                else:
                    self.publish("send_error", thread_id, "此会话由其他客户端占用。请回原客户端回复，草稿已保留。",
                                 "busy")
                return
            self.thread_id = thread_id
            self.turn_id = ""
        rpc = None
        try:
            exe = find_codex()
            if not exe:
                raise ChatError("找不到 Codex CLI。请安装 Codex 扩展或设置 CODEX_PIXEL_CLI。")
            rpc = self.rpc_factory(exe, self.home, self.receive)
            with self.lock:
                self.rpc = rpc
            if self.cancelled.is_set():
                self.release(rpc)
                return
            rpc.initialize()
            if self.cancelled.is_set():
                self.release(rpc)
                return
            resumed = rpc.call("thread/resume", {"threadId": thread_id, "excludeTurns": True})
            if resumed.get("thread", {}).get("id") != thread_id:
                raise ChatError("Codex 没有返回选中的会话，消息未发送。")
            if resumed.get("thread", {}).get("status", {}).get("type") == "active":
                raise ChatError("选中的会话还有运行中的任务，消息未发送。")
            if self.cancelled.is_set():
                self.release(rpc)
                return
            self.start_turn(rpc, thread_id, text)
        except (ChatError, OSError) as exc:
            msg = str(exc)
            busy = "lock" in msg.lower() or "another process" in msg.lower() or "writer" in msg.lower()
            if busy:
                msg = "此会话已被另一客户端占用。草稿已保留。"
            self.publish("send_error", thread_id, msg,
                         "unconfirmed" if isinstance(exc, ChatUnconfirmed) else "busy" if busy else "")
            if rpc:
                self.release(rpc)
            else:
                with self.lock:
                    self.thread_id = self.turn_id = ""

    def relay(self, thread_id: str, text: str, context: dict):
        try:
            relay_reply(thread_id, text, context, cancelled=self.cancelled)
        except ReplyUnconfirmed as exc:
            self.publish("relay_error", thread_id, str(exc), "unconfirmed")
            self.release_external(thread_id)
            return
        except (ReplyError, OSError, RuntimeError) as exc:
            self.publish("relay_error", thread_id, str(exc), "busy")
            self.release_external(thread_id)
            return
        self.publish("relayed_sent", thread_id, text)
        # The owner keeps its writer lease even when idle. Never wait for that
        # lease to disappear; the next relay rechecks the owner's send button.
        self.release_external(thread_id)

    def release_external(self, thread_id: str):
        with self.lock:
            if self.rpc is not None or self.thread_id != thread_id:
                return
            self.thread_id = self.turn_id = ""
        self.publish("released", thread_id)

    def receive(self, rpc, frame):
        method = frame.get("method", "")
        with self.lock:
            if rpc is not self.rpc:
                return
            tid = self.thread_id
        data = frame.get("params") or {}
        if method == "$closed":
            # Release on the reader's failure, and report the possible partially written turn.
            self.publish("disconnected", tid)
            threading.Thread(target=self.release, args=(rpc,), daemon=True).start()
            return
        if data.get("threadId", tid) != tid:
            return
        if "id" in frame:
            self.server_request(rpc, tid, frame["id"], method, data)
        elif method == "turn/started":
            with self.lock:
                self.turn_id = str(data.get("turn", {}).get("id") or "")
        elif method in ("item/agentMessage/delta", "item/completed", "turn/completed",
                        "serverRequest/resolved", "error"):
            if method == "serverRequest/resolved":
                with self.lock:
                    self.input_requests.pop(data.get("requestId"), None)
            if method != "item/completed" or (data.get("item") or {}).get("type") in ("agentMessage", "userMessage"):
                self.publish("event", tid, method, data)
            if method == "turn/completed":
                threading.Thread(target=self.release, args=(rpc, True), daemon=True).start()

    def server_request(self, rpc, tid, request_id, method, data):
        if method == "item/tool/requestUserInput":
            with self.lock:
                self.input_requests[request_id] = (rpc, tid)
            self.publish("input_request", tid, request_id, data.get("questions") or [],
                         data.get("isBlocking", True) is not False)
            return
        try:
            if method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
                rpc.answer(request_id, {"decision": "decline"})
            elif method == "item/permissions/requestApproval":
                rpc.answer(request_id, {"permissions": {}, "scope": "turn"})
            elif method == "mcpServer/elicitation/request":
                rpc.answer(request_id, {"action": "decline", "content": None})
            elif method == "applyPatchApproval" or method == "execCommandApproval":
                rpc.answer(request_id, {"decision": {"denied": {"rejection": "Approval is not available from Watchtower."}}})
            else:
                rpc.answer(request_id, error={"code": -32601, "message": "Client method not supported"})
            if "Approval" in method or "elicitation" in method:
                self.publish("notice", tid, "本轮未批准额外权限。可回 VS Code 处理需要审批的操作。")
        except ChatError as exc:
            self.publish("notice", tid, str(exc))

    def answer_input(self, thread_id, request_id, answers):
        with self.lock:
            rpc = self.rpc if self.thread_id == thread_id else None
            if not rpc or self.input_requests.get(request_id) != (rpc, thread_id):
                self.publish("input_error", thread_id, request_id,
                             "这个问题已结束或连接已切换，请刷新后回答当前问题。")
                return
            if self.cancelled.is_set():
                return
            try:
                result = {"answers": answers}
                rpc.answer(request_id, result)
                self.input_requests.pop(request_id, None)
                self.publish("input_sent", thread_id, request_id)
            except ChatError as exc:
                self.publish("input_error", thread_id, request_id, str(exc))

    def stop(self, thread_id):
        with self.lock:
            rpc, turn = self.rpc, self.turn_id
            if not rpc or not turn or thread_id != self.thread_id:
                return
        try:
            rpc.call("turn/interrupt", {"threadId": thread_id, "turnId": turn}, timeout=15)
        except ChatError as exc:
            self.publish("notice", thread_id, str(exc))

    def release(self, rpc, unsubscribe=False):
        with self.lock:
            if self.rpc is not rpc:
                return
            tid = self.thread_id
            self.rpc = None
            self.input_requests.clear()
        try:
            if unsubscribe:
                try:
                    rpc.call("thread/unsubscribe", {"threadId": tid}, timeout=3)
                except ChatError:
                    pass
        finally:
            rpc.close()
            with self.lock:
                if self.thread_id == tid:
                    self.thread_id = self.turn_id = ""
            self.publish("released", tid)

    def close(self):
        self.cancelled.set()
        with self.lock:
            rpc = self.rpc
        if rpc:
            self.release(rpc)
