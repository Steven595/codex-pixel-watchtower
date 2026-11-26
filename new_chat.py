"""New conversation form in the same pixel palette."""

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from chat_backend import ChatError, chat_name, rename_chat

BG, BOARD, TEXT, DIM = "#1e211d", "#292f26", "#eef2df", "#aeb9a3"


class NewChatDialog:
    def __init__(self, host):
        self.host = host
        self.busy = False
        self.window = tk.Toplevel(host.root, bg=BG)
        self.window.title("新建 Codex 聊天")
        self.window.geometry("420x415")
        self.window.resizable(True, True)
        self.window.minsize(360, 340)
        self.window.attributes("-topmost", host.pinned)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        panel = tk.Frame(self.window, bg=BG)
        panel.pack(fill="both", expand=True, padx=14, pady=12)
        tk.Label(panel, text="新建聊天", bg=BG, fg=TEXT,
                 font=host.titlefont).pack(anchor="w", pady=(0, 9))
        tk.Label(panel, text="聊天名称（可选，最多 120 字符）", bg=BG,
                 fg=DIM, font=host.base).pack(anchor="w")
        self.name = tk.StringVar()
        self.name_entry = tk.Entry(panel, textvariable=self.name, bg=BOARD, fg=TEXT,
                                   insertbackground=TEXT, font=host.base)
        self.name_entry.pack(fill="x", pady=(4, 10))
        tk.Label(panel, text="工作目录", bg=BG, fg=DIM, font=host.base).pack(anchor="w")
        row = tk.Frame(panel, bg=BG)
        row.pack(fill="x", pady=(4, 10))
        initial = host.chat_view.chat.cwd if host.chat_view.chat else host.prefs.get("last_new_cwd", "")
        self.cwd = tk.StringVar(value=initial or str(Path.cwd()))
        self.path = tk.Entry(row, textvariable=self.cwd, bg=BOARD, fg=TEXT,
                             insertbackground=TEXT, font=host.base)
        self.path.pack(side="left", fill="x", expand=True)
        self.browse = host.button(row, "选择…", self.choose, base=host.small)
        self.browse.pack(side="right", padx=(6, 0))
        tk.Label(panel, text="第一条消息", bg=BG, fg=DIM, font=host.base).pack(anchor="w")
        self.message = tk.Text(panel, height=5, wrap="word", bg=BOARD, fg=TEXT,
                               insertbackground=TEXT, font=host.base, padx=7, pady=5)
        self.message.pack(fill="both", expand=True, pady=5)
        self.message.bind("<Control-Return>", lambda _: self.submit())
        self.status = tk.Label(panel, text="创建后直接在哨塔中查看回复", bg=BG,
                                fg="#e1cc97", font=host.small, wraplength=380, anchor="w")
        self.status.pack(fill="x", pady=(3, 5))
        self.submit_button = host.button(panel, "创建并发送", self.submit, bg="#345421")
        self.submit_button.pack(side="right")
        self.message.focus_set()
        self.window.bind("<Configure>", lambda event: self.status.configure(
            wraplength=max(100, event.width-30)) if event.widget is self.window else None)

    def choose(self):
        folder = filedialog.askdirectory(parent=self.window, title="选择新聊天的工作目录",
                                          initialdir=self.cwd.get() if Path(self.cwd.get()).is_dir() else None)
        if folder:
            self.cwd.set(folder)

    def submit(self):
        if self.busy:
            return "break"
        folder = Path(self.cwd.get()).expanduser()
        text = self.message.get("1.0", "end-1c").strip()
        try:
            name = chat_name(self.name.get()) if self.name.get().strip() else ""
        except ChatError as exc:
            self.status.configure(text=str(exc))
            return "break"
        if not folder.is_absolute() or not folder.is_dir():
            self.status.configure(text="请选择一个存在的本地工作目录。")
            return "break"
        if not text or len(text) > 48_000:
            self.status.configure(text="请输入第一条消息，最多 48,000 字符。")
            return "break"
        if self.host.chat_view.inflight:
            self.status.configure(text="请等当前一轮发送结束后再新建。")
            return "break"
        self.busy = True
        self.host.chat_view.inflight = "__new__"
        self.submit_button.configure(state="disabled")
        self.browse.configure(state="disabled")
        self.path.configure(state="disabled")
        self.name_entry.configure(state="disabled")
        self.message.configure(state="disabled")
        self.status.configure(text="正在创建聊天并发送…")
        threading.Thread(target=self.host.chat_view.session.create,
                         args=(str(folder.resolve()), text, name), daemon=True).start()
        return "break"

    def error(self, message):
        self.busy = False
        self.submit_button.configure(state="normal")
        self.browse.configure(state="normal")
        self.path.configure(state="normal")
        self.name_entry.configure(state="normal")
        self.message.configure(state="normal")
        self.status.configure(text=message)

    def close(self):
        if self.busy:
            return
        if self.message.get("1.0", "end-1c").strip() and not messagebox.askyesno(
                "取消新建", "放弃这条尚未发送的消息吗？", parent=self.window):
            return
        self.window.destroy()


class RenameChatDialog:
    def __init__(self, host, chat):
        self.host, self.chat, self.busy = host, chat, False
        self.window = tk.Toplevel(host.root, bg=BG)
        self.window.title("修改聊天名称")
        self.window.geometry("420x192")
        self.window.resizable(True, True)
        self.window.minsize(340, 180)
        self.window.attributes("-topmost", host.pinned)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        panel = tk.Frame(self.window, bg=BG)
        panel.pack(fill="both", expand=True, padx=14, pady=12)
        tk.Label(panel, text="修改聊天名称", bg=BG, fg=TEXT, font=host.titlefont).pack(anchor="w")
        self.name = tk.StringVar(value=chat.title)
        self.entry = tk.Entry(panel, textvariable=self.name, bg=BOARD, fg=TEXT,
                               insertbackground=TEXT, font=host.base)
        self.entry.pack(fill="x", pady=(12, 8))
        self.status = tk.Label(panel, text="最多 120 字符 · 同步到 Codex 会话", bg=BG,
                                fg="#e1cc97", font=host.small, anchor="w", wraplength=382)
        self.status.pack(fill="x")
        self.submit_button = host.button(panel, "保存名称", self.submit, bg="#345421")
        self.submit_button.pack(side="right", pady=10)
        self.entry.bind("<Return>", lambda _: self.submit())
        self.entry.select_range(0, "end")
        self.entry.focus_set()
        self.window.bind("<Configure>", lambda event: self.status.configure(
            wraplength=max(100, event.width-30)) if event.widget is self.window else None)

    def submit(self):
        if self.busy:
            return
        try:
            name = chat_name(self.name.get())
        except ChatError as exc:
            self.status.configure(text=str(exc))
            return
        self.busy = True
        self.entry.configure(state="disabled")
        self.submit_button.configure(state="disabled")
        self.status.configure(text="正在保存名称…")
        def save():
            try:
                updated = rename_chat(self.host.store.home, self.chat.id, name)
            except (ChatError, OSError) as exc:
                self.host.channel.put(("chat", ("rename_error", self.chat.id, str(exc))))
            else:
                self.host.channel.put(("chat", ("renamed", self.chat.id, updated)))
        threading.Thread(target=save, daemon=True).start()

    def error(self, message):
        self.busy = False
        self.entry.configure(state="normal")
        self.submit_button.configure(state="normal")
        self.status.configure(text=message)

    def close(self):
        if not self.busy:
            self.window.destroy()
