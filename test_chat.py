import json
import queue
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chat_backend import ChatSession, Transcript, ChatError, rename_chat
from vscode_reply import ReplyError, relay_reply

THREAD = "a1234567-1234-1234-1234-123456789abc"


def event(kind, **fields):
    return (json.dumps({"type": "event_msg", "payload": {"type": kind, **fields}}) + "\n").encode()


class FakeRpc:
    returned_id = THREAD

    def __init__(self, exe, home, callback):
        self.calls = []
        self.callback = callback
        self.closed = False

    def initialize(self):
        self.calls.append(("initialize", {}))

    def call(self, method, params, **_):
        self.calls.append((method, params))
        if method == "thread/start":
            return {"thread": {"id": self.returned_id, "status": {"type": "idle"}}}
        if method == "thread/resume":
            return {"thread": {"id": self.returned_id, "status": {"type": "idle"}}}
        if method == "turn/start":
            return {"turn": {"id": "turn-2"}}
        return {}

    def close(self):
        self.closed = True

    def answer(self, request_id, result):
        self.calls.append(("answer", {"id": request_id, "result": result}))


class ChatTest(unittest.TestCase):
    @patch("chat_backend.find_codex", return_value="test.exe")
    def test_rename_is_metadata_only_without_resume_or_model_turn(self, _):
        clients = []
        def factory(*args):
            client = FakeRpc(*args)
            clients.append(client)
            return client
        name = rename_chat(Path("."), THREAD, "  自定义   聊天名称  ", rpc_factory=factory)
        self.assertEqual(name, "自定义 聊天名称")
        self.assertEqual(clients[0].calls, [
            ("initialize", {}), ("thread/name/set", {"threadId": THREAD, "name": name})])
        self.assertTrue(clients[0].closed)
        with self.assertRaises(ChatError):
            rename_chat(Path("."), THREAD, "  ", rpc_factory=factory)
        with self.assertRaises(ChatError):
            rename_chat(Path("."), THREAD, "x"*121, rpc_factory=factory)
        self.assertEqual(len(clients), 1)

    @patch("chat_backend.find_codex", return_value="test.exe")
    def test_new_chat_saves_custom_name_before_first_message(self, _):
        with tempfile.TemporaryDirectory() as directory:
            session = ChatSession(Path(directory), queue.SimpleQueue(), FakeRpc)
            try:
                session.create(directory, "first task", "串口排查")
                self.assertEqual([c[0] for c in session.rpc.calls],
                                 ["initialize", "thread/start", "thread/name/set", "turn/start"])
                self.assertEqual(session.rpc.calls[2][1], {"threadId": THREAD, "name": "串口排查"})
            finally:
                session.close()

    @patch("chat_backend.find_codex", return_value="test.exe")
    def test_new_chat_keeps_selected_directory_and_first_message_on_same_connection(self, _):
        with tempfile.TemporaryDirectory() as directory:
            events = queue.SimpleQueue()
            session = ChatSession(Path(directory), events, FakeRpc)
            try:
                session.create(directory, "first task")
                rpc = session.rpc
                self.assertEqual([c[0] for c in rpc.calls],
                                 ["initialize", "thread/start", "turn/start"])
                self.assertEqual(rpc.calls[1][1], {"cwd": str(Path(directory).resolve())})
                self.assertEqual(rpc.calls[2][1]["threadId"], THREAD)
                self.assertEqual(rpc.calls[2][1]["input"][0]["text"], "first task")
                self.assertEqual(events.get_nowait()[1][0], "created")
                self.assertEqual(events.get_nowait()[1][0], "sent")
            finally:
                session.close()

    @patch("chat_backend.find_codex")
    def test_invalid_new_chat_never_starts_a_process_and_preserves_retry(self, cli):
        with tempfile.TemporaryDirectory() as directory:
            events = queue.SimpleQueue()
            session = ChatSession(Path(directory), events, FakeRpc)
            session.create(str(Path(directory) / "missing"), "message")
            cli.assert_not_called()
            self.assertEqual(session.thread_id, "")
            self.assertEqual(events.get_nowait()[1][0], "new_error")

    @patch("chat_backend.writer_present", return_value=None)
    @patch("chat_backend.find_codex", return_value="test.exe")
    def test_question_answer_uses_original_request_and_rejects_stale_id(self, _, __):
        events = queue.SimpleQueue()
        session = ChatSession(Path("."), events, FakeRpc)
        try:
            session.send(THREAD, "start")
            rpc = session.rpc
            session.receive(rpc, {"id": 73, "method": "item/tool/requestUserInput",
                                  "params": {"threadId": THREAD, "questions": [{"id": "q1"}]}})
            session.answer_input(THREAD, 73, {"q1": {"answers": ["yes"]}})
            self.assertEqual(rpc.calls[-1], ("answer", {"id": 73, "result": {
                "answers": {"q1": {"answers": ["yes"]}}}}))
            before = len(rpc.calls)
            session.answer_input(THREAD, 73, {"q1": {"answers": ["duplicate"]}})
            self.assertEqual(len(rpc.calls), before)
            received = []
            while not events.empty():
                received.append(events.get_nowait()[1][0])
            self.assertIn("input_error", received)
        finally:
            session.close()
    def test_transcript_merges_projection_and_rollout_without_replaying_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            log = home / "sample.jsonl"
            old = event("user_message", message="first")
            new = event("item_completed", item={"type": "AgentMessage", "id": "reply",
                                                "content": [{"type": "Text", "text": "response"}]})
            log.write_bytes(old + new[:-1])
            db = sqlite3.connect(home / "thread_history_1.sqlite")
            db.executescript("""
                CREATE TABLE thread_items (thread_id TEXT, item_type TEXT, item_json TEXT, rollout_ordinal INTEGER);
                CREATE TABLE thread_history_projection_state (thread_id TEXT, next_rollout_byte_offset INTEGER);
            """)
            text = json.dumps({"type": "userMessage", "id": "first",
                               "content": [{"type": "text", "text": "first"}]})
            db.execute("INSERT INTO thread_items VALUES (?, ?, ?, ?)", (THREAD, "userMessage", text, 1))
            db.execute("INSERT INTO thread_history_projection_state VALUES (?, ?)", (THREAD, len(old)))
            db.commit()
            db.close()
            reader = Transcript(home)
            self.assertEqual([m.text for m in reader.read(THREAD, log)], ["first"])
            with log.open("ab") as stream:
                stream.write(new[-1:])
                stream.write(event("agent_message", message="response"))
            self.assertEqual([(m.role, m.text) for m in reader.read(THREAD, log)],
                             [("user", "first"), ("assistant", "response")])

    @patch("chat_backend.find_codex", return_value="test.exe")
    @patch("chat_backend.writer_present", return_value=True)
    def test_other_clients_writer_prevents_send(self, _, __):
        events = queue.SimpleQueue()
        session = ChatSession(Path("."), events, FakeRpc)
        session.send(THREAD, "do not send")
        self.assertIsNone(session.rpc)
        _, message = events.get_nowait()
        self.assertEqual((message[0], message[-1]), ("send_error", "busy"))

    @patch("chat_backend.find_codex", return_value="test.exe")
    @patch("chat_backend.writer_present", return_value=None)
    def test_send_and_stop_are_bound_to_the_selected_thread(self, _, __):
        events = queue.SimpleQueue()
        session = ChatSession(Path("."), events, FakeRpc)
        try:
            session.send(THREAD, "salut")
            rpc = session.rpc
            self.assertEqual(rpc.calls[1], ("thread/resume", {"threadId": THREAD, "excludeTurns": True}))
            self.assertEqual(rpc.calls[2][1]["input"][0]["text"], "salut")
            session.stop("foreign")
            self.assertEqual(len(rpc.calls), 3)
            session.stop(THREAD)
            self.assertEqual(rpc.calls[-1], ("turn/interrupt", {"threadId": THREAD, "turnId": "turn-2"}))
            session.receive(rpc, {"method": "item/agentMessage/delta",
                                  "params": {"threadId": "foreign", "delta": "ignore"}})
            session.receive(rpc, {"method": "item/agentMessage/delta",
                                  "params": {"threadId": THREAD, "delta": "hi"}})
            self.assertEqual(events.get_nowait()[1][0], "sent")
            self.assertEqual(events.get_nowait()[1][3]["delta"], "hi")
            self.assertTrue(events.empty())
        finally:
            session.close()

    @patch("chat_backend.find_codex", return_value="test.exe")
    @patch("chat_backend.writer_present", side_effect=[True, False])
    @patch("chat_backend.relay_reply")
    def test_vscode_owner_relays_reply_instead_of_starting_conflicting_turn(self, relay, _, __):
        events = queue.SimpleQueue()
        context = {"source": "VS Code", "cwd": r"C:\work", "title": "active question"}
        session = ChatSession(Path("."), events, FakeRpc)
        try:
            session.send(THREAD, "answer", context)
            for _ in range(100):
                if not events.empty():
                    kind, payload = events.get_nowait()
                    if payload[0] == "released":
                        break
                else:
                    import time
                    time.sleep(.01)
            self.assertEqual(relay.call_count, 1)
            self.assertEqual(relay.call_args.args[:3], (THREAD, "answer", context))
            self.assertIsNone(session.rpc)
            self.assertEqual((payload[0], payload[1]), ("released", THREAD))
        finally:
            session.close()

    @patch("vscode_reply.send_reply", return_value={"status": "sent", "threadId": THREAD})
    def test_relay_uses_thread_id_without_window_title_or_foreground(self, send):
        result = relay_reply(THREAD, "answer", {"source": "VS Code", "title": "title may be different"})
        send.assert_called_once_with(THREAD, "answer", cancelled=None)
        self.assertEqual(result["status"], "sent")
        with self.assertRaises(ReplyError):
            relay_reply(THREAD, "answer", {"source": "桌面版"})


if __name__ == "__main__":
    unittest.main()
