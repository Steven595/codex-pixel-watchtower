"""Project-room routing, isolation, persistence and real Tk interactions."""
import json
import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from project_groups import GroupError, GroupRun, GroupStore, RolloutCursor, TurnExecutor, parse_routes

MEMBERS = [dict(id=str(i)*8+'-1111-2222-3333-'+str(i)*12, title=f'Agent {i}', cwd='', source='VS Code')
           for i in range(1, 4)]


def envelope(*routes):
    return 'Result\n```watchtower\n'+json.dumps({'messages': [{'to': t, 'text': s} for t, s in routes]})+'\n```'


class GroupsTest(unittest.TestCase):
    def test_group_refresh_preserves_mouse_press_until_release(self):
        from group_view import ProjectGroups
        root = tk.Tk()
        root.withdraw()
        try:
            button = tk.Button(root)
            button.configure(state="active")
            for _ in range(12):
                ProjectGroups.set_enabled(button, True)
            self.assertEqual(button.cget("state"), "active")
            ProjectGroups.set_enabled(button, False)
            self.assertEqual(button.cget("state"), "disabled")
            ProjectGroups.set_enabled(button, True)
            self.assertEqual(button.cget("state"), "normal")
        finally:
            root.destroy()

    def group(self, folder=None):
        store = GroupStore(folder, Path('test-codex-home'))
        gid = store.create('Project', MEMBERS)
        return store, store.groups[gid]

    def test_persistence_home_isolation_and_no_restart_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            store, group = self.group(Path(directory))
            group['state'] = 'running'
            group['messages'].append(GroupStore.message('user', 'Me', 'Task'))
            store.save()
            restored = GroupStore(Path(directory), Path('test-codex-home'))
            self.assertEqual(restored.groups[group['id']]['state'], 'stopped')
            self.assertIn('Task', [m['text'] for m in restored.groups[group['id']]['messages']])
            self.assertFalse(GroupStore(Path(directory), Path('other-home')).groups)
            store.path.write_text('{bad', encoding='utf8')
            with self.assertRaises(GroupError):
                GroupStore(Path(directory), Path('test-codex-home'))
            self.assertEqual(store.path.read_text(), '{bad')

    def test_validation_deduplicates_members(self):
        store, _ = self.group()
        for name, members in [('', MEMBERS), ('x'*81, MEMBERS), ('group', [MEMBERS[0]]*2)]:
            with self.assertRaises(GroupError):
                store.create(name, members)

    def test_routes_reject_unknown_self_duplicates_and_malformed(self):
        a, b, c = [m['id'] for m in MEMBERS]
        text = envelope((b,'help'), (b,'help'), (a,'self'), ('outside','bad'))
        routes, warnings = parse_routes(text, MEMBERS, a)
        self.assertEqual(routes, [(b,'help')])
        self.assertEqual(len(warnings), 2)
        self.assertFalse(parse_routes('to '+c+' please do this', MEMBERS, a)[0])
        self.assertTrue(parse_routes('```watchtower\n[]\n```', MEMBERS, a)[1])

    def test_group_delivers_peer_messages_and_summarizes_on_same_ids(self):
        _, group = self.group()
        a, b, c = [m['id'] for m in MEMBERS]
        replies = iter([envelope((b,'implement'), (c,'review')), envelope((c,'check my file')),
                        'review done', envelope((b,'fix edge')), 'fixed', 'Summary'])
        calls, events = [], []
        def execute(member, prompt):
            calls.append((member['id'], prompt))
            return next(replies)
        GroupRun(group, 'USER GOAL', 10, lambda *e: events.append(e), execute).run()
        self.assertEqual([x[0] for x in calls], [a,b,c,c,b,a])
        self.assertIn('implement', calls[1][1])
        self.assertIn('check my file', calls[3][1])
        self.assertIn('fixed', calls[-1][1])
        self.assertTrue(all('USER GOAL' in prompt for _,prompt in calls))
        self.assertEqual(events[-1][0], 'finished')

    def test_budget_prevents_cycles_and_guarantees_each_member_turn(self):
        _, group = self.group()
        a,b,c = [m['id'] for m in MEMBERS]
        calls, events = [], []
        def execute(member, prompt):
            calls.append(member['id'])
            return envelope((b if member['id'] != b else a, 'repeat '+str(len(calls))))
        GroupRun(group, 'goal', 4, lambda *e: events.append(e), execute).run()
        self.assertEqual(calls, [a,b,c,a])
        self.assertTrue(any(e[0]=='message' and e[1]['role']=='system' for e in events))

    def test_failure_never_retries_or_advances(self):
        _, group = self.group()
        calls = []
        def execute(member, prompt):
            calls.append(member['id'])
            raise GroupError('unconfirmed')
        with self.assertRaises(GroupError):
            GroupRun(group,'goal',10,lambda *_:None,execute).run()
        self.assertEqual(len(calls),1)

    def test_cursor_partial_lines_and_turn_correlation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'rollout.jsonl'
            path.write_text('old\n')
            cursor = RolloutCursor(path)
            def record(tid,text):
                return json.dumps({'type':'event_msg','payload':{'type':'task_complete','turn_id':tid,
                                                               'last_agent_message':text}})+'\n'
            with path.open('a') as out:
                out.write(record('wrong','unrelated'))
                out.write(record('wanted','correct')[:-1])
            self.assertEqual(len(cursor.read()),1)
            self.assertFalse(cursor.read())
            with path.open('a') as out:
                out.write('\n')
            executor = TurnExecutor(Path(directory), threading.Event(), lambda _:None, timeout=1)
            self.assertEqual(executor.wait_relay(cursor,'wanted'),'correct')

    def test_relay_stop_does_not_send_another_message(self):
        stopped = threading.Event()
        stopped.set()
        executor = TurnExecutor(Path('.'), stopped, lambda _:None)
        with self.assertRaises(GroupError):
            executor.wait_relay(None,'turn')
        with patch('project_groups.send_reply') as send:
            with self.assertRaises(GroupError):
                executor(MEMBERS[0],'message')
            send.assert_not_called()

    def test_tk_picker_room_drafts_send_and_restore(self):
        import app
        from monitor import Chat, Snapshot
        class Demo:
            def __init__(self, home): self.home=home
            def snapshot(self, **_):
                return Snapshot(tuple(Chat(m['id'],m['title'],'','VS Code',time.time(),'done') for m in MEMBERS))
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk()
            root.withdraw()
            with patch.object(app,'PREFS',Path(directory)/'settings.json'):
                tower=app.Watchtower(root,Demo(Path(directory)))
            groups=tower.project_groups
            try:
                tower.snapshot=tower.store.snapshot()
                root.update()
                groups.create_dialog()
                picker=groups.picker
                root.update()
                def descendants(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from descendants(child)
                entries=[w for w in descendants(picker) if isinstance(w,tk.Entry)]
                listing=next(w for w in descendants(picker) if isinstance(w,tk.Listbox))
                entries[0].insert(0,'Integration room')
                listing.selection_set(0,2)
                listing.event_generate('<<ListboxSelect>>')
                root.update()
                with patch('group_view.messagebox.showerror') as error:
                    next(w for w in descendants(picker) if isinstance(w,tk.Button) and w.cget('text')=='建立项目组').invoke()
                    self.assertFalse(error.called, str(error.call_args))
                root.update()
                self.assertEqual(len(groups.store.groups),1)
                gid=groups.current
                self.assertEqual(len(groups.store.groups[gid]['members']),3)
                groups.input.insert('1.0','Draft')
                groups.select(gid)
                self.assertEqual(groups.input.get('1.0','end-1c'),'Draft')
                groups.hide()
                self.assertEqual(GroupStore(Path(directory),Path(directory)).groups[gid]['draft'],'Draft')
                groups.open(gid)
                root.update()
                self.assertEqual(groups.input.get('1.0','end-1c'),'Draft')
                with patch('group_view.TurnExecutor') as factory:
                    factory.return_value.side_effect=lambda member,prompt:'Done '+member['title']
                    button = groups.send_button
                    x,y = button.winfo_width()//2, button.winfo_height()//2
                    button.event_generate('<Enter>', x=x, y=y)
                    button.event_generate('<ButtonPress-1>', x=x, y=y)
                    # Exercise the UI drain while the user holds the mouse down;
                    # invoking the Python command directly doesn't cover this.
                    for _ in range(8):
                        groups.drain()
                    self.assertEqual(button.cget('state'), 'active')
                    button.event_generate('<ButtonRelease-1>', x=x, y=y)
                    self.assertEqual(groups.statuses[gid], '任务已受理，正在联系协调者…')
                    deadline=time.monotonic()+3
                    while groups.active and time.monotonic()<deadline:
                        root.update()
                        time.sleep(.01)
                    self.assertFalse(groups.active)
                    self.assertEqual(factory.return_value.call_count,4)
                self.assertEqual(len([m for m in groups.store.groups[gid]['messages'] if m['role']=='agent']),4)
                self.assertEqual(GroupStore(Path(directory),Path(directory)).groups[gid]['name'],'Integration room')
                self.assertEqual(groups.input.get('1.0','end-1c'),'')
                # Releasing after dragging out of the button never sends again.
                with patch.object(groups,'send') as send:
                    button.event_generate('<ButtonPress-1>',x=x,y=y)
                    groups.drain()
                    button.event_generate('<ButtonRelease-1>',x=-1,y=-1)
                    send.assert_not_called()
            finally:
                for job in root.tk.call('after','info'): root.after_cancel(job)
                root.destroy()

    def test_home_ctrl_selection_context_menu_location(self):
        import app
        from types import SimpleNamespace
        from monitor import Chat, Snapshot
        from project_groups import build_prompt
        class Demo:
            def __init__(self, home): self.home = home
            def snapshot(self, **_):
                return Snapshot(tuple(Chat(m['id'],m['title'],str(self.home),'VS Code',time.time(),'done') for m in MEMBERS))
        with tempfile.TemporaryDirectory() as directory:
            root = tk.Tk()
            tower = app.Watchtower(root, Demo(Path(directory)), save=False)
            try:
                root.update()
                tower.snapshot = tower.store.snapshot()
                tower.render()
                ids = [c.id for c in tower.visible]
                with patch.object(tower, 'launch') as launch, patch.object(tower, 'toggle_chat_pin') as pin:
                    for i in (0,1):
                        tower.click(SimpleNamespace(x=22,y=i*app.ROW+22,state=4))
                    self.assertEqual(tower.group_selection,set(ids[:2]))
                    launch.assert_not_called()
                    pin.assert_not_called()
                tower.render_key = None
                tower.render()
                tower.highlight(2)
                tower.highlight(-1)
                for i in (0,1):
                    self.assertEqual(tower.list.itemcget('bg'+str(i),'outline'),app.GREEN)
                with patch('tkinter.Menu.tk_popup'), patch('tkinter.Menu.grab_release'):
                    tower.context_menu(SimpleNamespace(x=80,y=22,x_root=10,y_root=10))
                self.assertEqual(tower.group_selection,set(ids[:2]))
                tower.chat_menu.invoke(0)
                root.update()
                win=tower.project_groups.picker
                def descendants(widget):
                    for child in widget.winfo_children():
                        yield child
                        yield from descendants(child)
                entries=[w for w in descendants(win) if isinstance(w,tk.Entry)]
                entries[0].insert(0,'右键创建项目')
                entries[1].delete(0,'end')
                entries[1].insert(0,directory)
                next(w for w in descendants(win) if isinstance(w,tk.Button) and w.cget('text')=='创建项目组').invoke()
                root.update()
                group=tower.project_groups.store.groups[tower.project_groups.current]
                self.assertEqual(group['name'],'右键创建项目')
                self.assertEqual({m['id'] for m in group['members']},set(ids[:2]))
                self.assertEqual(group['location'],str(Path(directory).resolve()))
                self.assertIn(group['location'],build_prompt(group,ids[0],'task','user','request',[]))
                self.assertFalse(tower.group_selection)
                with self.assertRaises(GroupError):
                    tower.project_groups.store.create('invalid', MEMBERS, str(Path(directory)/'missing'))
            finally:
                for job in root.tk.call('after','info'): root.after_cancel(job)
                root.destroy()

    def test_concurrent_groups_stop_and_completion_are_isolated(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from group_view import ProjectGroups
        host = SimpleNamespace(store=SimpleNamespace(home=Path('isolated-test-home')),
                               chat_view=SimpleNamespace(inflight=''), root=None)
        groups = ProjectGroups(host, None)
        groups.render = Mock()
        groups.refresh_rooms = Mock()
        groups.input = Mock()
        groups.input.get.return_value = 'task'
        groups.budget = Mock()
        groups.budget.get.return_value = '8'
        a = groups.store.create('A', MEMBERS[:2])
        other = [dict(m, id='other-'+m['id']) for m in MEMBERS[:2]]
        b = groups.store.create('B', other)
        shared = groups.store.create('Shared', [MEMBERS[0],other[0]])
        entered = {gid:threading.Event() for gid in (a,b,shared)}
        release = {gid:threading.Event() for gid in (a,b,shared)}
        ended = {gid:threading.Event() for gid in (a,b,shared)}
        tokens = {}
        class FakeRun:
            def __init__(self, group, task, budget, emit, executor):
                self.gid, self.emit = group['id'], emit
            def run(self):
                gid = self.gid
                entered[gid].set()
                try:
                    if not release[gid].wait(5):
                        raise AssertionError('test worker timed out')
                    self.emit('message', GroupStore.message('agent',gid,'result '+gid))
                    self.emit('finished','finished '+gid)
                finally:
                    ended[gid].set()
        def executor(home, token, progress):
            tokens[groups.current] = token
            return Mock()
        with patch('group_view.GroupRun',FakeRun), patch('group_view.TurnExecutor',side_effect=executor):
            try:
                groups.current=a
                groups.send()
                self.assertTrue(entered[a].wait(2))
                groups.current=b
                groups.send()
                self.assertTrue(entered[b].wait(2))
                self.assertEqual(set(groups.active),{a,b})
                groups.current=shared
                groups.send()
                self.assertTrue(entered[shared].wait(2))
                self.assertEqual(set(groups.active),{a,b,shared})
                groups.current=a
                groups.stop()
                self.assertTrue(tokens[a].is_set())
                self.assertFalse(tokens[b].is_set())
                release[a].set()
                self.assertTrue(ended[a].wait(2))
                groups.drain()
                self.assertEqual(set(groups.active),{b,shared})
                self.assertEqual(groups.store.groups[b]['state'],'running')
                release[b].set()
                self.assertTrue(ended[b].wait(2))
                groups.drain()
                self.assertEqual(set(groups.active),{shared})
                release[shared].set()
                self.assertTrue(ended[shared].wait(2))
                groups.drain()
                self.assertFalse(groups.active)
                for gid in (a,b,shared):
                    replies=[m['text'] for m in groups.store.groups[gid]['messages'] if m['role']=='agent']
                    self.assertEqual(replies,['result '+gid])
            finally:
                for event in release.values(): event.set()
                for gid in (a,b,shared):
                    if entered[gid].is_set(): ended[gid].wait(2)

    def test_shared_member_queue_fifo_cancel_and_independent_threads(self):
        from project_groups import MemberQueue
        scheduler = MemberQueue()
        owner_stop, waiter_stop = threading.Event(), threading.Event()
        queued, entered, finished = threading.Event(), threading.Event(), threading.Event()
        errors = []
        def waiting():
            try:
                with scheduler.reserve('same',waiter_stop,lambda _:queued.set()):
                    entered.set()
            except GroupError as exc:
                errors.append(str(exc))
            finally:
                finished.set()
        with scheduler.reserve('same',owner_stop,lambda _:None):
            worker = threading.Thread(target=waiting)
            worker.start()
            try:
                self.assertTrue(queued.wait(2))
                self.assertFalse(entered.is_set())
                with scheduler.reserve('different',threading.Event(),lambda _:None):
                    self.assertFalse(entered.is_set())
                waiter_stop.set()
                self.assertTrue(finished.wait(2))
                self.assertFalse(owner_stop.is_set())
                self.assertTrue(errors)
            finally:
                waiter_stop.set()
                worker.join(2)
        self.assertFalse(scheduler.queues)
        order, threads, signals = [], [], [threading.Event() for _ in range(3)]
        def contender(i):
            with scheduler.reserve('same',threading.Event(),lambda _:signals[i].set()):
                order.append(i)
        with scheduler.reserve('same',threading.Event(),lambda _:None):
            for i in range(3):
                thread = threading.Thread(target=contender,args=(i,))
                threads.append(thread)
                thread.start()
                self.assertTrue(signals[i].wait(2))
        for thread in threads:
            thread.join(2)
        self.assertEqual(order,[0,1,2])
        self.assertFalse(scheduler.queues)

    def test_member_queue_releases_on_execution_failure(self):
        from project_groups import MemberQueue
        scheduler = MemberQueue()
        with self.assertRaises(RuntimeError):
            with scheduler.reserve('same',threading.Event(),lambda _:None):
                raise RuntimeError('failure')
        with scheduler.reserve('same',threading.Event(),lambda _:None):
            self.assertEqual(len(scheduler.queues),1)
        self.assertFalse(scheduler.queues)


if __name__=='__main__': unittest.main()
