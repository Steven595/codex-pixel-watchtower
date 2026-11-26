"""Pinned conversations stay on the home list across filters and restarts."""

import json
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from monitor import Chat, Metadata, Snapshot, Store


def destroy(root):
    for job in root.tk.call("after", "info"):
        root.after_cancel(job)
    root.destroy()


class PinningTest(unittest.TestCase):
    def test_old_pin_survives_filters_restart_and_missing_snapshot(self):
        now = time.time()
        rows = (Chat("recent1", "最新会话", "", "VS Code", now, "running"),
                Chat("recent2", "其他会话", "", "VS Code", now-60, "done"),
                Chat("old", "长期项目", "", "VS Code", now-10*86400, "done"))

        class Demo:
            def __init__(self, home):
                self.home = home

            def snapshot(self, **_):
                return Snapshot(rows)

        with tempfile.TemporaryDirectory() as directory:
            prefs = Path(directory) / "settings.json"
            app.init_dpi()
            with patch.object(app, "PREFS", prefs):
                root = tk.Tk()
                tower = app.Watchtower(root, Demo(Path(directory)))
                try:
                    root.update()
                    tower.snapshot = Snapshot(rows)
                    tower.set_mode(app.MODES[-1])
                    tower.render()
                    # Pin an old chat with the actual pixel button.
                    index = next(i for i, chat in enumerate(tower.visible) if chat.id == "old")
                    tower.list.event_generate("<Button-1>", x=22, y=index*app.ROW+22)
                    self.assertEqual(tower.visible[0].id, "old")
                    for mode in app.MODES[:4]:
                        tower.set_mode(mode)
                        self.assertEqual(tower.visible[0].id, "old")
                    tower.set_mode(app.MODES[-1])
                    tower.limit_text.set("1")
                    tower.commit_limit()
                    self.assertEqual([chat.id for chat in tower.visible], ["old", "recent1"])
                    self.assertIn("old", json.loads(prefs.read_text(encoding="utf8"))["pinned_chats"])
                finally:
                    destroy(root)

                root = tk.Tk()
                tower = app.Watchtower(root, Demo(Path(directory)))
                try:
                    root.update()
                    tower.snapshot = Snapshot(rows)
                    tower.render()
                    self.assertEqual([chat.id for chat in tower.visible], ["old", "recent1"])
                    tower.snapshot = Snapshot(())
                    tower.render()
                    self.assertEqual(tower.visible[0].title, "长期项目")
                    # A cached pin remains cancellable even when the source isn't in the snapshot.
                    tower.list.event_generate("<Button-1>", x=22, y=22)
                    self.assertEqual(tower.pinned_chats, {})
                    self.assertEqual(tower.visible, ())
                    tower.snapshot = Snapshot(rows)
                    tower.set_mode(app.MODES[0])
                    self.assertNotIn("old", [chat.id for chat in tower.visible])
                    tower.set_chat_pin(rows[-1])
                    tower.set_chat_block(rows[-1])
                    self.assertNotIn("old", tower.pinned_chats)
                    self.assertIn("old", tower.blocked_chats)
                    tower.toggle_blocked_view()
                    tower.set_chat_pin(tower.visible[0])
                    self.assertNotIn("old", tower.blocked_chats)
                    tower.toggle_blocked_view()
                    self.assertEqual(tower.visible[0].id, "old")
                finally:
                    destroy(root)

    def test_old_pins_are_loaded_beyond_the_top_200_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory))
            now = time.time()
            store.meta = {str(i): Metadata(str(i), str(i), "", "vscode", "", now-400000-i, None)
                          for i in range(205)}
            with patch.object(store, "metadata", return_value=""):
                snapshot = store.snapshot(now, pinned={"204"})
            self.assertIn("204", {chat.id for chat in snapshot.chats})
            self.assertEqual(len(snapshot.chats), 201)


if __name__ == "__main__":
    unittest.main()
