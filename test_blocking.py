"""Exercise blocking in the actual Tk list with disposable settings."""

import json
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from monitor import Chat, Metadata, Snapshot, Store, filter_chats


class BlockingTest(unittest.TestCase):
    def test_hidden_chats_do_not_consume_top_200_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory))
            now = time.time()
            store.meta = {
                str(i): Metadata(str(i), str(i), "", "vscode", "", now-400000-i, None)
                for i in range(205)
            }
            hidden = {"0", "1", "2"}
            with patch.object(store, "metadata", return_value=""):
                snapshot = store.snapshot(now, excluded=hidden)
            visible = filter_chats(tuple(row for row in snapshot.chats if row.id not in hidden),
                                   app.MODES[-1], 200, now)
            self.assertEqual(len(visible), 200)
            self.assertEqual((visible[0].id, visible[-1].id), ("3", "202"))

    def test_block_restore_persist_and_top_n_fill(self):
        now = time.time()
        rows = tuple(Chat(str(i), "聊天 " + str(i), "", "VS Code", now-i, "done") for i in range(4))

        class Store:
            def __init__(self, home):
                self.home = home

            def snapshot(self, **_):
                return Snapshot(rows)

        with tempfile.TemporaryDirectory() as directory:
            prefs = Path(directory) / "settings.json"
            store = Store(Path(directory))
            app.init_dpi()
            with patch.object(app, "PREFS", prefs):
                first = tk.Tk()
                widget = app.Watchtower(first, store)
                try:
                    first.update()
                    widget.snapshot = Snapshot(rows)
                    widget.set_mode(app.MODES[-1])
                    widget.limit_text.set("2")
                    widget.commit_limit()
                    widget.render()
                    self.assertEqual([c.id for c in widget.visible], ["0", "1"])
                    # Click the visible block button rather than invoking its helper.
                    widget.list.event_generate("<Button-1>", x=widget.list.winfo_width()-100, y=49)
                    self.assertEqual([c.id for c in widget.visible], ["1", "2"])
                    self.assertIn("0", json.loads(prefs.read_text(encoding="utf8"))["blocked_chats"])
                    widget.block_list_button.invoke()
                    self.assertEqual([c.id for c in widget.visible], ["0"])
                    self.assertEqual(widget.filter_buttons[app.MODES[0]].cget("state"), "disabled")
                    # The recovery entry must survive a session falling out of the live snapshot.
                    widget.snapshot = Snapshot(())
                    widget.render()
                    self.assertEqual(widget.visible[0].title, rows[0].title)
                    widget.remember()
                finally:
                    for task in first.tk.call("after", "info"):
                        first.after_cancel(task)
                    first.destroy()

                second = tk.Tk()
                restored = app.Watchtower(second, store)
                try:
                    second.update()
                    self.assertIn("0", restored.blocked_chats)
                    restored.snapshot = Snapshot(rows)
                    restored.render()
                    self.assertEqual([c.id for c in restored.visible], ["1", "2"])
                    restored.block_list_button.invoke()
                    restored.list.event_generate("<Button-1>", x=restored.list.winfo_width()-100, y=49)
                    self.assertEqual(restored.blocked_chats, {})
                    self.assertEqual(restored.visible, ())
                    restored.block_list_button.invoke()
                    self.assertEqual([c.id for c in restored.visible], ["0", "1"])
                    self.assertEqual(json.loads(prefs.read_text(encoding="utf8"))["blocked_chats"], {})
                finally:
                    for task in second.tk.call("after", "info"):
                        second.after_cancel(task)
                    second.destroy()


if __name__ == "__main__":
    unittest.main()
