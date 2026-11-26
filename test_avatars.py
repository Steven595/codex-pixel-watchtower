"""Conversation identity, state changes and real Tk avatar integration."""
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import app
from avatars import AvatarAssignments
from group_view import ProjectGroups
from monitor import Chat, Snapshot
from project_groups import GroupRun, GroupStore


class AvatarTest(unittest.TestCase):
    def test_assignments_survive_restart_reuse_balanced_and_home_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            a = AvatarAssignments(folder, folder/'home', range(1, 45))
            ids = [f'thread-{i:02}' for i in range(44)]
            a.ensure(ids)
            self.assertEqual(len(set(a.mapping.values())), 44)
            original = dict(a.mapping)
            a.ensure(['new-chat', 'another-chat'])
            self.assertTrue(all(a.mapping[k] == v for k, v in original.items()))
            restored = AvatarAssignments(folder, folder/'home', range(1, 45))
            self.assertEqual(restored.mapping, a.mapping)
            self.assertFalse(AvatarAssignments(folder, folder/'other-home', range(1,45)).mapping)
            a.path.write_text('broken', encoding='utf-8')
            damaged = AvatarAssignments(folder, folder/'home', range(1,45))
            damaged.ensure(['still-renders'])
            self.assertTrue(damaged.warning)
            self.assertEqual(a.path.read_text(), 'broken')

    def test_tk_new_chat_home_group_message_identity_animation_and_small_layout(self):
        class Demo:
            def __init__(self, home): self.home = home
        with tempfile.TemporaryDirectory() as directory, patch.object(app, 'PREFS', Path(directory)/'settings.json'), patch.object(
                app.Watchtower, 'refresh'), patch.object(app.Watchtower, 'sample_tokens'):
            root = tk.Tk()
            tower = app.Watchtower(root, Demo(Path(directory)))
            errors = []
            root.report_callback_exception = lambda *args: errors.append(args)
            try:
                # Exercise the actual creation callback, without starting a Codex turn.
                tower.created_chat('new-chat', directory, 'Hello')
                assigned = tower.avatars.assignments.mapping['new-chat']
                self.assertEqual(AvatarAssignments(Path(directory), Path(directory), range(1,45)).character('new-chat'), assigned)
                tower.chat_view.inflight = ''
                tower.back_from_chat()
                chats = tuple(Chat(tid, 'Same name', directory, 'VS Code', time.time(), state)
                              for tid, state in [('new-chat','running'), ('other-chat','done')])
                tower.snapshot = Snapshot(chats)
                root.update()
                tower.render()
                self.assertEqual(len(tower.list.find_withtag('avatar')), 2)
                group = tower.project_groups
                members = [dict(id=c.id, title=c.title, cwd=c.cwd, source=c.source) for c in chats]
                gid = group.store.create('Avatar test', members)
                room = group.store.groups[gid]
                room['messages'] = [GroupStore.message('agent', c.title, 'Reply', thread_id=c.id) for c in chats]
                group.open(gid)
                root.update()
                self.assertEqual(len(group.member_avatar_labels), 2)
                self.assertEqual([tid for _,tid in group.message_avatar_items], ['new-chat','other-chat'])
                for frame in range(4):
                    group.paint_avatars(frame, {'new-chat'})
                    self.assertEqual(str(group.member_avatar_labels['new-chat'][0].cget('image')),
                                     str(tower.avatars.image('new-chat', True, frame)))
                    self.assertEqual(str(group.log.image_cget(group.message_avatar_items[1][0], 'image')),
                                     str(tower.avatars.image('other-chat', False, frame)))
                group.paint_avatars(0, set())
                self.assertIn('空闲', group.member_avatar_labels['new-chat'][0].cget('text'))
                group.events.put((gid, 'member_state', ('other-chat', True)))
                group.drain()
                self.assertIn('other-chat', tower.busy_chat_ids())
                group.events.put((gid, 'member_state', ('other-chat', False)))
                group.drain()
                self.assertNotIn('other-chat', tower.busy_chat_ids())
                # Resizing must leave the real send control mapped inside the window.
                root.geometry(f'{tower.minimum_size[0]}x550')
                root.update()
                button = group.send_button
                self.assertTrue(button.winfo_ismapped())
                self.assertGreater(button.winfo_width(), 20)
                self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),
                                     group.window.winfo_rooty()+group.window.winfo_height())
                # Avatar refresh must preserve a press and submit only on release.
                x, y = button.winfo_width()//2, button.winfo_height()//2
                with patch.object(group, 'send') as send:
                    button.event_generate('<ButtonPress-1>', x=x, y=y)
                    for frame in range(4):
                        group.drain()
                        tower.paint_avatars()
                    button.event_generate('<ButtonRelease-1>', x=x, y=y)
                    send.assert_called_once()
                group.hide()
                group.open(gid)
                root.update()
                tower.paint_avatars()
                self.assertEqual(len(group.message_avatar_items), 2)
                self.assertEqual(tower.avatars.assignments.character('new-chat'), assigned)
                self.assertFalse(errors)
                self.assertIsNotNone(tower.avatar_job)
                for job in root.tk.call('after','info'):
                    if job != tower.avatar_job:
                        root.after_cancel(job)
                root.destroy()
                self.assertIsNone(tower.avatar_job)
            finally:
                try:
                    if root.winfo_exists():
                        for job in root.tk.call('after','info'): root.after_cancel(job)
                        root.destroy()
                except tk.TclError:
                    pass

    def test_member_identity_ignores_duplicate_names_and_state_clears_on_error(self):
        members = [dict(id='a', title='same'), dict(id='b', title='same')]
        group = dict(id='g', name='Group', members=members, messages=[])
        self.assertEqual(ProjectGroups.message_member_id(
            dict(role='agent', author='same', thread_id='b'), group), 'b')
        self.assertIsNone(ProjectGroups.message_member_id(dict(role='agent', author='same'), group))
        events = []
        def fail(*_): raise RuntimeError('turn failed')
        with self.assertRaises(RuntimeError):
            GroupRun(group, 'Task', 4, lambda *e: events.append(e), fail).run()
        self.assertEqual([value for kind,value in events if kind=='member_state'], [('a',True),('a',False)])


if __name__ == '__main__':
    unittest.main()
