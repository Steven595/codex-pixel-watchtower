"""Behavior checks using disposable session files and databases."""

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone

from editor import EditorError, chat_uri, window_match
from monitor import Chat, EventState, Store, Tail, filter_chats, resolve_state

ID = "12345678-1234-1234-1234-123456789abc"
TURN = "turn1"
NOW = 1_800_000_000


def line(typ, when=NOW, kind="event_msg", **payload):
    return (json.dumps({"type": kind, "timestamp": datetime.fromtimestamp(when, timezone.utc).isoformat(),
                        "payload": {"type": typ, **payload}}) + "\n").encode()


class WatchtowerTest(unittest.TestCase):
    def test_all_filter_windows_and_top(self):
        items = tuple(Chat(str(i), "", "", "", NOW - age, "done")
                      for i, age in enumerate((864000, 7200, 14400, 90, 86400)))
        for mode, expected in (("1 小时", ["3"]), ("3 小时", ["3", "1"]),
                               ("6 小时", ["3", "1", "2"]), ("近 3 天", ["3", "1", "2", "4"]),
                               ("最新 N 条", ["3", "1"])):
            self.assertEqual([row.id for row in filter_chats(items, mode, 2, NOW)], expected)

    def test_partial_writes_plan_wait_and_new_turn(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "session.jsonl"
            complete = line("task_complete", NOW + 1, turn_id=TURN)
            path.write_bytes(line("task_started", turn_id=TURN) + complete[:len(complete)//2])
            tail = Tail(path)
            self.assertTrue(tail.refresh())
            self.assertEqual(tail.state.state, "running")
            with path.open("ab") as stream:
                stream.write(complete[len(complete)//2:])
            tail.refresh()
            self.assertEqual(tail.state.state, "done")
            with path.open("ab") as stream:
                stream.write(line("task_started", NOW+2, turn_id="turn2"))
                stream.write(line("function_call", NOW+3, "response_item", name="update_plan",
                                  arguments=json.dumps({"plan": [{"step": "First", "status": "completed"},
                                                                {"step": "Next", "status": "in_progress"}]})))
                stream.write(line("function_call", NOW+4, "response_item", name="request_user_input",
                                  call_id="call-1"))
            tail.refresh()
            self.assertEqual(tail.state.plan, (("First", "completed"), ("Next", "in_progress")))
            self.assertEqual(resolve_state(tail.state, None, NOW+4, NOW+6, True), "input")
            with path.open("ab") as stream:
                stream.write(line("function_call_output", NOW+6, "response_item", call_id="call-1"))
                stream.write(line("turn_aborted", NOW+7, turn_id="turn2"))
                stream.write(line("task_started", NOW+8, turn_id="turn3"))
            tail.refresh()
            self.assertEqual((tail.state.state, tail.state.plan, tail.state.requests), ("running", (), {}))

    def test_orphan_vs_long_running_and_history_reconciliation(self):
        events = EventState(turn_id=TURN, state="running", changed=NOW, activity=NOW)
        self.assertEqual(resolve_state(events, None, NOW, NOW+600, True, False), "uncertain")
        self.assertEqual(resolve_state(events, None, NOW, NOW+600, True, True), "running")
        self.assertEqual(resolve_state(events, ("previous", "completed", NOW-50, NOW-10),
                                       NOW, NOW+3, True), "running")
        self.assertEqual(resolve_state(events, (TURN, "failed", NOW, NOW+1), NOW, NOW+3, True), "failed")

    def test_long_turn_start_outside_initial_tail(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "long.jsonl"
            path.write_bytes(line("task_started", turn_id=TURN) +
                             line("agent_message", NOW+1, kind="response_item", text="x"*800000))
            tail = Tail(path)
            self.assertTrue(tail.refresh())
            self.assertEqual((tail.state.state, tail.state.turn_id), ("running", TURN))

    def test_merged_snapshot_excludes_archive_and_uses_terminal_log(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root)
            log = home / "rollout.jsonl"
            log.write_bytes(line("task_started", NOW-10, turn_id=TURN) +
                            line("turn_aborted", NOW-2, turn_id=TURN))
            con = sqlite3.connect(home / "state_5.sqlite")
            with con:
                con.execute("create table threads(id text, rollout_path text, title text, cwd text, source text,"
                            " originator text, updated_at integer, name text, archived integer)")
                values = (str(log), "db title", root, "vscode", "codex_vscode", NOW-2, "", 0)
                con.execute("insert into threads values (?, ?, ?, ?, ?, ?, ?, ?, ?)", (ID, *values))
                con.execute("insert into threads values (?, ?, ?, ?, ?, ?, ?, ?, ?)", ("archived", *values[:-1], 1))
            con.close()
            (home / "session_index.jsonl").write_text(json.dumps({"id": ID, "thread_name": "Latest title",
                                                                  "updated_at": NOW-2}), encoding="utf-8")
            result = Store(home).snapshot(NOW)
            self.assertFalse(result.warning)
            self.assertEqual([(c.title, c.state, c.source) for c in result.chats],
                             [("Latest title", "interrupted", "VS Code")])

    def test_editor_targets_workspace_not_an_editor_tab(self):
        rows = [(1, "project - other - Visual Studio Code"),
                (2, "notes - project - Visual Studio Code")]
        self.assertEqual(window_match(rows, r"D:\project\nested"), 2)
        self.assertIsNone(window_match(rows + [(3, "project - Visual Studio Code")], r"D:\project"))
        self.assertEqual(chat_uri(ID), "vscode://openai.chatgpt/local/" + ID)
        with self.assertRaises(EditorError):
            chat_uri("../not-an-id")


if __name__ == "__main__":
    unittest.main()
