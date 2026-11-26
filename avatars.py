"""Persistent per-conversation characters and shared, lazily loaded Tk frames."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from math import gcd
from pathlib import Path
import tkinter as tk


CHARACTER_NAMES = {1: 'Alex', 2: 'Blake', 3: 'Casey', 4: 'Dylan', 5: 'Elliot', 6: 'Finley', 7: 'Gray', 8: 'Harper', 9: 'Indigo', 10: 'Jordan', 11: 'Kai', 12: 'Logan', 13: 'Morgan', 14: 'Noah', 15: 'Oliver', 16: 'Parker', 17: 'Quinn', 18: 'Riley', 19: 'Sawyer', 20: 'Taylor', 21: 'Avery', 22: 'Bailey', 23: 'Cameron', 24: 'Dakota', 25: 'Emerson', 26: 'Frankie', 27: 'Hayden', 28: 'Jamie', 29: 'Kendall', 30: 'Lane', 31: 'Micah', 32: 'Nico', 33: 'Oakley', 34: 'Peyton', 35: 'Reese', 36: 'Rowan', 37: 'Sage', 38: 'Skyler', 39: 'Toby', 40: 'Val', 41: 'Wren', 42: 'Xander', 43: 'Yara', 44: 'Zoe'}

ASSET_MANIFEST = Path(__file__).resolve().parent / "assets/avatar_animations/manifest.json"


class AvatarAssignments:
    def __init__(self, folder, home, character_ids):
        digest = hashlib.sha256(str(Path(home).resolve()).casefold().encode()).hexdigest()[:16]
        self.path = Path(folder) / f"avatars-{digest}.json" if folder else None
        self.characters = tuple(sorted(character_ids))
        self.mapping = {}
        self.warning = ""
        self.writable = True
        if self.path and self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if data.get("version") != 1 or not isinstance(data.get("assignments"), dict):
                    raise ValueError("invalid avatar assignments")
                self.mapping = {tid: cid for tid, cid in data["assignments"].items()
                                if isinstance(tid, str) and tid and type(cid) is int
                                and cid in self.characters}
            except (OSError, ValueError, AttributeError) as exc:
                # Keep an unreadable file intact instead of silently replacing it.
                self.warning = f"头像分配记录读取失败：{exc}"
                self.writable = False

    def ensure(self, thread_ids):
        if not self.characters:
            return
        counts = Counter(self.mapping.values())
        changed = False
        for tid in sorted(set(thread_ids)):
            if not tid or tid in self.mapping:
                continue
            # Use every character before reusing one; UUID breaks ties stably.
            cid = min(self.characters, key=lambda n: (
                counts[n], hashlib.sha256(f"{tid}:{n}".encode()).digest()))
            self.mapping[tid] = cid
            counts[cid] += 1
            changed = True
        if changed:
            self.save()

    def save(self):
        if not self.path or not self.writable:
            return
        temp = self.path.with_suffix(f".{os.getpid()}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps({"version": 1, "assignments": self.mapping}, ensure_ascii=False),
                            encoding="utf-8")
            temp.replace(self.path)
            self.warning = ""
        except OSError as exc:
            self.warning = f"头像分配记录保存失败：{exc}"
        finally:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass

    def character(self, thread_id):
        if thread_id not in self.mapping:
            self.ensure([thread_id])
        return self.mapping.get(thread_id)


class AvatarImages:
    """One shared image cache; the host owns a single 220 ms animation timer."""
    def __init__(self, root, folder, home, manifest=ASSET_MANIFEST):
        self.root = root
        self.manifest = Path(manifest)
        self.characters = {}
        self.frames = {}
        self.warning = ""
        self.duration = 220
        try:
            data = json.loads(self.manifest.read_text(encoding="utf-8"))
            self.characters = {entry["id"]: entry for entry in data["characters"]}
            self.duration = max(80, int(data.get("frame_duration_ms", 220)))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self.warning = f"头像素材不可用：{exc}"
        self.assignments = AvatarAssignments(folder, home, self.characters)

    def name(self, thread_id):
        return CHARACTER_NAMES.get(self.assignments.character(thread_id), 'Agent')

    def image(self, thread_id, busy=False, frame=0, size=32):
        cid = self.assignments.character(thread_id)
        if cid is None:
            return None
        state = "work" if busy else "idle"
        key = (cid, state, size)
        if key not in self.frames:
            entry = self.characters[cid]
            paths = entry.get(state + "_frames") or [entry["avatar"]]
            factor = gcd(96, size)
            def load(path):
                source = tk.PhotoImage(master=self.root, file=str(self.manifest.parent / path))
                return source.zoom(size//factor, size//factor).subsample(96//factor, 96//factor)
            try:
                self.frames[key] = tuple(load(path) for path in paths)
            except (OSError, tk.TclError) as exc:
                self.warning = f"头像帧加载失败：{exc}"
                try:
                    self.frames[key] = (load(entry["avatar"]),)
                except (OSError, tk.TclError):
                    self.frames[key] = ()
        frames = self.frames[key]
        return frames[frame % len(frames)] if frames else None
