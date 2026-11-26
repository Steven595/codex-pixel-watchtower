import json
import tempfile
import unittest
import threading
import time
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path

from unittest.mock import patch
from token_usage import TokenTracker, Usage, UsageSnapshot, day_start, token_delta, usage_label

NOW = datetime(2026, 11, 24, 1, 0, 0, tzinfo=timezone.utc).timestamp()


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


def meta(tid, created=NOW-86400):
    return (json.dumps({"type": "session_meta", "payload": {
        "id": tid, "timestamp": iso(created)}}) + "\n").encode()


def event(stamp, total, last=None):
    info = {"total_token_usage": {"total_tokens": total}}
    if last is not None:
        info["last_token_usage"] = {"total_tokens": last}
    return (json.dumps({"type": "event_msg", "timestamp": iso(stamp), "payload": {
        "type": "token_count", "info": info}}) + "\n").encode()


class TokenUsageTest(unittest.TestCase):
    def test_half_second_sampler_runs_independently_of_slow_chat_monitor(self):
        import app
        from monitor import Snapshot
        samples = []
        unblock = threading.Event()
        class SlowStore:
            home = Path(".")
            meta = {}
            def snapshot(self, **_):
                unblock.wait(3)
                return Snapshot(())
        class FastTracker:
            def snapshot(self):
                samples.append(time.monotonic())
                return UsageSnapshot({}, Usage(80, 120))
        app.init_dpi()
        with patch.object(app, "TokenTracker", return_value=FastTracker()):
            root = tk.Tk()
            tower = app.Watchtower(root, SlowStore(), save=False)
            root.withdraw()
            try:
                end = time.monotonic()+1.2
                while time.monotonic()<end:
                    root.update()
                    time.sleep(.005)
                self.assertEqual(app.TOKEN_POLL_MS, 500)
                self.assertGreaterEqual(len(samples), 3)
                self.assertTrue(tower.polling, "Slow chat read should still be pending")
                for interval in [b-a for a,b in zip(samples,samples[1:])]:
                    self.assertGreater(interval, .45)
                    self.assertLess(interval, .75)
                self.assertIn("80 token/s", tower.total_tokens.cget("text"))
            finally:
                unblock.set()
                for job in root.tk.call("after", "info"):
                    root.after_cancel(job)
                root.destroy()

    def test_cumulative_differences_dedup_resets_and_no_double_counting_subsets(self):
        self.assertEqual(token_delta({"total_token_usage": {"total_tokens": 100},
                                      "last_token_usage": {"total_tokens": 20}}, None), (20, 100))
        self.assertEqual(token_delta({"total_token_usage": {"total_tokens": 100}}, 100), (0, 100))
        self.assertEqual(token_delta({"total_token_usage": {"total_tokens": 160}}, 100), (60, 160))
        self.assertEqual(token_delta({"total_token_usage": {"total_tokens": 10},
                                      "last_token_usage": {"total_tokens": 10}}, 160), (10, 10))
        self.assertEqual(token_delta(None, 50), (0, 50))
        self.assertEqual(token_delta({"total_token_usage": {
            "input_tokens": 100, "cached_input_tokens": 80,
            "output_tokens": 20, "reasoning_output_tokens": 10}}, 0), (120, 120))

    def test_startup_history_incremental_partial_write_archive_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / "home"
            sessions = home / "sessions/2026/11/23"
            sessions.mkdir(parents=True)
            log = sessions / "rollout-test.jsonl"
            midnight = day_start(NOW)
            log.write_bytes(meta("a") + event(midnight-10, 1000, 1000)
                            + event(NOW-120, 1100, 100) + event(NOW-.3, 1150, 50)
                            + event(NOW-.2, 1150, 50))
            cache = Path(folder) / "usage.sqlite"
            tracker = TokenTracker(home, cache)
            usage = tracker.snapshot(NOW)
            self.assertEqual(usage.chats["a"], Usage(5, 150))
            self.assertEqual(usage.total, Usage(5, 150))
            self.assertEqual(tracker.snapshot(NOW).total, usage.total)
            partial = event(NOW-.05, 1220, 70)
            with log.open("ab") as stream:
                stream.write(partial[:-3])
            self.assertEqual(tracker.snapshot(NOW).total, Usage(5, 150))
            with log.open("ab") as stream:
                stream.write(partial[-3:])
            self.assertEqual(tracker.snapshot(NOW).total, Usage(12, 220))
            # Identical archive copies and cache restarts don't double consumption.
            archive = home / "archived_sessions"
            archive.mkdir()
            (archive / "same.jsonl").write_bytes(log.read_bytes())
            self.assertEqual(TokenTracker(home, cache).snapshot(NOW).total, Usage(12, 220))
            self.assertEqual(tracker.snapshot(NOW+10).total, Usage(0, 220))
            # A rewrite replaces this file's accounting instead of accumulating it.
            (archive / "same.jsonl").unlink()
            log.write_bytes(meta("b") + event(NOW-.1, 5, 5))
            self.assertEqual(tracker.snapshot(NOW).chats["b"], Usage(.5, 5))

    def test_new_day_shanghai_and_subagents_are_in_global_total(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / "home"
            directory = home / "sessions/2026/11/24"
            directory.mkdir(parents=True)
            midnight = day_start(NOW)
            self.assertEqual(datetime.fromtimestamp(midnight, timezone.utc).hour, 16)
            (directory / "parent.jsonl").write_bytes(
                meta("parent") + event(midnight-1, 100, 100) + event(midnight+1, 140, 40))
            (directory / "child.jsonl").write_bytes(
                meta("child") + event(midnight+2, 30, 30))
            tracker = TokenTracker(home, Path(folder)/"cache.sqlite")
            usage = tracker.snapshot(midnight+20)
            self.assertEqual(usage.chats["parent"], Usage(0, 40))
            self.assertEqual(usage.total, Usage(0, 70))
            self.assertEqual(tracker.snapshot(midnight+86400+20).total, Usage(0, 0))

    def test_inherited_history_only_sets_baseline(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / "home"
            home.mkdir()
            log = home / "fork.jsonl"
            log.write_bytes(meta("child", NOW-15) + event(NOW-100, 1000, 1000)
                            + event(NOW-.1, 1080, 80))
            tracker = TokenTracker(home, Path(folder)/"cache.sqlite")
            result = tracker.snapshot(NOW, [log])
            self.assertEqual(result.chats["child"], Usage(8, 80))

    def test_ten_second_boundary_and_future_events(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            log = home / "timeline.jsonl"
            log.write_bytes(meta("timeline") + event(NOW-10, 100, 100)
                            + event(NOW-9.5, 120, 20) + event(NOW+.1, 200, 80))
            tracker = TokenTracker(home, home/"cache.sqlite")
            self.assertEqual(tracker.snapshot(NOW, [log]).total, Usage(2, 120))
            self.assertEqual(tracker.snapshot(NOW+.5, [log]).total, Usage(8, 200))

    def test_fractional_rates_are_visible(self):
        self.assertIn("0.1 token/s", usage_label(Usage(.1, 1)))
        self.assertIn("1,200 token/s", usage_label(Usage(1200, 12000)))


if __name__ == "__main__":
    unittest.main()
