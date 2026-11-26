"""Embedded group layout, enlarged portraits and chat wheel interactions."""
import json
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import app
from monitor import Chat, Snapshot


class SidebarZoomTest(unittest.TestCase):
    def test_sidebar_stays_in_root_resizes_preserves_run_and_draft(self):
        class Demo:
            def __init__(self, home): self.home = home
        with tempfile.TemporaryDirectory() as directory, patch.object(app, 'PREFS', Path(directory)/'prefs.json'), patch.object(
                app.Watchtower, 'refresh'), patch.object(app.Watchtower, 'sample_tokens'):
            root = tk.Tk()
            tower = app.Watchtower(root, Demo(Path(directory)), save=False)
            try:
                chats = tuple(Chat(tid, tid, directory, 'CLI', time.time(), 'done') for tid in ('a','b'))
                tower.snapshot = Snapshot(chats)
                root.update()
                tower.render()
                image = tower.avatars.image('a', size=64)
                self.assertEqual((image.width(),image.height()), (64,64))
                displayed = tower.list.itemcget(tower.list.find_withtag('avatar-a')[0], 'image')
                self.assertEqual(int(root.tk.call('image','width',displayed)),64)
                self.assertEqual(app.ROW,92)
                card = tower.list.coords('bg0')
                self.assertEqual(card[3]-card[1],86)
                portrait = tower.list.bbox('avatar-a')
                self.assertLessEqual(portrait[3],card[3])
                self.assertEqual(tower.avatars.image('a').width(),32)
                groups = tower.project_groups
                gid = groups.store.create('Room', [dict(id=c.id,title=c.title,cwd=directory) for c in chats])
                old_width = root.winfo_width()
                groups.open(gid)
                root.update()
                self.assertIs(groups.window.winfo_toplevel(), root)
                self.assertFalse(any(isinstance(w,tk.Toplevel) for w in root.winfo_children()))
                self.assertEqual(len(tower.workspace.panes()),2)
                self.assertGreater(root.winfo_width(),old_width)
                self.assertGreaterEqual(groups.window.winfo_width(),560)
                self.assertGreaterEqual(tower.shell.winfo_width(),app.MIN_W-4)
                groups.input.insert('1.0','Unsent draft')
                token = threading.Event()
                groups.active[gid] = token
                groups.open(gid)
                self.assertEqual(len(tower.workspace.panes()),2)
                self.assertEqual(groups.input.get('1.0','end-1c'),'Unsent draft')
                groups.hide()
                root.update()
                self.assertFalse(token.is_set())
                self.assertIn(gid,groups.active)
                self.assertEqual(len(tower.workspace.panes()),1)
                self.assertLess(root.winfo_width(),old_width+20)
                groups.open(gid)
                root.update()
                self.assertEqual(groups.input.get('1.0','end-1c'),'Unsent draft')
                groups.active.clear()
                # The whole app's fold control also safely folds away the sidebar.
                tower.toggle_collapse()
                root.update()
                self.assertFalse(tower.sidebar_open)
                self.assertIsNone(groups.window)
                self.assertEqual(root.winfo_height(),92)
                tower.toggle_collapse()
                root.update()
                self.assertEqual(tower.minimum_size,(app.MIN_W,app.MIN_H))
            finally:
                for job in root.tk.call('after','info'): root.after_cancel(job)
                root.destroy()

    def test_ctrl_wheel_changes_both_chat_fonts_without_editing_draft_and_persists(self):
        class Demo:
            def __init__(self, home): self.home = home
        with tempfile.TemporaryDirectory() as directory, patch.object(app,'PREFS',Path(directory)/'prefs.json'), patch.object(
                app.Watchtower,'refresh'), patch.object(app.Watchtower,'sample_tokens'):
            root = tk.Tk()
            tower = app.Watchtower(root,Demo(Path(directory)))
            try:
                chats = tuple(Chat(tid,tid,directory,'CLI',time.time(),'done') for tid in ('a','b'))
                tower.snapshot = Snapshot(chats)
                tower.body.pack_forget()
                tower.chat_view.open(chats[0])
                view = tower.chat_view
                view.input.insert('1.0','Keep this draft')
                root.update()
                view.input.event_generate('<MouseWheel>',delta=120,state=4)
                self.assertEqual(tower.chat_fonts.size,10)
                self.assertEqual(view.input.get('1.0','end-1c'),'Keep this draft')
                self.assertEqual(view.log.cget('font'),tower.chat_fonts.body.name)
                self.assertEqual(view.log.tag_cget('assistant','font'),tower.chat_fonts.heading.name)
                groups = tower.project_groups
                gid = groups.store.create('Room',[dict(id=c.id,title=c.title,cwd=directory) for c in chats])
                groups.open(gid)
                root.update()
                groups.input.insert('1.0','Group draft')
                groups.log.event_generate('<MouseWheel>',delta=120,state=4)
                self.assertEqual(tower.chat_fonts.size,11)
                self.assertEqual(groups.input.cget('font'),tower.chat_fonts.body.name)
                groups.input.event_generate('<MouseWheel>',delta=-120,state=4)
                self.assertEqual(tower.chat_fonts.size,10)
                self.assertEqual(groups.input.get('1.0','end-1c'),'Group draft')
                groups.input.event_generate('<MouseWheel>',delta=120,state=0)
                self.assertEqual(tower.chat_fonts.size,10)
                for _ in range(40): tower.chat_fonts.change(1)
                self.assertEqual(tower.chat_fonts.size,28)
                for _ in range(40): tower.chat_fonts.change(-1)
                self.assertEqual(tower.chat_fonts.size,8)
                tower.chat_fonts.change(5)
                groups.hide()
                root.update()
                tower.remember()
                self.assertEqual(json.loads(app.PREFS.read_text())['chat_font_size'],13)
                for job in root.tk.call('after','info'): root.after_cancel(job)
                root.destroy()
                root = tk.Tk()
                tower = app.Watchtower(root,Demo(Path(directory)))
                root.update()
                self.assertEqual(tower.chat_fonts.size,13)
            finally:
                for job in root.tk.call('after','info'): root.after_cancel(job)
                root.destroy()


if __name__ == '__main__': unittest.main()
