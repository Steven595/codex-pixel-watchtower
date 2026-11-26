"""Real CLI, original connection, and overlay HTTP delivery in a disposable home.

Run directly with Python. Uses a local mock model; no user conversations or API.
"""

import http.server
import json
import queue
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from bridge_client import request, send_reply, BridgeError
from chat_backend import find_codex, Transcript, rename_chat, Rpc
from monitor import Store
from app import Watchtower, init_dpi


def main():
    requests = []
    class Model(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            number = len(requests)
            message = {"type": "message", "id": f"msg_{number}", "role": "assistant",
                       "status": "completed", "content": [
                           {"type": "output_text", "text": f"LOCAL_REPLY_{number}", "annotations": []}]}
            response = {"id": f"resp_{number}", "object": "response", "model": "gpt-5.4",
                        "status": "completed", "created_at": 0, "output": [message],
                        "usage": {"input_tokens": 16, "output_tokens": 8, "total_tokens": 24}}
            frames = [
                {"type": "response.created", "response": response | {"status": "in_progress", "output": []}},
                {"type": "response.output_item.added", "output_index": 0,
                 "item": message | {"status": "in_progress", "content": []}},
                {"type": "response.output_text.delta", "item_id": message["id"], "output_index": 0,
                 "content_index": 0, "delta": f"LOCAL_REPLY_{number}"},
                {"type": "response.output_item.done", "output_index": 0, "item": message},
                {"type": "response.completed", "response": response},
            ]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for frame in frames:
                self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")

    model = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "config.toml").write_text(
                'model = "gpt-5.4"\nmodel_provider = "local_mock"\napproval_policy = "never"\n'
                'sandbox_mode = "read-only"\n[model_providers.local_mock]\n'
                f'name = "Watchtower mock"\nbase_url = "http://127.0.0.1:{model.server_port}/v1"\n'
                'wire_api = "responses"\nrequest_max_retries = 0\nstream_max_retries = 0\n', encoding="utf8")
            proc = subprocess.Popen(["node", str(Path(__file__).parent / "vscode_bridge/test_host.js"),
                                     find_codex(), directory], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, encoding="utf8", errors="replace",
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            frames = queue.Queue()
            def collect():
                for line in proc.stdout:
                    frames.put(json.loads(line))
            threading.Thread(target=collect, daemon=True).start()
            def command(data):
                proc.stdin.write(json.dumps(data) + "\n")
                proc.stdin.flush()
            try:
                info = frames.get(timeout=30)
                assert "error" not in info, info
                tid = info["threadId"]
                receipts = []
                def observed_request(*args, **kwargs):
                    receipt = request(*args, **kwargs)
                    if args[1] == "send":
                        receipts.append(receipt)
                    return receipt

                # Exercise the actual overlay Send button and worker, while the
                # fixture retains the original writer lock in another process.
                init_dpi()
                root = tk.Tk()
                overlay = Watchtower(root, Store(home), save=False)
                root.withdraw()
                try:
                    snapshot = overlay.store.snapshot()
                    target = next(chat for chat in snapshot.chats if chat.id == tid)
                    overlay.chat_view.open(replace(target, source="VS Code"))
                    root.withdraw()
                    overlay.chat_view.input.insert("1.0", "SMALL_WINDOW_REPLY_中文")
                    with patch("bridge_client.records", return_value=[info]), patch(
                            "bridge_client.request", side_effect=observed_request):
                        overlay.chat_view.send_button.invoke()
                        deadline = time.monotonic() + 20
                        while time.monotonic() < deadline:
                            root.update()
                            if receipts and not overlay.chat_view.inflight:
                                break
                            time.sleep(.01)
                        assert receipts, overlay.chat_view.notes.get(tid)
                        assert not overlay.chat_view.input.get("1.0", "end-1c")
                    sent = receipts[0]
                finally:
                    overlay.chat_view.session.close()
                    for job in root.tk.call("after", "info"):
                        root.after_cancel(job)
                    root.destroy()
                command({"method": "check", "turnId": sent["turnId"]})
                complete = frames.get(timeout=20)
                assert complete.get("status") == "completed", complete
                assert complete["thread"]["id"] == tid
                assert len(requests) == 2, len(requests)
                assert "SMALL_WINDOW_REPLY_" in json.dumps(requests[1]), "Model missed overlay reply"
                duplicate = request(info, "send", {"threadId": tid, "text": "SMALL_WINDOW_REPLY_中文",
                                                  "deliveryId": sent["deliveryId"]})
                assert duplicate == sent
                assert len(requests) == 2, "Duplicate delivery invoked model twice"
                try:
                    request(info | {"token": "x"*64}, "health", {})
                    raise AssertionError("Unauthenticated request was accepted")
                except BridgeError:
                    pass
                store = Store(home)
                store.snapshot()
                messages = Transcript(home).read(tid, store.meta[tid].path)
                assert any(m.role == "user" and m.text == "SMALL_WINDOW_REPLY_中文" for m in messages)
                assert any(m.role == "assistant" and m.text == "LOCAL_REPLY_2" for m in messages)
                print("PASS: overlay Send button, same connection, same thread, Chinese reply, response and transcript")
                print("PASS: duplicate delivery suppressed; unauthenticated request rejected")
                # A metadata-only connection can rename a thread while the
                # original connection keeps its writer lease, without another model call.
                rename_chat(home, tid, "已存在聊天_中文", rpc_factory=Rpc)
                store.snapshot()
                assert store.meta[tid].title == "已存在聊天_中文"
                assert len(requests) == 2
                print("PASS: existing thread renamed in Codex storage without resume or model call")

                # The actual Create form uses a fresh connection and its own
                # new thread, while the original VS Code-style thread remains open.
                root = tk.Tk()
                overlay = Watchtower(root, Store(home), save=False)
                root.withdraw()
                try:
                    overlay.new_chat_button.invoke()
                    form = overlay.new_chat_dialog
                    form.window.withdraw()
                    form.cwd.set(directory)
                    form.name.set("新聊天自定义名称")
                    form.message.insert("1.0", "NEW_CHAT_FIRST_MESSAGE_中文")
                    original_factory = overlay.chat_view.session.rpc_factory
                    def local_rpc(exe, home, observer):
                        import os
                        env = dict(os.environ, NO_PROXY="127.0.0.1,localhost",
                                   no_proxy="127.0.0.1,localhost", HTTP_PROXY="", HTTPS_PROXY="", ALL_PROXY="")
                        return original_factory(exe, home, observer, env=env)
                    overlay.chat_view.session.rpc_factory = local_rpc
                    form.submit_button.invoke()
                    root.withdraw()
                    deadline = time.monotonic() + 20
                    new_id = ""
                    while time.monotonic() < deadline:
                        root.update()
                        root.withdraw()
                        new_id = overlay.chat_view.thread_id
                        if new_id and not overlay.chat_view.inflight:
                            break
                        time.sleep(.01)
                    assert new_id and new_id != tid, overlay.chat_view.notes
                    assert not overlay.chat_view.inflight, overlay.chat_view.notes
                    assert not overlay.chat_view.input.get("1.0", "end-1c")
                    store = Store(home)
                    store.snapshot()
                    assert new_id in store.meta
                    assert store.meta[new_id].title == "新聊天自定义名称", store.meta[new_id].title
                    new_messages = Transcript(home).read(new_id, store.meta[new_id].path)
                    assert any(m.text == "NEW_CHAT_FIRST_MESSAGE_中文" for m in new_messages)
                    assert any(m.text == "LOCAL_REPLY_3" for m in new_messages)
                    assert len(requests) == 3
                    print("PASS: Create button, selected workspace, first message, new thread and model reply")
                    overlay.set_chat_pin(overlay.chat_view.chat)
                    overlay.chat_view.rename_button.invoke()
                    rename_form = overlay.rename_dialog
                    rename_form.window.withdraw()
                    rename_form.name.set("重新命名的新聊天")
                    rename_form.submit_button.invoke()
                    deadline = time.monotonic() + 10
                    while rename_form.window.winfo_exists() and time.monotonic() < deadline:
                        root.update()
                        time.sleep(.01)
                    assert not rename_form.window.winfo_exists(), rename_form.status.cget("text")
                    assert overlay.chat_view.chat.title == "重新命名的新聊天"
                    assert overlay.pinned_chats[new_id]["title"] == "重新命名的新聊天"
                    reloaded = Store(home)
                    reloaded.snapshot()
                    assert reloaded.meta[new_id].title == "重新命名的新聊天"
                    assert len(requests) == 3
                    print("PASS: custom new-chat name, Rename/Save buttons, pinned title and durable reload")
                finally:
                    overlay.chat_view.session.close()
                    for job in root.tk.call("after", "info"):
                        root.after_cancel(job)
                    root.destroy()
            finally:
                command({"method": "quit"})
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                if proc.returncode:
                    print(proc.stderr.read()[:1500])
                proc.stdin.close()
                proc.stdout.close()
                proc.stderr.close()
    finally:
        model.shutdown()
        model.server_close()


if __name__ == "__main__":
    main()
