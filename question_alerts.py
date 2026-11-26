"""Fold pending Codex questions from complete, incrementally read local logs."""

import json
from dataclasses import dataclass, field
from pathlib import Path

MAX_LINE = 16 * 1024 * 1024
RELEVANT = (b"session_meta", b"request_user_input", b"agent_message", b"user_message",
            b"AgentMessage", b"UserMessage", b"function_call_output",
            b"custom_tool_call_output", b"turn_aborted", b"turn_interrupted",
            b"task_complete", b"turn_completed", b"request_resolved",
            b"serverRequest/resolved", b"task_failed", b"turn_failed")


@dataclass
class QuestionState:
    thread_id: str = ""
    pending: dict[str, str] = field(default_factory=dict)

    @property
    def needs_reply(self):
        return bool(self.pending)

    def clear(self):
        self.pending.clear()

    def apply(self, row):
        payload = row.get("payload")
        if not isinstance(payload, dict):
            return
        kind, typ = row.get("type"), payload.get("type")
        if kind == "session_meta":
            tid = payload.get("id") or ""
            if tid != self.thread_id:
                self.clear()
            self.thread_id = tid
            return
        if kind == "event_msg":
            if typ == "user_message":
                self.clear()
            elif typ == "item_completed":
                item = payload.get("item") or {}
                if item.get("type") in ("UserMessage", "userMessage"):
                    self.clear()
            elif typ in ("turn_aborted", "turn_interrupted", "task_failed", "turn_failed"):
                self.clear()
            elif typ in ("task_complete", "turn_completed"):
                self.clear()
            elif typ == "request_user_input":
                key = payload.get("call_id", payload.get("id"))
                if key is not None and payload.get("isBlocking", payload.get("is_blocking", True)) is not False:
                    self.pending[str(key)] = "sync"
            elif typ in ("request_resolved", "serverRequest/resolved"):
                key = payload.get("requestId", payload.get("call_id", payload.get("id")))
                self.pending.pop(str(key), None)
        elif kind == "response_item":
            key = str(payload.get("call_id", ""))
            if typ in ("function_call", "custom_tool_call"):
                name = payload.get("name")
                if key and name == "request_user_input":
                    self.pending[key] = "sync"
            elif typ in ("function_call_output", "custom_tool_call_output"):
                if self.pending.get(key) == "sync":
                    self.pending.pop(key, None)

class QuestionTracker:
    def __init__(self):
        self.files = {}

    def read(self, path: Path | None, thread_id: str):
        if not path:
            return False
        try:
            info = path.stat()
            identity = (info.st_dev, info.st_ino)
            old = self.files.get(path)
            if old and old[0] == identity and old[1] <= info.st_size and not (
                    old[1] == info.st_size and old[2] != info.st_mtime_ns):
                _, offset, mtime, state = old
                if offset == info.st_size and mtime == info.st_mtime_ns:
                    return state.needs_reply if state.thread_id == thread_id else False
            else:
                offset, state = 0, QuestionState()
            with path.open("rb") as stream:
                stream.seek(offset)
                while stream.tell() < info.st_size:
                    start = stream.tell()
                    raw = stream.readline(min(MAX_LINE, info.st_size-start))
                    if not raw.endswith(b"\n"):
                        if len(raw) == MAX_LINE:
                            # Skip an oversized record without parsing fragments.
                            while stream.tell() < info.st_size and not raw.endswith(b"\n"):
                                raw = stream.readline(min(MAX_LINE, info.st_size-stream.tell()))
                            offset = stream.tell()
                            continue
                        break
                    offset = stream.tell()
                    if not any(marker in raw for marker in RELEVANT):
                        continue
                    try:
                        row = json.loads(raw)
                    except (ValueError, RecursionError):
                        continue
                    if isinstance(row, dict):
                        state.apply(row)
            self.files[path] = (identity, offset, info.st_mtime_ns, state)
            return state.needs_reply if state.thread_id == thread_id else False
        except OSError:
            return False
