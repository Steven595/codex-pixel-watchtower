"""Tk conversation panel, rendered inside the Watchtower window."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox

from chat_backend import ChatSession, Message, merge_message, message_item
from token_usage import usage_label

BG, DARK, BOARD, LINE = "#1e211d", "#141a15", "#292f26", "#464e3e"
TEXT, DIM, GREEN, BLUE = "#eef2df", "#aeb9a3", "#a8e365", "#9ed6f1"


class ChatView:
    def __init__(self, host):
        self.host = host
        self.session = ChatSession(host.store.home, host.channel)
        self.chat = None
        self.thread_id = ""
        self.epoch = 0
        self.drafts, self.saved, self.streams, self.optimistic, self.notes = {}, {}, {}, {}, {}
        self.questions = {}
        self.blocking_questions = {}
        self.inflight = ""
        self.acknowledged = False
        self.finished_turn = False
        self.last_render = None
        self.request_window = None
        self.request_key = None
        self.build()

    def build(self):
        self.frame = tk.Frame(self.host.shell, bg=BG)
        bar = tk.Frame(self.frame, bg=BG)
        bar.pack(fill="x", padx=9, pady=(8, 5))
        self.host.button(bar, "‹ 列表", self.host.back_from_chat, base=self.host.small).pack(side="left")
        self.vscode = self.host.button(bar, "VS Code ↗", self.launch_editor, base=self.host.small)
        self.vscode.pack(side="right")
        self.rename_button = self.host.button(bar, "改名", self.rename, base=self.host.small)
        self.rename_button.pack(side="right", padx=3)
        self.avatar = tk.Label(bar, bg=BG)
        self.avatar.pack(side="left", padx=(6, 0))
        self.title = tk.Label(bar, text="", bg=BG, fg=TEXT, anchor="w", width=1, font=self.host.titlefont)
        self.title.pack(side="left", padx=8, fill="x", expand=True)
        self.tokens = tk.Label(self.frame, text="", bg=BG, fg="#c2d8a0",
                                anchor="w", font=self.host.small)
        self.tokens.pack(fill="x", padx=10, pady=(0, 4))

        log = tk.Frame(self.frame, bg=DARK, highlightthickness=1, highlightbackground=LINE)
        log.pack(fill="both", expand=True, padx=9, pady=(0, 5))
        self.scroll = tk.Canvas(log, width=9, height=1, bg="#222820", highlightthickness=0, bd=0)
        self.scroll.pack(side="right", fill="y")
        self.thumb = self.scroll.create_rectangle(1, 0, 8, 0, fill="#6f8554", outline="#849b65")
        self.log = tk.Text(log, font=self.host.chat_fonts.body, wrap="word", padx=10, pady=6, bg=DARK, fg=TEXT,
                           selectbackground="#466737", relief="flat", width=1, height=1, bd=0,
                           state="disabled", yscrollcommand=self.scroll_set)
        self.log.pack(fill="both", expand=True, side="left")
        self.scroll.bind("<Configure>", lambda _: self.scroll_set(*self.log.yview()))
        self.scroll.bind("<Button-1>", self.scroll_to)
        self.scroll.bind("<B1-Motion>", self.scroll_to)
        self.log.tag_configure("user", foreground=GREEN, font=self.host.chat_fonts.heading, spacing1=7, spacing3=3)
        self.log.tag_configure("assistant", foreground=BLUE, font=self.host.chat_fonts.heading, spacing1=7, spacing3=3)
        self.log.tag_configure("stream", foreground="#d9edd3")
        self.log.tag_configure("muted", foreground=DIM)

        self.status = tk.Label(self.frame, text="", bg=BG, fg="#e1cc97", anchor="w", justify="left",
                               wraplength=391, font=self.host.small)
        self.status.pack(fill="x", padx=10, pady=(0, 4))
        composer = tk.Frame(self.frame, bg=BOARD, highlightthickness=1, highlightbackground=LINE)
        composer.pack(fill="x", padx=9)
        self.input = tk.Text(composer, font=self.host.chat_fonts.body, bg=BOARD, fg=TEXT, selectbackground="#466737",
                             insertbackground=TEXT, wrap="word", padx=8, pady=5, relief="flat",
                             undo=True, height=3, bd=0)
        self.input.pack(fill="x")
        self.input.bind("<Control-Return>", self.send_key)
        self.host.chat_fonts.bind(self.log)
        self.host.chat_fonts.bind(self.input)
        bottom = tk.Frame(self.frame, bg=BG)
        bottom.pack(fill="x", padx=9, pady=(5, 7))
        self.copy = self.host.button(bottom, "复制草稿", self.copy_draft, base=self.host.small)
        self.copy.pack(side="left")
        self.action = self.host.button(bottom, "回答问题", self.show_question, base=self.host.small)
        self.send_button = self.host.button(bottom, "发送", self.send, fg="#ebfad8", bg="#345421")
        self.send_button.pack(side="right")
        self.stop_button = self.host.button(bottom, "停止", self.stop, base=self.host.small, fg="#ffb9aa")
        self.hint = tk.Label(bottom, bg=BG, fg=DIM, text="Ctrl + Enter", font=self.host.small)
        self.hint.pack(side="right", padx=7)
        self.frame.bind("<Configure>", lambda event: self.update_layout(event.width))

    def update_layout(self, width=None):
        width = width or self.frame.winfo_width()
        if width <= 1:
            width = self.host.width-8
        self.status.configure(wraplength=max(100, width-22))
        if self.chat:
            self.title.configure(text=self.host.fit(self.chat.title, max(30, width-242), self.host.measure))
        self.tokens.configure(wraplength=max(100, width-22))

    def update_usage(self):
        self.tokens.configure(text=usage_label(self.chat.usage) if self.chat else "")

    def open(self, chat):
        self.store_draft()
        self.chat, self.thread_id = chat, chat.id
        self.epoch += 1
        self.last_render = None
        self.input.delete("1.0", "end")
        self.input.insert("1.0", self.drafts.get(chat.id, ""))
        self.input.edit_reset()
        self.frame.pack(fill="both", expand=True)
        self.update_layout()
        self.update_usage()
        self.redraw(force_end=True)
        self.host.paint_avatars()
        self.input.focus_set()

    def leave(self):
        self.store_draft()
        self.frame.pack_forget()
        self.chat, self.thread_id = None, ""
        self.epoch += 1

    def rename(self):
        if self.chat:
            self.host.rename_chat(self.chat)

    def store_draft(self):
        if self.thread_id:
            value = self.input.get("1.0", "end-1c")
            if value:
                self.drafts[self.thread_id] = value
            else:
                self.drafts.pop(self.thread_id, None)

    def update_history(self, thread_id, epoch, messages):
        if epoch != self.epoch or thread_id != self.thread_id:
            return
        self.saved[thread_id] = messages
        ids = {item.id for item in messages}
        recovered = {(item.role, item.text) for item in messages if item.id.startswith("legacy:")}
        pending = self.optimistic.get(thread_id, [])
        self.optimistic[thread_id] = [item for item in pending if item.id not in ids and
                                      (item.role, item.text) not in recovered]
        self.redraw()

    def scroll_set(self, first, last):
        first, last = float(first), float(last)
        height = max(1, self.scroll.winfo_height())
        thumb = min(height, max(14, (last-first) * height))
        top = first * (height-thumb) / max(0.001, 1 - (last-first))
        self.scroll.coords(self.thumb, 1, top, 8, top+thumb)
        self.scroll.itemconfigure(self.thumb, state="normal" if last-first < 1 else "hidden")

    def scroll_to(self, event):
        first, last = self.log.yview()
        span = last-first
        height = max(1, self.scroll.winfo_height())
        thumb = min(height, max(14, span * height))
        offset = max(0, min(1, (event.y-thumb/2) / max(1, height-thumb)))
        self.log.yview_moveto(offset * (1-span))

    def set_note(self, text, thread_id=None):
        self.notes[thread_id or self.thread_id] = text
        self.update_controls()

    def update_controls(self):
        if not self.thread_id:
            return
        tid = self.thread_id
        has_question = bool(self.questions.get(tid))
        note = self.notes.get(tid) or "文字消息 · 保留此会话原有的上下文"
        self.status.configure(text=note)
        self.send_button.configure(state="disabled" if self.inflight else "normal")
        stopping = self.inflight == tid and self.acknowledged
        if stopping and not self.stop_button.winfo_manager():
            self.stop_button.pack(side="right", padx=4)
        elif not stopping:
            self.stop_button.pack_forget()
        if has_question and not self.action.winfo_manager():
            self.action.pack(side="left", padx=4)
        elif not has_question:
            self.action.pack_forget()

    def redraw(self, force_end=False):
        if not self.thread_id:
            return
        tid = self.thread_id
        saved = self.saved.get(tid)
        ordered = list(saved or ())
        for item in self.optimistic.get(tid, ()):
            if item.id.startswith("pending:") and any(x.role == item.role and x.text == item.text for x in ordered[-5:]):
                continue
            merge_message(ordered, item)
        streaming = self.streams.get(tid, {})
        signature = (tid, saved is not None, tuple(ordered), tuple(streaming.items()))
        if self.last_render != signature:
            self.last_render = signature
            first, last = self.log.yview()
            stay = force_end or last >= .975
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            if not ordered and not streaming:
                note = "还没有可显示的文字消息。" if saved is not None else "正在读取本地消息…"
                self.log.insert("end", note + "\n", "muted")
            for item in ordered:
                self.log.insert("end", ("你" if item.role == "user" else "Codex") + "\n", item.role)
                self.log.insert("end", item.text + "\n\n")
            for item_id, text in streaming.items():
                if text and not any(x.id == item_id for x in ordered):
                    self.log.insert("end", "Codex · 正在输出\n", "assistant")
                    self.log.insert("end", text + "\n", "stream")
            self.log.configure(state="disabled")
            if stay:
                self.log.see("end")
            else:
                self.log.yview_moveto(first)
        self.update_controls()

    def send_key(self, _):
        self.send()
        return "break"

    def send(self):
        tid = self.thread_id
        groups = getattr(self.host, "project_groups", None)
        if groups and groups.active and any(m["id"] == tid for gid in groups.active for m in groups.store.groups[gid]["members"]):
            self.set_note("这条会话正在参加项目组协作，请在群聊发消息或先停止协作。")
            return
        if self.questions.get(tid):
            self.show_question()
            self.set_note("请在问题窗口提交答案；这会回复当前问题，不新建任务。")
            return
        if not tid or self.inflight:
            return
        text = self.input.get("1.0", "end-1c").strip()
        if not text:
            self.input.focus_set()
            return
        if len(text) > 48_000:
            self.set_note("消息超过 48,000 字符，请缩短再发。")
            return
        self.drafts[tid] = text
        self.inflight = tid
        self.acknowledged = False
        self.finished_turn = False
        self.set_note("正在连接 Codex…")
        context = {"source": self.chat.source, "cwd": self.chat.cwd, "title": self.chat.title}
        threading.Thread(target=self.session.send, args=(tid, text, context), daemon=True).start()

    def handle(self, kind, tid, *args):
        if kind == "sent":
            (text,) = args
            self.acknowledged = self.inflight == tid and not self.finished_turn
            rows = self.optimistic.setdefault(tid, [])
            if not any(item.role == "user" and item.text == text for item in rows[-3:]):
                rows.insert(0, Message("pending:" + str(id(text)), "user", text))
            if self.drafts.get(tid, "").strip() == text:
                self.drafts.pop(tid, None)
            if tid == self.thread_id and self.input.get("1.0", "end-1c").strip() == text:
                self.input.delete("1.0", "end")
            if self.acknowledged:
                self.set_note("本轮已发送 · 等待 Codex", tid)
        elif kind == "relay_started":
            self.inflight = tid
            self.acknowledged = False
            self.set_note("正在通过原 Codex 连接发送…", tid)
        elif kind == "relayed_sent":
            (text,) = args
            if not any(item.role == "user" and item.text == text
                       for item in self.optimistic.setdefault(tid, [])[-3:]):
                self.optimistic[tid].append(Message("pending:relay:" + str(id(text)), "user", text))
            if self.drafts.get(tid, "").strip() == text:
                self.drafts.pop(tid, None)
            if tid == self.thread_id and self.input.get("1.0", "end-1c").strip() == text:
                self.input.delete("1.0", "end")
            self.set_note("已发送到原会话 · 等待 Codex 回复", tid)
        elif kind == "relay_error":
            msg, *flags = args
            self.set_note(msg, tid)
            if "unconfirmed" in flags:
                self.notes[tid] = msg + " 请先检查聊天记录；不要重复发送。"
        elif kind == "relay_notice":
            self.set_note(args[0], tid)
        elif kind == "send_error":
            if self.inflight == tid:
                self.inflight = ""
            msg, *flags = args
            if "busy" in flags:
                msg = "此会话被另一客户端占用。可复制草稿，再用 VS Code 打开。"
            self.set_note(msg, tid)
        elif kind == "event":
            method, data = args
            if method == "item/agentMessage/delta":
                item = str(data.get("itemId") or "live")
                target = self.streams.setdefault(tid, {})
                target[item] = (target.get(item, "") + str(data.get("delta", "")))[:48_000]
                if tid == self.thread_id:
                    self.host.after_chat_delta()
                return
            if method == "item/completed":
                item = data.get("item") or {}
                if message := message_item(item):
                    self.streams.get(tid, {}).pop(message.id, None)
                    rows = self.optimistic.setdefault(tid, [])
                    if message.role == "user":
                        rows[:] = [row for row in rows if not (row.id.startswith("pending:") and row.text == message.text)]
                    merge_message(rows, message)
            if method == "turn/completed":
                self.close_request(tid)
                self.finished_turn = True
                self.acknowledged = False
                self.questions.pop(tid, None)
                self.blocking_questions.pop(tid, None)
                status = data.get("turn", {}).get("status")
                label = {"completed": "本轮结束", "interrupted": "本轮已停止", "failed": "本轮失败"}.get(status, "本轮已结束")
                error = (data.get("turn", {}).get("error") or {}).get("message") or ""
                self.set_note(label + (f" · {error[:160]}" if error else ""), tid)
                self.host.refresh(force=False)
            if method == "serverRequest/resolved":
                self.questions.get(tid, {}).pop(data.get("requestId"), None)
                self.blocking_questions.get(tid, set()).discard(data.get("requestId"))
                self.close_request(tid, data.get("requestId"))
            if method == "error":
                error = (data.get("error") or {}).get("message", "")
                if error:
                    self.set_note(str(error)[:180], tid)
        elif kind == "input_request":
            request_id, questions, *blocking = args
            pending = self.blocking_questions.setdefault(tid, set())
            if not blocking or blocking[0]:
                pending.add(request_id)
            else:
                pending.discard(request_id)
            self.questions.setdefault(tid, {})[request_id] = questions
            self.set_note("Codex 在等你回答问题。", tid)
        elif kind == "input_sent":
            request_id = args[0]
            self.questions.get(tid, {}).pop(request_id, None)
            self.blocking_questions.get(tid, set()).discard(request_id)
            self.close_request(tid, request_id)
            self.set_note("答案已发回当前问题 · 等待 Codex 继续", tid)
        elif kind == "input_error":
            request_id, message = args
            self.close_request(tid, request_id)
            self.set_note(message, tid)
        elif kind == "disconnected":
            self.close_request(tid)
            self.questions.pop(tid, None)
            self.blocking_questions.pop(tid, None)
            self.set_note("与 Codex 的连接断开。请查看已写入的记录。", tid)
        elif kind == "released":
            if self.inflight == tid:
                self.inflight = ""
            self.acknowledged = False
            self.host.refresh(force=False)
        elif kind == "notice":
            self.set_note(args[0], tid)
        if tid == self.thread_id:
            self.redraw()
        if kind in ("input_request", "input_sent", "input_error", "disconnected", "released") or (
                kind == "event" and args[0] in ("turn/completed", "serverRequest/resolved")):
            self.host.render()

    def close_request(self, tid, request_id=None):
        if self.request_key and self.request_key[0] == tid and (
                request_id is None or self.request_key[1] == request_id):
            if self.request_window and self.request_window.winfo_exists():
                self.request_window.destroy()
            self.request_window = None
            self.request_key = None

    def show_question(self):
        tid = self.thread_id
        requests = self.questions.get(tid, {})
        if not requests:
            return
        if self.request_window and self.request_window.winfo_exists():
            if self.request_key and self.request_key[0] == tid:
                self.request_window.lift()
                return
            self.request_window.destroy()
        request_id, questions = next(iter(requests.items()))
        self.request_key = (tid, request_id)
        dialog = self.request_window = tk.Toplevel(self.host.root, bg=BG)
        dialog.title("Codex 的问题")
        dialog.attributes("-topmost", self.host.pinned)
        dialog.geometry("405x370")
        scroll = tk.Scrollbar(dialog)
        scroll.pack(side="right", fill="y")
        canvas = tk.Canvas(dialog, bg=BG, highlightthickness=0, yscrollcommand=scroll.set)
        canvas.pack(fill="both", expand=True)
        scroll.configure(command=canvas.yview)
        panel = tk.Frame(canvas, bg=BG)
        window = canvas.create_window(0, 0, anchor="nw", window=panel)
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        panel.bind("<Configure>", lambda _: canvas.configure(scrollregion=canvas.bbox("all")))
        fields = {}
        for question in questions:
            if not isinstance(question, dict) or not (qid := question.get("id")):
                continue
            tk.Label(panel, text=question.get("question") or question.get("header") or "",
                     bg=BG, fg=TEXT, wraplength=342, justify="left", font=self.host.base
                     ).pack(anchor="w", padx=10, pady=(10, 3))
            value = tk.StringVar(dialog)
            fields[qid] = value
            for option in question.get("options") or []:
                label = option.get("label")
                if label:
                    tk.Radiobutton(panel, text=label, value=label, variable=value, bg=BG, fg=TEXT,
                                   selectcolor=BOARD, activebackground=BOARD, activeforeground=TEXT,
                                   font=self.host.base).pack(anchor="w", padx=16)
            if not question.get("options") or question.get("isOther"):
                tk.Entry(panel, textvariable=value, bg=BOARD, fg=TEXT, insertbackground=TEXT,
                         show="*" if question.get("isSecret") else "").pack(fill="x", padx=12, pady=3)

        def answer(skip=False):
            if request_id not in self.questions.get(tid, {}):
                dialog.destroy()
                return
            values = {key: {"answers": [var.get()]} for key, var in fields.items() if var.get().strip()}
            if not skip and len(values) != len(fields):
                self.set_note("请回答窗口中的每一个问题后再提交。", tid)
                return
            self.set_note("正在提交答案…", tid)
            submit.configure(state="disabled")
            skip_button.configure(state="disabled")
            threading.Thread(target=self.session.answer_input,
                             args=(tid, request_id, {} if skip else values), daemon=True).start()

        buttons = tk.Frame(panel, bg=BG)
        buttons.pack(fill="x", padx=12, pady=10)
        submit = self.host.button(buttons, "提交", answer)
        submit.pack(side="right")
        skip_button = self.host.button(buttons, "跳过", lambda: answer(True))
        skip_button.pack(side="left")

    def stop(self):
        if self.inflight == self.thread_id and self.acknowledged:
            self.set_note("正在请求停止本轮…")
            threading.Thread(target=self.session.stop, args=(self.thread_id,), daemon=True).start()

    def launch_editor(self):
        if self.chat:
            self.host.launch_chat(self.chat)

    def copy_draft(self):
        text = self.input.get("1.0", "end-1c")
        if text.strip():
            self.host.root.clipboard_clear()
            self.host.root.clipboard_append(text)
            self.set_note("草稿已复制，可以粘贴到 VS Code。")

    def allow_close(self):
        return not self.inflight or messagebox.askyesno(
            "关闭哨塔", "从哨塔发出的任务尚未结束。关闭可能中断本轮，确定关闭吗？", parent=self.host.root)
