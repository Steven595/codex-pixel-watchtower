"""Read Codex's local metadata and incrementally fold its session events."""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from token_usage import TokenTracker, Usage
from question_alerts import QuestionTracker


WINDOWS = {"1 小时": 3600, "3 小时": 10800, "6 小时": 21600, "近 3 天": 259200}
FRESH_SECONDS = 180
FIRST_READ = 512 * 1024
READ_CHUNK = 2 * 1024 * 1024
MAX_LINE = 16 * 1024 * 1024
BOOTSTRAP_SEARCH = 12 * 1024 * 1024
LIFECYCLE = re.compile(
    rb'"type"\s*:\s*"(?:task_started|turn_started|task_complete|turn_completed|'
    rb'turn_aborted|turn_interrupted|task_failed|turn_failed)"'
)
HISTORY_STATE = {"completed": "done", "interrupted": "interrupted",
                 "failed": "failed", "inProgress": "running"}
GOALS = {"active": "进行中", "paused": "暂停", "blocked": "受阻", "complete": "完成",
         "budgetLimited": "预算已用尽", "usageLimited": "用量受限"}
_VERSION = re.compile(r"_(\d+)\.sqlite$")


def default_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()


def timestamp(value) -> float:
    if isinstance(value, (float, int)):
        return value / 1000.0 if value > 100_000_000_000 else float(value)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except (ValueError, OverflowError):
            pass
    return 0.0


def source_label(source: str, originator: str) -> str:
    low = originator.lower()
    if "desktop" in low:
        return "桌面版"
    if source == "vscode":
        return "VS Code"
    if source == "cli":
        return "CLI"
    return "本地"


def db_file(home: Path, prefix: str) -> Path | None:
    versions = [(int(m[1]), p) for p in home.glob(f"{prefix}_*.sqlite")
                if (m := _VERSION.search(p.name))]
    return max(versions, default=(0, None))[1]


def read_db(path: Path):
    # immutable=1 would ignore live WAL writes.
    return contextlib.closing(sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.4))


if os.name == "nt":
    from ctypes import wintypes

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                    wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    _kernel.CreateFileW.restype = wintypes.HANDLE
    _kernel.ReadFile.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                                ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
    _kernel.CloseHandle.argtypes = (wintypes.HANDLE,)


def writer_present(home: Path, thread_id: str) -> bool | None:
    """A read on the locked byte returns ERROR_LOCK_VIOLATION; the file alone is not proof."""
    if os.name != "nt" or not re.fullmatch(r"[0-9a-fA-F-]{36}", thread_id):
        return None
    path = home / "thread-writer-locks" / (thread_id + ".lock")
    handle = _kernel.CreateFileW(str(path), 0x80000000, 7, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        return True if ctypes.get_last_error() == 32 else None
    try:
        size = wintypes.DWORD()
        if _kernel.ReadFile(handle, ctypes.create_string_buffer(1), 1, ctypes.byref(size), None):
            return False
        return True if ctypes.get_last_error() == 33 else None
    finally:
        _kernel.CloseHandle(handle)


def clean_text(value) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


@dataclass
class EventState:
    turn_id: str = ""
    state: str = ""
    changed: float = 0.0
    activity: float = 0.0
    plan: tuple[tuple[str, str], ...] = ()
    requests: dict[str, str] = field(default_factory=dict)
    goal: str = ""
    cwd: str = ""
    source: str = ""
    originator: str = ""
    thread_id: str = ""

    def apply(self, row: dict):
        payload = row.get("payload")
        if not isinstance(payload, dict):
            return
        typ, event = row.get("type"), payload.get("type")
        when = timestamp(row.get("timestamp"))
        if typ == "session_meta":
            self.cwd = str(payload.get("cwd") or self.cwd)
            self.source = str(payload.get("source") or self.source)
            self.originator = str(payload.get("originator") or self.originator)
            self.thread_id = str(payload.get("id") or self.thread_id)
            return
        if typ == "turn_context" and not self.cwd and payload.get("cwd"):
            self.cwd = str(payload["cwd"])
        if typ in ("event_msg", "response_item", "turn_context"):
            self.activity = max(self.activity, when)
        if typ == "event_msg":
            turn_id = str(payload.get("turn_id") or payload.get("turnId") or "")
            if event in ("task_started", "turn_started"):
                if not turn_id or turn_id != self.turn_id:
                    self.plan = ()
                    self.requests.clear()
                self.turn_id = turn_id
                self.state, self.changed = "running", when or timestamp(payload.get("started_at"))
            elif event in ("task_complete", "turn_completed", "turn_aborted", "turn_interrupted",
                           "task_failed", "turn_failed"):
                if turn_id and self.turn_id and turn_id != self.turn_id:
                    return
                status = {"turn_aborted": "interrupted", "turn_interrupted": "interrupted",
                          "turn_failed": "failed", "task_failed": "failed"}.get(event, "done")
                if status == "done" and self.state == "failed" and self.turn_id == turn_id:
                    status = "failed"
                self.turn_id = turn_id or self.turn_id
                self.state, self.changed = status, when or timestamp(payload.get("completed_at"))
                self.requests.clear()
            elif event == "plan_update":
                self.set_plan(payload.get("plan"))
            elif event in ("thread_goal_updated", "thread_goal_cleared"):
                goal = payload.get("goal")
                self.goal = str(goal.get("status", "")) if isinstance(goal, dict) else ""
            elif event in ("request_user_input", "exec_approval_request", "apply_patch_approval_request"):
                key = str(payload.get("call_id") or payload.get("id") or "")
                if key and (event != "request_user_input" or
                            payload.get("isBlocking", payload.get("is_blocking", True)) is not False):
                    self.requests[key] = ("input" if event == "request_user_input" else "approval")
        elif typ == "response_item":
            key = str(payload.get("call_id") or "")
            name = payload.get("name")
            if event in ("function_call", "custom_tool_call"):
                if name == "update_plan":
                    args = payload.get("arguments", payload.get("input"))
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except ValueError:
                            args = None
                    if isinstance(args, dict):
                        self.set_plan(args.get("plan"))
                elif name in ("request_user_input", "request_user_input_async") and key:
                    if name == "request_user_input":  # async prompts don't block the turn
                        self.requests[key] = "input"
            elif event in ("function_call_output", "custom_tool_call_output") and key:
                self.requests.pop(key, None)

    def set_plan(self, values):
        if isinstance(values, list):
            self.plan = tuple((clean_text(x.get("step")), str(x.get("status")))
                              for x in values if isinstance(x, dict) and clean_text(x.get("step")))


class Tail:
    def __init__(self, path: Path):
        self.path = path
        self.state = EventState()
        self.offset = 0
        self.mtime_ns = -1
        self.identity = None
        self.pending = b""
        self.skip = False

    def refresh(self) -> bool:
        try:
            with self.path.open("rb") as stream:
                info = os.fstat(stream.fileno())
                identity = (info.st_dev, info.st_ino)
                if self.identity == identity and self.offset == info.st_size and self.mtime_ns == info.st_mtime_ns:
                    return True
                bootstrap = 0
                if self.identity != identity or self.offset > info.st_size or (
                        self.offset == info.st_size and self.mtime_ns != info.st_mtime_ns):
                    self.state = EventState()
                    self.pending = b""
                    self.offset = max(0, info.st_size - FIRST_READ)
                    bootstrap = self.offset
                    self.skip = self.offset != 0
                    if self.skip:
                        head = stream.readline(FIRST_READ)
                        self.record(head)
                        stream.seek(self.offset - 1)
                        self.skip = stream.read(1) != b"\n"
                stream.seek(self.offset)
                data = stream.read(READ_CHUNK)
                self.offset = stream.tell()
                if bootstrap and not LIFECYCLE.search(data):
                    spill = data.partition(b"\n")[0] if self.skip else b""
                    self.restore_lifecycle(stream, bootstrap, spill)
                self.identity, self.mtime_ns = identity, info.st_mtime_ns
        except OSError:
            return False
        lines = (self.pending + data).split(b"\n")
        self.pending = lines.pop()
        for line in lines:
            if not self.skip:
                self.record(line)
            self.skip = False
        if len(self.pending) > MAX_LINE:
            self.pending = b""
            self.skip = True
        return True

    def restore_lifecycle(self, stream, end: int, spill: bytes):
        lower = max(0, end - BOOTSTRAP_SEARCH)
        while end > lower:
            start = max(lower, end - FIRST_READ)
            stream.seek(start)
            lines = (stream.read(end - start) + spill).split(b"\n")
            spill = lines.pop(0) if start else b""
            for line in reversed(lines):
                if not LIFECYCLE.search(line):
                    continue
                self.record(line)
                if self.state.state:
                    return
            end = start

    def record(self, line: bytes):
        if line:
            try:
                obj = json.loads(line)
            except (ValueError, RecursionError):
                return
            if isinstance(obj, dict):
                self.state.apply(obj)


@dataclass(frozen=True)
class Chat:
    id: str
    title: str
    cwd: str
    source: str
    updated: float
    state: str
    plan: tuple[tuple[str, str], ...] = ()
    goal: str = ""
    usage: Usage | None = None
    needs_reply: bool = False


@dataclass(frozen=True)
class Metadata:
    id: str
    title: str
    cwd: str
    source: str
    originator: str
    updated: float
    path: Path | None


@dataclass(frozen=True)
class Snapshot:
    chats: tuple[Chat, ...]
    warning: str = ""
    total_usage: Usage | None = None
    token_warning: str = ""


def filter_chats(chats: tuple[Chat, ...], mode: str, limit: int, now: float | None = None):
    now = time.time() if now is None else now
    ordered = sorted(chats, key=lambda chat: (-chat.updated, chat.id))
    if mode in WINDOWS:
        return tuple(chat for chat in ordered if chat.updated >= now - WINDOWS[mode])
    return tuple(ordered[:max(1, min(limit, 200))])


def resolve_state(events: EventState, history, last: float, now: float, readable: bool,
                  writer: bool | None = None):
    state = events.state
    if history:
        hid, raw, started, finished = history
        known = HISTORY_STATE.get(raw, "")
        htime = timestamp(finished) or timestamp(started)
        if known and (not state or (hid == events.turn_id and known in ("done", "failed", "interrupted"))
                      or (hid != events.turn_id and htime > events.changed and htime >= events.activity)):
            state = known
    if state == "running":
        if writer is not True and (not readable or now - last > (12 if writer is False else FRESH_SECONDS)):
            return "uncertain"
        if "approval" in events.requests.values():
            return "approval"
        if "input" in events.requests.values():
            return "input"
    return state or "unknown"


class Store:
    def __init__(self, home: Path):
        self.home = home
        self.token_tracker = TokenTracker(home)
        self.question_tracker = QuestionTracker()
        self.tails: dict[Path, Tail] = {}
        self.meta: dict[str, Metadata] = {}
        self.index: dict[str, tuple[str, float]] = {}
        self.index_sign = None
        self.rollouts: dict[str, Path] = {}
        self.rollouts_checked = 0.0

    def update_index(self):
        path = self.home / "session_index.jsonl"
        try:
            info = path.stat()
            sign = (info.st_mtime_ns, info.st_size)
            if sign == self.index_sign:
                return
            titles = {}
            with path.open("rb") as stream:
                for line in stream:
                    try:
                        row = json.loads(line)
                        tid = row.get("id")
                        if isinstance(tid, str):
                            when = timestamp(row.get("updated_at"))
                            if when >= titles.get(tid, ("", 0.0))[1]:
                                titles[tid] = clean_text(row.get("thread_name")), when
                    except (ValueError, AttributeError):
                        continue
            self.index, self.index_sign = titles, sign
        except OSError:
            pass

    def metadata(self):
        self.update_index()
        path = db_file(self.home, "state")
        if path:
            with read_db(path) as con:
                columns = {x[1] for x in con.execute("pragma table_info(threads)")}
                optional = [c if c in columns else "null" for c in
                            ("title", "cwd", "source", "originator", "updated_at", "updated_at_ms",
                             "name", "created_at", "created_at_ms")]
                where = []
                if "archived" in columns:
                    where.append("coalesce(archived, 0)=0")
                if "attached_thread_parent_id" in columns:
                    where.append("attached_thread_parent_id is null")
                if "source" in columns:
                    where.append("source not like '%subagent%'")
                sql = "select id, rollout_path, " + ", ".join(optional) + " from threads"
                if where:
                    sql += " where " + " and ".join(where)
                data = {}
                for tid, rollout, title, cwd, source, orig, upd, ms, name, ct, ct_ms in con.execute(sql):
                    ixname, ixtime = self.index.get(tid, ("", 0))
                    updated = max(timestamp(ms or upd), ixtime, timestamp(ct_ms or ct))
                    data[tid] = Metadata(tid, clean_text(name) or ixname or clean_text(title),
                                         cwd or "", source or "", orig or "", updated,
                                         Path(rollout) if rollout else None)
                self.meta = data
            return ""
        if time.monotonic() - self.rollouts_checked >= 15 or not self.rollouts_checked:
            suffix = re.compile(r"([\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12})\.jsonl$", re.I)
            self.rollouts = {m[1].lower(): p for p in (self.home / "sessions").glob("*/*/*/rollout-*.jsonl")
                             if (m := suffix.search(p.name))}
            self.rollouts_checked = time.monotonic()
        self.meta = {tid: Metadata(tid, self.index.get(tid, ("", 0))[0], "", "", "",
                                   self.index.get(tid, ("", 0))[1], p)
                     for tid, p in self.rollouts.items()}
        return "会话索引不可用 · 使用日志" if self.meta else "未找到 Codex 本地会话"

    def lookup(self, prefix: str, sql: str, ids: list[str]):
        if not ids or not (path := db_file(self.home, prefix)):
            return {}
        try:
            with read_db(path) as con:
                args = ",".join("?" for _ in ids)
                return {row[0]: row[1:] for row in con.execute(sql.format(args), ids)}
        except sqlite3.Error:
            return {}

    def snapshot(self, now: float | None = None, *, excluded=(), pinned=(), include_usage=True):
        now = time.time() if now is None else now
        try:
            warning = self.metadata()
        except (sqlite3.Error, OSError):
            warning = "暂时无法读取会话索引"
        candidates = []
        for meta in self.meta.values():
            try:
                modified = meta.path.stat().st_mtime if meta.path else 0.0
            except OSError:
                modified = 0.0
            candidates.append((max(meta.updated, modified), modified, meta))
        candidates.sort(key=lambda x: (-x[0], x[2].id))
        # Hidden rows must not consume the visible Top 200 quota. Keep their metadata
        # as well so the recovery list can show their current titles and states.
        visible_count = 0
        selected = []
        for row in candidates:
            hidden = row[2].id in excluded
            fixed = row[2].id in pinned
            if hidden or fixed or visible_count < 200 or row[0] >= now - 259200:
                selected.append(row)
            if not hidden and not fixed:
                visible_count += 1
        ids = [r[2].id for r in selected]
        history, goals = {}, {}
        for start in range(0, len(ids), 200):
            group = ids[start:start + 200]
            history.update(self.lookup("thread_history", """
                SELECT t.thread_id, t.turn_id, t.status, t.started_at, t.completed_at
                FROM thread_turns t WHERE t.thread_id IN ({})
                AND t.turn_id=(SELECT x.turn_id FROM thread_turns x WHERE x.thread_id=t.thread_id
                               ORDER BY x.rollout_ordinal DESC LIMIT 1)
            """, group))
            goals.update(self.lookup("goals", "SELECT thread_id,status FROM thread_goals "
                                     "WHERE thread_id IN ({})", group))
        used = set()
        chats = []
        for last, modified, meta in selected:
            events, readable = EventState(), False
            if meta.path and modified:
                used.add(meta.path)
                if meta.path not in self.tails:
                    self.tails[meta.path] = Tail(meta.path)
                tail = self.tails[meta.path]
                readable = tail.refresh()
                if readable:
                    events = tail.state
            if "subagent" in events.source.lower() or (events.thread_id and events.thread_id != meta.id):
                continue
            # Use actual event/file activity when estimating liveness; renaming a chat isn't a heartbeat.
            last_signal = max(events.activity, events.changed, modified)
            turn = history.get(meta.id)
            writer = (writer_present(self.home, meta.id)
                      if events.state == "running" or (turn and turn[1] == "inProgress") else None)
            state = resolve_state(events, turn, last_signal, now, readable, writer)
            goal = goals.get(meta.id, ("",))[0] or events.goal
            if state == "uncertain" and goal == "blocked":
                state = "blocked"
            elif state == "uncertain" and goal == "paused":
                state = "paused"
            chats.append(Chat(meta.id, meta.title or "未命名聊天", meta.cwd or events.cwd,
                              source_label(meta.source or events.source, meta.originator or events.originator),
                              max(last, events.activity), state, events.plan, GOALS.get(goal, ""),
                              needs_reply=self.question_tracker.read(meta.path, meta.id)))
        self.tails = {path: tail for path, tail in self.tails.items() if path in used}
        if not include_usage:
            return Snapshot(tuple(chats), warning)
        try:
            usage = self.token_tracker.snapshot(now, (meta.path for meta in self.meta.values()))
        except (OSError, sqlite3.Error):
            return Snapshot(tuple(chats), warning, token_warning="Token 统计缓存暂时无法读取")
        from dataclasses import replace
        chats = tuple(replace(chat, usage=usage.chats.get(chat.id)) for chat in chats)
        return Snapshot(chats, warning, usage.total, usage.warning)
