"""Incremental token accounting from Codex logs, cached outside Codex's data."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

SHANGHAI = timezone(timedelta(hours=8))
MAX_LINE = 16 * 1024 * 1024
SAMPLE_SECONDS = 0.5
RATE_WINDOW_SECONDS = 10.0


def event_time(value):
    if not isinstance(value, str):
        return 0.0
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError):
        return 0.0


def day_start(now):
    return datetime.fromtimestamp(now, SHANGHAI).replace(
        hour=0, minute=0, second=0, microsecond=0).timestamp()


def count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def usage_total(value):
    if not isinstance(value, dict):
        return None
    total = count(value.get("total_tokens"))
    if total is not None:
        return total
    input_count, output_count = count(value.get("input_tokens")), count(value.get("output_tokens"))
    if input_count is not None and output_count is not None:
        # Cached input and reasoning output are subsets, not extra tokens.
        return input_count + output_count
    return None


def token_delta(info, previous):
    """Return delta and new baseline; rate-limit-only repeats contribute zero."""
    if not isinstance(info, dict):
        return 0, previous
    total = usage_total(info.get("total_token_usage"))
    if total is None:
        return 0, previous
    last = usage_total(info.get("last_token_usage"))
    if previous is None:
        # An imported/truncated/forked log may start with inherited usage.
        delta = min(last, total) if last is not None else total
    elif total == previous:
        delta = 0
    elif total > previous:
        delta = total - previous
    else:
        # A reset/rollback starts another baseline, never subtract past usage.
        delta = min(last, total) if last is not None else 0
    return delta, total


@dataclass(frozen=True)
class Usage:
    per_second: float = 0
    today: int = 0


@dataclass(frozen=True)
class UsageSnapshot:
    chats: dict[str, Usage]
    total: Usage
    warning: str = ""


def usage_label(usage):
    if usage is None:
        return "暂无 token 用量记录"
    rate = f"{usage.per_second:,.1f}".rstrip("0").rstrip(".")
    return f"{rate} token/s  ·  今日 {usage.today:,} token"


class TokenTracker:
    def __init__(self, home: Path, cache: Path | None = None):
        self.home = home
        identity = hashlib.sha256(os.path.normcase(str(home.resolve())).encode("utf8")).hexdigest()[:16]
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CodexPixelWatchtower"
        self.cache = cache or base / ("token-usage-v1-" + identity + ".sqlite")

    @staticmethod
    def schema(db):
        db.executescript("""
            CREATE TABLE IF NOT EXISTS files(
              path TEXT PRIMARY KEY, identity TEXT, size INTEGER, mtime INTEGER, offset INTEGER,
              thread TEXT, baseline INTEGER, known INTEGER, created REAL);
            CREATE TABLE IF NOT EXISTS events(
              path TEXT, offset INTEGER, thread TEXT, stamp REAL, counter INTEGER, delta INTEGER,
              PRIMARY KEY(path, offset));
            CREATE INDEX IF NOT EXISTS event_time ON events(stamp);
        """)

    def scan(self, db, path):
        key = str(path.resolve())
        previous = db.execute("SELECT identity,size,mtime,offset,thread,baseline,known,created "
                              "FROM files WHERE path=?", (key,)).fetchone()
        with path.open("rb") as stream:
            info = os.fstat(stream.fileno())
            identity = f"{info.st_dev}:{info.st_ino}"
            offset, thread, baseline, known, created = 0, "", None, 0, 0.0
            if previous and previous[0] == identity and previous[3] <= info.st_size and not (
                    previous[3] == info.st_size and previous[2] != info.st_mtime_ns):
                if previous[3] == info.st_size and previous[2] == info.st_mtime_ns:
                    return
                offset, thread, baseline, known, created = previous[3:]
            else:
                db.execute("DELETE FROM events WHERE path=?", (key,))
            stream.seek(offset)
            skipping = False
            while stream.tell() < info.st_size:
                start = stream.tell()
                raw = stream.readline(min(MAX_LINE, info.st_size-start))
                if not raw.endswith(b"\n"):
                    if len(raw) == MAX_LINE:
                        skipping = True
                        offset = stream.tell()
                        continue
                    # Partial final records are retried after the writer finishes.
                    if skipping:
                        offset = stream.tell()
                    break
                offset = stream.tell()
                if skipping:
                    skipping = False
                    continue
                if b'"session_meta"' not in raw and b'"token_count"' not in raw:
                    continue
                try:
                    row = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                if not isinstance(row, dict) or not isinstance(row.get("payload"), dict):
                    continue
                payload = row["payload"]
                if row.get("type") == "session_meta":
                    next_id = payload.get("id")
                    if isinstance(next_id, str):
                        if thread and next_id != thread:
                            # A migrated/forked header defines another usage lineage.
                            baseline, known = None, 0
                        thread = next_id
                        created = event_time(payload.get("timestamp"))
                if row.get("type") != "event_msg" or payload.get("type") != "token_count":
                    continue
                delta, baseline = token_delta(payload.get("info"), baseline)
                stamp = event_time(row.get("timestamp"))
                known = known or int(baseline is not None)
                # Copied parent history dated before this session's creation is a
                # baseline, not fresh token consumption by the child.
                if thread and delta and stamp and (not created or stamp >= created):
                    db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,?)",
                               (key, start, thread, stamp, baseline, delta))
            db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?,?,?)",
                       (key, identity, info.st_size, info.st_mtime_ns, offset,
                        thread, baseline, known, created))

    def snapshot(self, now=None, extra_paths=()):
        live = now is None
        paths = {path for folder in ("sessions", "archived_sessions")
                 for path in (self.home / folder).rglob("*.jsonl")}
        # Old database entries can retain paths removed during Codex migration.
        # They are outside available local history, not transient read failures.
        paths.update(Path(path) for path in extra_paths if path and Path(path).is_file())
        errors = 0
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.cache, timeout=2)) as db:
            self.schema(db)
            for path in sorted(paths):
                try:
                    self.scan(db, path)
                except OSError:
                    errors += 1
            db.commit()
            # Use the completion time for live samples, including an initial
            # history backfill that can take longer than the sampling window.
            now = time.time() if live else now
            known = {tid for (tid,) in db.execute(
                "SELECT DISTINCT thread FROM files WHERE known=1 AND thread!=''")}
            values = {tid: Usage() for tid in known}
            # The same rollout may also exist in archive or a copied path. Count
            # its identical thread/timestamp/counter observation exactly once.
            rows = db.execute("""
              SELECT thread,
                     SUM(CASE WHEN stamp>? AND stamp<=? THEN delta ELSE 0 END),
                     SUM(CASE WHEN stamp>=? AND stamp<=? THEN delta ELSE 0 END)
              FROM (
                SELECT thread,stamp,counter,MAX(delta) AS delta FROM events
                WHERE stamp>=? AND stamp<=?
                GROUP BY thread,stamp,counter
              ) GROUP BY thread
            """, (now-RATE_WINDOW_SECONDS, now, day_start(now), now,
                  min(day_start(now), now-RATE_WINDOW_SECONDS), now))
            for tid, sampled, today in rows:
                values[tid] = Usage(int(sampled or 0) / RATE_WINDOW_SECONDS, int(today or 0))
            total = Usage(sum(v.per_second for v in values.values()), sum(v.today for v in values.values()))
            warning = f"Token 统计不完整：{errors} 个日志暂时无法读取" if errors else ""
            return UsageSnapshot(values, total, warning)
