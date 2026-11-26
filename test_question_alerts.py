import json
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from monitor import Chat, Snapshot
from question_alerts import QuestionState, QuestionTracker


def row(kind, event, **fields):
    return {"type": kind, "payload": {"type": event, **fields}}


def line(value):
    return (json.dumps(value) + "\n").encode()


class QuestionAlertTest(unittest.TestCase):
    def test_async_question_never_creates_blocking_alert(self):
        state = QuestionState()
        state.apply(row("response_item", "function_call", name="request_user_input_async", call_id="ask"))
        self.assertFalse(state.needs_reply)
        state.apply(row("response_item", "function_call_output", call_id="ask", output="submitted"))
        state.apply(row("event_msg", "task_complete"))
        self.assertFalse(state.needs_reply)
        state.apply(row("event_msg", "user_message", message="option one"))
        self.assertFalse(state.needs_reply)

    def test_only_blocking_request_triggers_alert(self):
        state = QuestionState()
        state.apply(row("event_msg", "item_completed", item={
            "type": "AgentMessage", "phase": "commentary",
            "content": [], "questions": [{"title": "Choose?", "options": ["a", "b"]}]}))
        self.assertFalse(state.needs_reply)
        state.apply(row("event_msg", "item_completed", item={"type": "UserMessage", "content": []}))
        self.assertFalse(state.needs_reply)
        state.apply(row("event_msg", "agent_message", phase="final_answer", message="要继续吗？"))
        self.assertFalse(state.needs_reply)
        state.apply(row("event_msg", "agent_message", phase="final_answer", message="已完成。\n```\na ? b : c\n```"))
        self.assertFalse(state.needs_reply)
        state.apply(row("event_msg", "agent_message", phase="commentary", message="Question?"))
        self.assertFalse(state.needs_reply)
        state.apply(row("response_item", "function_call", name="request_user_input", call_id="sync"))
        self.assertTrue(state.needs_reply)
        state.apply(row("response_item", "function_call_output", call_id="sync"))
        self.assertFalse(state.needs_reply)

    def test_crossdesk_greeting_does_not_create_an_alert(self):
        state = QuestionState()
        state.apply(row("event_msg", "item_completed", item={
            "type": "UserMessage", "content": [{"type": "text", "text": "你好"}]}))
        state.apply(row("event_msg", "item_completed", item={
            "type": "AgentMessage", "phase": "final_answer",
            "content": [{"type": "Text", "text": "你好！有什么我可以帮你处理的？"}]}))
        state.apply(row("event_msg", "task_complete"))
        self.assertFalse(state.needs_reply)
        # Plain responses cannot dismiss a pending blocking request.
        state.apply(row("response_item", "function_call", name="request_user_input", call_id="ask"))
        state.apply(row("event_msg", "agent_message", phase="final_answer", message="已完成。"))
        self.assertTrue(state.needs_reply)

    def test_restart_large_log_partial_reply_and_thread_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory)/"test.jsonl"
            log.write_bytes(line(row("session_meta", "", id="chat")) +
                            line(row("response_item", "function_call", name="request_user_input",
                                     call_id="ask")) +
                            line(row("response_item", "custom_tool_call_output", output="x"*900000)))
            tracker = QuestionTracker()
            self.assertTrue(tracker.read(log, "chat"))
            self.assertFalse(tracker.read(log, "other"))
            self.assertTrue(QuestionTracker().read(log, "chat"))
            reply = line(row("event_msg", "user_message", message="yes"))
            with log.open("ab") as stream:
                stream.write(reply[:-2])
            self.assertTrue(tracker.read(log, "chat"))
            with log.open("ab") as stream:
                stream.write(reply[-2:])
            self.assertFalse(tracker.read(log, "chat"))

    def test_home_badge_opens_correct_chat_and_disappears_when_answered(self):
        app.init_dpi()
        with tempfile.TemporaryDirectory() as directory:
            chat = Chat("ask", "有问题的会话", "", "VS Code", time.time(), "done", needs_reply=True)
            class Demo:
                home = Path(directory)
                meta = {}
                def snapshot(self, **_):
                    return Snapshot((chat,))
            root = tk.Tk()
            tower = app.Watchtower(root, Demo(), save=False)
            try:
                root.update()
                tower.snapshot = Snapshot((chat,))
                tower.render()
                self.assertEqual(len(tower.list.find_withtag("question-alert-ask")), 2)
                with patch.object(tower, "show_chat") as open_chat:
                    x1,y1,x2,y2 = tower.list.coords(tower.list.find_withtag("question-alert-ask")[0])
                    tower.list.event_generate("<Button-1>", x=int((x1+x2)/2), y=int((y1+y2)/2))
                    open_chat.assert_called_once_with(0)
                from dataclasses import replace
                tower.snapshot = Snapshot((replace(chat, needs_reply=False),))
                tower.render()
                self.assertEqual(tower.list.find_withtag("question-alert"), ())
                tower.chat_view.questions["ask"] = {1: [{"id": "q"}]}
                tower.render()
                self.assertEqual(tower.list.find_withtag("question-alert"), ())
                tower.chat_view.blocking_questions["ask"] = {1}
                tower.render()
                self.assertEqual(len(tower.list.find_withtag("question-alert-ask")), 2)
                tower.chat_view.handle("input_sent", "ask", 1)
                self.assertEqual(tower.list.find_withtag("question-alert"), ())
                tower.chat_view.handle("input_request", "ask", 2, [{"id": "q"}], False)
                self.assertEqual(tower.list.find_withtag("question-alert"), ())
                tower.chat_view.handle("input_request", "ask", 2, [{"id": "q"}], True)
                self.assertEqual(len(tower.list.find_withtag("question-alert")), 2)
                tower.chat_view.handle("event", "ask", "serverRequest/resolved", {"requestId": 2})
                self.assertEqual(tower.list.find_withtag("question-alert"), ())
            finally:
                for job in root.tk.call("after", "info"):
                    root.after_cancel(job)
                root.destroy()

    def test_nonblocking_popup_is_ignored_and_blocking_resolution_clears(self):
        state = QuestionState()
        state.apply(row("event_msg", "request_user_input", id="async-popup", isBlocking=False))
        self.assertFalse(state.needs_reply)
        state.apply(row("event_msg", "request_user_input", id="blocking-popup", isBlocking=True))
        self.assertTrue(state.needs_reply)
        state.apply(row("event_msg", "serverRequest/resolved", requestId="blocking-popup"))
        self.assertFalse(state.needs_reply)
        state.apply(row("response_item", "function_call", name="request_user_input", call_id="next"))
        self.assertTrue(state.needs_reply)
        state.apply(row("event_msg", "task_complete"))
        self.assertFalse(state.needs_reply)


if __name__ == "__main__":
    unittest.main()
