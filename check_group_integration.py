"""Real Codex group collaboration against a local model and disposable histories.
No credentials, user conversations or external model requests are used.
"""
from contextlib import closing
import http.server
import json
import os
import queue
import sqlite3
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from chat_backend import Rpc, Transcript, find_codex
from monitor import Store, db_file
from project_groups import GroupRun, GroupStore, TurnExecutor
from group_view import ProjectGroups


def main():
    calls, members = [], []
    class Model(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            calls.append(body)
            number = len(calls)
            if number <= 2:
                text = 'SEED_HISTORY_RESPONSE'
            elif number == 3:
                text = 'Plan\n```watchtower\n'+json.dumps({'messages':[{'to':members[1]['id'],'text':'IMPLEMENT_SHARED_TASK'}]})+'\n```'
            elif number == 4:
                text = 'Worker done\n```watchtower\n'+json.dumps({'messages':[{'to':members[0]['id'],'text':'VERIFY_WORKER_RESULT'}]})+'\n```'
            elif number == 5:
                text = 'VERIFIED_WORKER_RESULT'
            else:
                text = 'FINAL_GROUP_SUMMARY'
            item = {'type':'message','id':f'msg_{number}','role':'assistant','status':'completed',
                    'content':[{'type':'output_text','text':text,'annotations':[]}]}
            response = {'id':f'resp_{number}','object':'response','model':'gpt-5.4','status':'completed',
                        'created_at':0,'output':[item], 'usage':{'input_tokens':16,'output_tokens':8,'total_tokens':24}}
            frames = [
                {'type':'response.created','response':response | {'status':'in_progress','output':[]}},
                {'type':'response.output_item.added','output_index':0,'item':item | {'status':'in_progress','content':[]}},
                {'type':'response.output_text.delta','item_id':item['id'],'output_index':0,'content_index':0,'delta':text},
                {'type':'response.output_item.done','output_index':0,'item':item},
                {'type':'response.completed','response':response}]
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream')
            self.end_headers()
            for frame in frames:
                self.wfile.write(('data: '+json.dumps(frame)+'\n\n').encode())
                self.wfile.flush()
            self.wfile.write(b'data: [DONE]\n\n')

    model = http.server.ThreadingHTTPServer(('127.0.0.1',0),Model)
    threading.Thread(target=model.serve_forever,daemon=True).start()
    env = {'NO_PROXY':'127.0.0.1,localhost','no_proxy':'127.0.0.1,localhost','HTTP_PROXY':'','HTTPS_PROXY':'','ALL_PROXY':''}
    try:
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, env):
            home=Path(directory)
            (home/'config.toml').write_text(
                'model = "gpt-5.4"\nmodel_provider = "local_mock"\napproval_policy = "never"\n'
                'sandbox_mode = "read-only"\n[model_providers.local_mock]\nname = "Local group test"\n'
                f'base_url = "http://127.0.0.1:{model.server_port}/v1"\nwire_api = "responses"\n'
                'request_max_retries = 0\nstream_max_retries = 0\n',encoding='utf8')
            events=queue.Queue()
            rpc=Rpc(find_codex(),home,lambda _,frame:events.put(frame))
            try:
                rpc.initialize()
                a=rpc.call('thread/start',{'cwd':directory})['thread']['id']
                rpc.call('turn/start',{'threadId':a,'input':[{'type':'text','text':'LEADER_EXISTING_HISTORY','text_elements':[]}]})
                deadline=time.monotonic()+30
                while time.monotonic()<deadline:
                    frame=events.get(timeout=30)
                    if frame.get('method')=='turn/completed':
                        assert frame['params']['turn']['status']=='completed',frame
                        break
                else: raise AssertionError('Leader seed timed out')
            finally: rpc.close()
            proc=subprocess.Popen(['node',str(Path(__file__).parent/'vscode_bridge/test_host.js'),find_codex(),directory],
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  encoding='utf8',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            responses=queue.Queue()
            threading.Thread(target=lambda:[responses.put(json.loads(line)) for line in proc.stdout],daemon=True).start()
            try:
                info=responses.get(timeout=35)
                assert 'error' not in info,info
                b=info['threadId']
                # The fixture is a CLI app-server, labelled as VS Code only in its disposable DB.
                with closing(sqlite3.connect(db_file(home,'state'))) as db:
                    db.execute("update threads set source='vscode', originator='vscode' where id=?",(b,))
                    db.commit()
                members.extend([dict(id=a,title='Leader',cwd=directory,source='CLI'),
                                dict(id=b,title='Worker',cwd=directory,source='VS Code')])
                rooms=GroupStore(home/'rooms',home)
                gid=rooms.create('Integration project',members)
                root=tk.Tk()
                root.withdraw()
                host=SimpleNamespace(root=root,pinned=False,
                                     base=('Microsoft YaHei UI',9),small=('Microsoft YaHei UI',8),
                                     titlefont=('Microsoft YaHei UI',10,'bold'),
                                     store=SimpleNamespace(home=home),chat_view=SimpleNamespace(inflight=''))
                host.button=lambda parent,text,command,**_:tk.Button(parent,text=text,command=command)
                groups=ProjectGroups(host,None)
                groups.store=rooms
                try:
                    groups.open(gid)
                    root.update()
                    groups.budget.set('8')
                    groups.input.insert('1.0','GROUP_INTEGRATION_GOAL')
                    executor_factory=lambda home,token,progress:TurnExecutor(home,token,progress,timeout=30)
                    with patch('bridge_client.records',return_value=[info]), patch(
                            'group_view.TurnExecutor',side_effect=executor_factory):
                        button=groups.send_button
                        x,y=button.winfo_width()//2,button.winfo_height()//2
                        button.event_generate('<Enter>',x=x,y=y)
                        button.event_generate('<ButtonPress-1>',x=x,y=y)
                        for _ in range(8):groups.drain()
                        assert button.cget('state')=='active'
                        button.event_generate('<ButtonRelease-1>',x=x,y=y)
                        assert gid in groups.active,'Mouse release did not dispatch the group task'
                        assert groups.input.get('1.0','end-1c')==''
                        deadline=time.monotonic()+90
                        while groups.active and time.monotonic()<deadline:
                            root.update()
                            groups.drain()
                            time.sleep(.025)
                        assert not groups.active,'Group task did not finish'
                        assert rooms.groups[gid]['state']=='idle',groups.statuses[gid]
                    records=rooms.groups[gid]['messages']
                    assert [m['text'] for m in records if m['role']=='user']==['GROUP_INTEGRATION_GOAL']
                    assert sum(m['role']=='agent' for m in records)==4
                    print('PASS: group Send button press -> repeated UI refresh -> release dispatched exactly once')
                finally:
                    for token in groups.active.values():token.set()
                    root.destroy()
                assert len(calls)==6, len(calls)
                assert 'LEADER_EXISTING_HISTORY' in json.dumps(calls[2])
                assert 'SEED_TEST_CONTEXT' in json.dumps(calls[3])
                assert 'IMPLEMENT_SHARED_TASK' in json.dumps(calls[3])
                assert 'VERIFY_WORKER_RESULT' in json.dumps(calls[4])
                assert 'VERIFIED_WORKER_RESULT' in json.dumps(calls[5])
                assert records[-1]['role']=='system' and '结束' in records[-1]['text']
                store=Store(home)
                store.snapshot(include_usage=False)
                assert set(store.meta)=={a,b}, 'Group run created an unexpected thread'
                for tid in (a,b):
                    messages=Transcript(home).read(tid,store.meta[tid].path)
                    assert any('GROUP_INTEGRATION_GOAL' in m.text for m in messages)
                print('PASS: real CLI resumes leader with original history; bridge sends to existing worker with history')
                print('PASS: leader -> worker -> leader -> summary, exact turn IDs, no replacement threads')
                print('PASS: all 6 model calls used disposable local mock; existing conversations untouched')
            finally:
                if proc.poll() is None:
                    proc.stdin.write('{"method":"quit"}\n');proc.stdin.flush()
                    try: proc.wait(5)
                    except subprocess.TimeoutExpired: proc.kill();proc.wait()
                for stream in (proc.stdin,proc.stdout,proc.stderr): stream.close()
    finally:
        model.shutdown();model.server_close()


if __name__=='__main__': main()
