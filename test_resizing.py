"""Exercise border dragging, layout, fold/restore and saved window sizes."""

import json
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from monitor import Chat, Snapshot
from token_usage import Usage, UsageSnapshot
from window_resize import resized_bounds


def shutdown(root):
    for job in root.tk.call("after", "info"):
        root.after_cancel(job)
    root.destroy()


class ResizingTest(unittest.TestCase):
    def test_edges_keep_the_opposite_corner_and_minimum(self):
        self.assertEqual(resized_bounds((100, 100, 420, 550), "nw", 1000, 1000, (380, 360)),
                         (140, 290, 380, 360))
        self.assertEqual(resized_bounds((100, 100, 420, 550), "se", 200, 150, (380, 360)),
                         (100, 100, 620, 700))
        self.assertEqual(resized_bounds((100, 100, 420, 550), "w", -100, 0, (380, 360)),
                         (0, 100, 520, 550))

    def test_drag_chat_layout_fold_and_restart(self):
        row = Chat("resize", "This is a longer chat title used for responsive layout", "",
                   "VS Code", time.time(), "done", usage=Usage(150, 3000))
        class Demo:
            def __init__(self, home):
                self.home = home
                self.meta = {}
            def snapshot(self, **_):
                return Snapshot((row,), total_usage=Usage(250, 5000))

        app.init_dpi()
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "PREFS", Path(folder)/"prefs.json"), patch(
                "app.TokenTracker") as tracker:
            tracker.return_value.snapshot.return_value = UsageSnapshot(
                {"resize": row.usage}, Usage(250, 5000))
            root = tk.Tk()
            tower = app.Watchtower(root, Demo(Path(folder)))
            try:
                root.update()
                border = tower.resize_borders.grips["se"]
                border.event_generate("<ButtonPress-1>", x=5, y=5, rootx=500, rooty=600)
                border.event_generate("<B1-Motion>", x=205, y=155, rootx=700, rooty=750)
                border.event_generate("<ButtonRelease-1>", x=205, y=155, rootx=700, rooty=750)
                root.update()
                self.assertEqual((root.winfo_width(), root.winfo_height()), (620, 700))
                header_width = tower.header.winfo_width()
                self.assertAlmostEqual(tower.header.coords(tower.header_controls[-1])[0], header_width-34)
                tower.snapshot = Snapshot((row,), total_usage=Usage(250, 5000))
                tower.update_token_labels()
                tower.render()
                tower.show_chat(0)
                root.update()
                self.assertGreater(tower.chat_view.log.winfo_width(), 500)
                self.assertGreater(tower.chat_view.status.cget("wraplength"), 550)
                self.assertIn("150 token/s", tower.chat_view.tokens.cget("text"))
                before = tower.total_tokens.cget("text")
                self.assertIn("250 token/s", before)
                tower.toggle_collapse()
                root.update()
                self.assertEqual(root.winfo_height(), 92)
                self.assertEqual((tower.width, tower.height), (620, 700))
                tower.remember()
                self.assertEqual(json.loads(app.PREFS.read_text())["height"], 700)
                tower.toggle_collapse()
                root.update()
                self.assertEqual((root.winfo_width(), root.winfo_height()), (620, 700))
                tower.back_from_chat()
                root.update()
                border.event_generate("<ButtonPress-1>", x=5, y=5, rootx=700, rooty=750)
                border.event_generate("<B1-Motion>", x=0, y=0, rootx=-500, rooty=-500)
                border.event_generate("<ButtonRelease-1>", x=0, y=0)
                root.update()
                self.assertEqual((root.winfo_width(), root.winfo_height()), (app.MIN_W, app.MIN_H))
                tower.show_chat(0)
                root.update()
                self.assertTrue(tower.chat_view.input.winfo_ismapped())
                self.assertTrue(tower.chat_view.send_button.winfo_ismapped())
                self.assertLess(tower.chat_view.send_button.winfo_rooty() +
                                tower.chat_view.send_button.winfo_height(),
                                root.winfo_rooty() + root.winfo_height())
                tower.back_from_chat()
                tower.set_chat_block(row)
                self.assertEqual(tower.visible, ())
                self.assertEqual(tower.total_tokens.cget("text"), before)
                tower.width, tower.height = 620, 700
                tower.set_geometry(root.winfo_x(), root.winfo_y())
                root.update()
                tower.remember()
            finally:
                shutdown(root)
            root = tk.Tk()
            tower = app.Watchtower(root, Demo(Path(folder)))
            try:
                root.update()
                self.assertEqual((root.winfo_width(), root.winfo_height()), (620, 700))
            finally:
                shutdown(root)


if __name__ == "__main__":
    unittest.main()
