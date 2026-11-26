"""Codex Pixel Watchtower, a local Windows desktop overlay."""

from __future__ import annotations

import argparse
import json
import os
import queue
import random
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from dataclasses import replace
from tkinter import font

from chat_backend import Transcript
from chat_view import ChatView
from group_view import ProjectGroups
from editor import EditorError, open_chat
from monitor import Chat, Snapshot, Store, default_home, filter_chats
from new_chat import NewChatDialog, RenameChatDialog
from window_resize import ResizeBorders
from token_usage import TokenTracker, usage_label, SAMPLE_SECONDS
from avatars import AvatarImages
from office_view import OfficeView
from chat_fonts import ChatFonts

W, H, ROW = 420, 550, 92
MIN_W, MIN_H = 380, 360
BG, DARK, BOARD = "#1e211d", "#111511", "#292f26"
STONE, LINE, TEXT, DIM = "#343c31", "#464e3e", "#eef2df", "#aeb9a3"
GREEN, GRASS = "#8ed14f", "#345421"
STATES = {
    "running": ("运行中", "#a8e365", "#284122"),
    "done": ("本轮已结束", "#9ed6f1", "#203744"),
    "interrupted": ("已中断", "#f1b381", "#483227"),
    "failed": ("本轮失败", "#ffa197", "#4c2926"),
    "uncertain": ("状态待确认", "#ffdf87", "#48391d"),
    "unknown": ("暂无状态", "#c3cbbd", "#3a4037"),
    "input": ("等待回复", "#ffdf87", "#48391d"),
    "approval": ("等待审批", "#ffdf87", "#48391d"),
    "paused": ("目标暂停", "#e3b5eb", "#422e47"),
    "blocked": ("目标受阻", "#f7b094", "#483227"),
}
MODES = ("1 小时", "3 小时", "6 小时", "近 3 天", "最新 N 条")
PREFS = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CodexPixelWatchtower" / "settings.json"
POLL_MS = 1800
TOKEN_POLL_MS = int(SAMPLE_SECONDS * 1000)


def init_dpi():
    if os.name == "nt":
        import ctypes
        # Keep canvas coordinates in real pixels instead of letting Windows blur the textures.
        ctypes.windll.user32.SetProcessDPIAware()


def load_prefs():
    try:
        data = json.loads(PREFS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def age_text(updated: float, now: float) -> str:
    age = max(0, int(now - updated))
    if not updated:
        return "时间未知"
    if age < 60:
        return "刚刚"
    if age < 3600:
        return f"{age // 60} 分钟前"
    if age < 86400:
        return f"{age // 3600} 小时前"
    return f"{age // 86400} 天前"


def count_value(value) -> int:
    try:
        return max(1, min(200, int(value)))
    except (ValueError, TypeError):
        return 10


class Watchtower:
    def __init__(self, root: tk.Tk, store: Store, *, save=True):
        self.root, self.store, self.save = root, store, save
        self.root.tk.call("tk", "scaling", 4 / 3)
        self.prefs = load_prefs() if save else {}
        self.minimum_size = (MIN_W, MIN_H)
        self.width = self.saved_dimension("width", W, MIN_W, self.root.winfo_screenwidth())
        self.height = self.saved_dimension("height", H, MIN_H, self.root.winfo_screenheight())
        self.size_save_job = None
        self.mode = self.prefs.get("mode") if self.prefs.get("mode") in MODES else MODES[0]
        self.limit = count_value(self.prefs.get("limit", 10))
        self.pinned, self.collapsed = bool(self.prefs.get("pinned", True)), False
        self.blocked_chats = self.clean_blocked(self.prefs.get("blocked_chats", {}))
        self.pinned_chats = self.clean_blocked(self.prefs.get("pinned_chats", {}))
        self.pinned_chats = {tid: item for tid, item in self.pinned_chats.items()
                             if tid not in self.blocked_chats}
        self.show_blocked = False
        self.snapshot = Snapshot(())
        self.channel: queue.SimpleQueue = queue.SimpleQueue()
        self.transcript = Transcript(store.home)
        self.usage_tracker = TokenTracker(store.home)
        self.token_samples = None
        self.token_polling = False
        self.chat_delta_job = None
        self.polling = self.opening = False
        self.last_poll = -100.0
        self.notice = ""
        self.notice_until = 0.0
        self.render_key = None
        self.selected = -1
        self.group_selection = set()
        self.visible = ()
        self.drag = None
        self.new_chat_dialog = None
        self.rename_dialog = None
        self.avatars = AvatarImages(root, PREFS.parent if save else None, store.home)
        self.avatar_items = []
        self.avatar_job = None
        self.root.title("Codex 像素哨塔")
        icon = Path(__file__).resolve().parent / "assets" / "watchtower.ico"
        if os.name == "nt" and icon.is_file():
            self.root.iconbitmap(default=str(icon))
        self.root.configure(bg=DARK)
        self.root.overrideredirect(True)
        self.root.resizable(True, True)
        self.root.attributes("-topmost", self.pinned)
        self.base = ("Microsoft YaHei UI", 9)
        self.small = ("Microsoft YaHei UI", 8)
        self.titlefont = ("Microsoft YaHei UI", 10, "bold")
        self.mono = ("Consolas", 9, "bold")
        self.chat_fonts = ChatFonts(self)
        self.sidebar_open = False
        self.measure = font.Font(root=root, font=self.titlefont)
        self.small_measure = font.Font(root=root, font=self.small)
        x, y = self.position()
        self.set_geometry(x, y)
        self.build()
        self.chat_view = ChatView(self)
        self.project_groups = ProjectGroups(self, PREFS.parent if save else None)
        self.office_view = OfficeView(self)
        self.resize_borders = ResizeBorders(self)
        self.root.bind("<Configure>", self.window_configured)
        self.root.bind("<Alt-F4>", lambda _: self.close())
        self.root.bind("<Escape>", lambda _: self.escape())
        self.root.bind("<Control-r>", lambda _: self.refresh(force=True))
        self.root.bind("<Control-n>", lambda _: self.new_chat())
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind_all("<MouseWheel>", self.wheel)
        self.root.bind("<Destroy>", self.stop_avatar_animation, add="+")
        self.avatar_job = self.root.after(self.avatars.duration, self.animate_avatars)
        self.root.after(30, self.drain)
        self.root.after(0, self.sample_tokens)
        self.refresh()

    def saved_dimension(self, key, default, minimum, screen):
        value = self.prefs.get(key, default)
        return min(max(minimum, value if isinstance(value, int) else default), max(minimum, screen))

    def position(self):
        x, y = self.prefs.get("x"), self.prefs.get("y")
        if not isinstance(x, int) or not isinstance(y, int):
            return max(10, self.root.winfo_screenwidth() - self.width - 28), 42
        if os.name == "nt":
            from ctypes import wintypes
            import ctypes
            user = ctypes.windll.user32
            user.MonitorFromPoint.argtypes = (wintypes.POINT, wintypes.DWORD)
            user.MonitorFromPoint.restype = wintypes.HANDLE
            if user.MonitorFromPoint(wintypes.POINT(x + self.width // 2, y + 35), 0):
                return x, y
        elif 0 <= x < self.root.winfo_screenwidth() - 80 and 0 <= y < self.root.winfo_screenheight() - 40:
            return x, y
        return max(10, self.root.winfo_screenwidth() - self.width - 28), 42

    def set_geometry(self, x, y):
        # Tk interprets negative offsets from the right/bottom unless prefixed with '+'.
        self.root.geometry(f"{self.width}x{92 if self.collapsed else self.height}+{x}+{y}")

    def window_configured(self, event):
        if event.widget is not self.root or self.collapsed:
            return
        if (event.width, event.height) == (self.width, self.height):
            return
        self.width, self.height = max(self.minimum_size[0], event.width), max(self.minimum_size[1], event.height)
        if event.width < self.minimum_size[0] or event.height < self.minimum_size[1]:
            self.set_geometry(self.root.winfo_x(), self.root.winfo_y())
        if self.size_save_job:
            self.root.after_cancel(self.size_save_job)
        self.size_save_job = self.root.after(350, self.save_size)

    def save_size(self):
        self.size_save_job = None
        self.remember()

    def remember(self):
        if not self.save:
            return
        try:
            PREFS.parent.mkdir(parents=True, exist_ok=True)
            tmp = PREFS.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps({
                "x": self.root.winfo_x(), "y": self.root.winfo_y(),
                "width": max(MIN_W, self.shell.winfo_width()+4) if self.sidebar_open else self.width,
                "height": self.height,
                "mode": self.mode, "limit": self.limit, "pinned": self.pinned,
                "blocked_chats": self.blocked_chats,
                "pinned_chats": self.pinned_chats,
                "last_new_cwd": self.prefs.get("last_new_cwd", ""),
                "chat_font_size": self.chat_fonts.size,
            }, ensure_ascii=False), encoding="utf-8")
            tmp.replace(PREFS)
        except OSError:
            pass

    @staticmethod
    def clean_blocked(value):
        if not isinstance(value, dict):
            return {}
        result = {}
        for thread_id, item in value.items():
            if not isinstance(thread_id, str) or not isinstance(item, dict):
                continue
            result[thread_id] = {
                "title": str(item.get("title") or "未命名聊天")[:500],
                "cwd": str(item.get("cwd") or "")[:4096],
                "source": str(item.get("source") or "本地")[:80],
                "updated": max(0.0, float(item.get("updated") or 0))
                if isinstance(item.get("updated", 0), (float, int)) else 0.0,
            }
        return result

    def button(self, parent, text, command, *, base=None, fg=TEXT, bg=STONE):
        return tk.Button(parent, text=text, command=command, font=base or self.base,
                         fg=fg, bg=bg, activeforeground=TEXT, activebackground=GRASS,
                         bd=2, relief="raised", padx=6, pady=1, cursor="hand2",
                         highlightthickness=0, takefocus=True)

    def build(self):
        self.workspace = tk.PanedWindow(self.root, orient="horizontal", bg=DARK, bd=0,
                                        sashwidth=7, sashrelief="raised", opaqueresize=True)
        self.workspace.pack(fill="both", expand=True, padx=2, pady=2)
        self.shell = tk.Frame(self.workspace, bg=BG, highlightbackground="#4c573d",
                              highlightthickness=2, bd=0)
        self.workspace.add(self.shell, minsize=MIN_W-4, stretch="always")
        self.header = tk.Canvas(self.shell, bd=0, highlightthickness=0,
                                bg="#242c21", height=81, cursor="fleur")
        self.header.pack(fill="x")
        self.paint_header()
        for event, fn in (("<ButtonPress-1>", self.start_drag), ("<B1-Motion>", self.move_drag),
                          ("<ButtonRelease-1>", self.end_drag)):
            self.header.bind(event, fn)
        self.pin_button = self.button(self.header, "置顶", self.toggle_pin, base=self.small)
        self.fold_button = self.button(self.header, "−", self.toggle_collapse, base=self.mono)
        self.close_button = self.button(self.header, "×", self.close, base=self.mono,
                                        fg="#f0aaa0", bg="#472e27")
        self.header_controls = (
            self.header.create_window(294, 23, window=self.pin_button, width=47, height=26, anchor="nw"),
            self.header.create_window(346, 23, window=self.fold_button, width=27, height=26, anchor="nw"),
            self.header.create_window(378, 23, window=self.close_button, width=27, height=26, anchor="nw"))
        self.header.bind("<Configure>", lambda event: self.paint_header(event.width))
        self.pin_style()

        self.token_banner = tk.Frame(self.shell, bg="#242d20", height=34)
        self.token_banner.pack(fill="x")
        self.token_banner.pack_propagate(False)
        self.total_tokens = tk.Label(self.token_banner, text="全部 Token · 正在读取日志…",
                                      bg="#242d20", fg="#c8df9f", anchor="w", justify="left",
                                      width=1, wraplength=self.width-28, font=self.small)
        self.total_tokens.pack(fill="both", expand=True, padx=10)
        self.token_banner.bind("<Configure>", lambda event: self.total_tokens.configure(
            wraplength=max(100, event.width-20)))

        self.body = tk.Frame(self.shell, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.new_chat_button = self.button(self.body, "+ 新建聊天", self.new_chat, bg=GRASS)
        self.new_chat_button.pack(fill="x", padx=10, pady=(8, 0))
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(fill="x", padx=10, pady=(10, 3))
        self.filter_buttons = {}
        for i, mode in enumerate(MODES):
            b = self.button(bar, mode, lambda label=mode: self.set_mode(label), base=self.small)
            b.grid(row=0, column=i, sticky="ew", padx=(0, 4 if i < 4 else 0), ipady=3)
            bar.columnconfigure(i, weight=1)
            self.filter_buttons[mode] = b
        sub = tk.Frame(self.body, bg=BG, height=31)
        sub.pack(fill="x", padx=11, pady=(1, 4))
        sub.pack_propagate(False)
        self.summary = tk.Label(sub, bg=BG, fg=DIM, text="正在读取本地会话…", font=self.small)
        self.summary.pack(side="left")
        self.limit_text = tk.StringVar(value=str(self.limit))
        self.spinner = tk.Spinbox(sub, from_=1, to=200, textvariable=self.limit_text,
                                  width=4, font=self.mono, command=self.commit_limit, bg=BOARD,
                                  fg=TEXT, insertbackground=TEXT, buttonbackground=STONE,
                                  disabledbackground=BG, disabledforeground="#646f5c", relief="sunken",
                                  bd=2, justify="center", validate="key",
                                  validatecommand=(self.root.register(self.validate_limit), "%P"))
        self.spinner.pack(side="right", pady=3)
        tk.Label(sub, bg=BG, fg=DIM, text="上限", font=self.small).pack(side="right", padx=5)
        self.spinner.bind("<Return>", self.commit_limit)
        self.spinner.bind("<FocusOut>", self.commit_limit)

        footer = tk.Frame(self.body, bg="#29291e", height=32)
        footer.pack(side="bottom", fill="x")
        footer.pack_propagate(False)
        self.footer = tk.Label(footer, bg="#29291e", fg="#d0c6a6", text="点聊天行打开 VS Code · 右侧「聊天」在哨塔打开",
                               anchor="w", font=self.small)
        self.footer.pack(side="left", fill="x", expand=True, padx=(10, 2))
        tk.Button(footer, text="↻ 刷新", bg="#29291e", fg="#d0c6a6", activebackground=GRASS,
                  activeforeground=TEXT, relief="flat", bd=0, cursor="hand2", font=self.small,
                  command=lambda: self.refresh(force=True)).pack(side="right", padx=8)
        self.block_list_button = tk.Button(footer, text=f"屏蔽名单 {len(self.blocked_chats)}", bg="#29291e", fg="#d0c6a6",
                                           activebackground=GRASS, activeforeground=TEXT,
                                           relief="flat", bd=0, cursor="hand2", font=self.small,
                                           command=self.toggle_blocked_view)
        self.block_list_button.pack(side="right", padx=(0, 6))
        group_bar = tk.Frame(self.body, bg=BG)
        group_bar.pack(fill="x", padx=10, pady=(0, 5))
        self.button(group_bar, "+ 建立项目组", lambda: self.project_groups.create_dialog(), base=self.small,
                    fg=GREEN).pack(side="left")
        self.button(group_bar, "项目组 / 群聊", lambda: self.project_groups.open(),
                    base=self.small).pack(side="right")
        self.button(group_bar, "\u6a21\u62df\u529e\u516c\u5ba4", lambda: self.office_view.open(),
                    base=self.small, fg="#9ed6f1").pack(side="left", padx=5)
        inventory = tk.Frame(self.body, bg=DARK, highlightbackground=LINE, highlightthickness=1)
        inventory.pack(fill="both", expand=True, padx=10, pady=(0, 9))
        self.list = tk.Canvas(inventory, bg="#191f19", highlightthickness=0, bd=0, takefocus=True)
        self.scrollbar = tk.Canvas(inventory, bg="#222820", width=9, highlightthickness=0, bd=0)
        self.scrollbar.pack(side="right", fill="y")
        self.list.pack(fill="both", expand=True, side="left")
        self.scroll_thumb = self.scrollbar.create_rectangle(1, 0, 8, 0, fill="#6f8554",
                                                            outline="#849b65", state="hidden")
        self.scrollbar.bind("<ButtonPress-1>", self.scroll_to)
        self.scrollbar.bind("<B1-Motion>", self.scroll_to)
        self.scrollbar.bind("<Configure>", lambda _: self.scroll_set(*self.list.yview()))
        self.list.configure(yscrollcommand=self.scroll_set)
        self.list.bind("<Configure>", lambda _: self.render())
        self.list.bind("<Motion>", self.hover)
        self.list.bind("<Leave>", lambda _: self.highlight(-1))
        self.list.bind("<Button-1>", self.click)
        self.list.bind("<Up>", lambda _: self.step(-1))
        self.list.bind("<Down>", lambda _: self.step(1))
        self.list.bind("<Return>", lambda _: self.launch(self.selected))
        self.list.bind("<Control-Return>", lambda _: self.show_chat(self.selected))
        self.list.bind("<Delete>", lambda _: self.toggle_chat_block(self.selected))
        self.list.bind("<Control-p>", lambda _: self.toggle_chat_pin(self.selected))
        self.list.bind("<Button-3>", self.context_menu)
        self.hovered = -1
        self.filter_style()

    def paint_header(self, width=None):
        c = self.header
        width = width or self.width-8
        count = c.itemcget(self.header_count, "text") if hasattr(self, "header_count") else ""
        c.delete("header_art")
        c.create_rectangle(0, 0, width, 11, fill="#486b31", outline="")
        c.create_rectangle(0, 0, width, 3, fill=GREEN, outline="")
        c.create_rectangle(0, 71, width, 82, fill="#382b20", outline="")
        c.create_rectangle(0, 71, width, 73, fill="#56412b", outline="")
        c.create_rectangle(0, 76, width, 82, fill="#242019", outline="")
        rng = random.Random(31)
        for x in range(2, width, 6):
            for y in (4, 8, 74, 78):
                if rng.random() < .53:
                    colors = ("#4c782b", "#659937", "#80b749") if y < 12 else ("#33281e", "#483627", "#5e4330")
                    c.create_rectangle(x, y, x+5, y+4, fill=rng.choice(colors), outline="")
        # A hand-drawn grass block, rendered at an integer pixel scale.
        pixels = (
            "....aaa.....", "..aabbbba...", ".abbabcbbba.", "abbbcbabbcca",
            "abbcbbabbbda", "aefggeehhgda", "aegeffgghhda", "aegggfghhgda",
            "aefgffhhhdda", ".aeffghddda.", "..aeehddaa..", "....aaaa....",
        )
        palette = dict(zip("abcdefgh", ("#111a13", "#88c44a", "#579a33", "#513421",
                                                "#a06b3f", "#82502f", "#bd8655", "#684427")))
        for y, row in enumerate(pixels):
            for x, color in enumerate(row):
                if color in palette:
                    c.create_rectangle(12+x*4, 16+y*4, 16+x*4, 20+y*4,
                                       fill=palette[color], outline="")
        title = self.fit("Codex 像素哨塔", width-197,
                         font.Font(root=self.root, family="Microsoft YaHei UI", size=15, weight="bold"))
        c.create_text(71, 32, anchor="w", text=title, fill="#0a110a",
                      font=("Microsoft YaHei UI", 15, "bold"))
        c.create_text(70, 30, anchor="w", text=title, fill="#f3f6e7",
                      font=("Microsoft YaHei UI", 15, "bold"))
        c.create_text(71, 55, anchor="w", text="CHAT WATCHTOWER", fill="#a3c786", font=self.mono)
        self.header_count = c.create_text(width-7, 58, anchor="e", text=count, fill="#a3c786", font=self.small)
        for item in c.find_all():
            if c.type(item) != "window":
                c.addtag_withtag("header_art", item)
        for item, offset in zip(getattr(self, "header_controls", ()), (118, 66, 34)):
            c.coords(item, width-offset, 23)

    def validate_limit(self, value):
        return value == "" or (len(value) <= 3 and value.isascii() and value.isdigit())

    def set_mode(self, mode):
        if self.mode == "最新 N 条":
            self.commit_limit()
        self.mode = mode
        self.selected = -1
        self.list.yview_moveto(0)
        self.filter_style()
        self.render()
        self.remember()

    def commit_limit(self, _event=None):
        value = count_value(self.limit_text.get() or self.limit)
        self.limit_text.set(str(value))
        if value != self.limit:
            self.limit = value
            self.selected = -1
            self.list.yview_moveto(0)
            self.render()
            self.remember()

    def toggle_blocked_view(self):
        self.show_blocked = not self.show_blocked
        self.selected = -1
        self.list.yview_moveto(0)
        self.block_list_button.configure(
            text="返回列表" if self.show_blocked
            else f"屏蔽名单 {len(self.blocked_chats)}"
        )
        self.filter_style()
        self.refresh_footer()
        self.render_key = None
        self.render()

    def toggle_chat_block(self, row):
        if not 0 <= row < len(self.visible):
            return
        self.set_chat_block(self.visible[row])

    def set_chat_block(self, chat):
        if chat.id in self.blocked_chats:
            self.blocked_chats.pop(chat.id, None)
            self.notice = "已恢复显示：" + chat.title
        else:
            self.pinned_chats.pop(chat.id, None)
            self.blocked_chats[chat.id] = {
                "title": chat.title, "cwd": chat.cwd,
                "source": chat.source, "updated": chat.updated,
            }
            self.notice = "已屏蔽：" + chat.title
        self.notice_until = time.monotonic() + 4
        self.remember()
        self.block_list_button.configure(
            text="返回列表" if self.show_blocked
            else f"屏蔽名单 {len(self.blocked_chats)}"
        )
        self.selected = -1
        self.render_key = None
        self.render()
        self.refresh_footer()

    def toggle_chat_pin(self, row):
        if 0 <= row < len(self.visible):
            self.set_chat_pin(self.visible[row])

    def set_chat_pin(self, chat):
        if chat.id in self.pinned_chats:
            self.pinned_chats.pop(chat.id)
            message = "已取消固定：" + chat.title
        else:
            self.blocked_chats.pop(chat.id, None)
            self.pinned_chats[chat.id] = {
                "title": chat.title, "cwd": chat.cwd,
                "source": chat.source, "updated": chat.updated,
            }
            message = "已固定到首页：" + chat.title
        self.remember()
        self.block_list_button.configure(text="返回列表" if self.show_blocked
                                         else f"屏蔽名单 {len(self.blocked_chats)}")
        self.selected = -1
        self.render_key = None
        self.list.yview_moveto(0)
        self.render()
        self.show_notice(message, 4)
        self.refresh()

    def context_menu(self, event):
        row = self.row_at(event)
        if not 0 <= row < len(self.visible):
            return "break"
        self.selected = row
        chat = self.visible[row]
        if chat.id not in self.group_selection:
            self.group_selection = {chat.id}
        self.render()
        self.highlight(row)
        action = "恢复显示此聊天" if chat.id in self.blocked_chats else "屏蔽此聊天"
        if getattr(self, "chat_menu", None):
            self.chat_menu.destroy()
        menu = tk.Menu(self.root, tearoff=False, bg=BOARD, fg=TEXT,
                       activebackground=GRASS, activeforeground=TEXT,
                       bd=2, relief="raised", font=self.base)
        self.chat_menu = menu
        selected_members = [dict(id=c.id, title=c.title, cwd=c.cwd, source=c.source)
                            for c in self.visible if c.id in self.group_selection]
        menu.add_command(label=f"添加项目组（已选 {len(selected_members)} 位）",
                         state="normal" if len(selected_members) >= 2 else "disabled",
                         command=lambda: self.project_groups.create_selected_dialog(selected_members))
        menu.add_separator()
        menu.add_command(label="修改聊天名称", command=lambda selected=chat: self.rename_chat(selected))
        menu.add_separator()
        pin_action = "取消首页固定" if chat.id in self.pinned_chats else "固定到首页"
        menu.add_command(label=pin_action, command=lambda selected=chat: self.set_chat_pin(selected))
        menu.add_separator()
        menu.add_command(label=action, command=lambda selected=chat: self.set_chat_block(selected))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def filter_style(self):
        for mode, button in self.filter_buttons.items():
            chosen = mode == self.mode
            button.configure(bg=GRASS if chosen else STONE, fg="#ebfad8" if chosen else TEXT,
                             relief="sunken" if chosen else "raised",
                             state="disabled" if self.show_blocked else "normal")
        self.spinner.configure(state="normal" if self.mode == "最新 N 条" and not self.show_blocked else "disabled")

    def pin_style(self):
        self.pin_button.configure(bg=GRASS if self.pinned else STONE,
                                  relief="sunken" if self.pinned else "raised")

    def toggle_pin(self):
        self.pinned = not self.pinned
        self.root.attributes("-topmost", self.pinned)
        self.pin_style()
        self.remember()

    def show_group_sidebar(self, panel):
        # Only one right sidebar at a time; hiding group chat preserves its run.
        groups=getattr(self,'project_groups',None)
        office=getattr(self,'office_view',None)
        if groups and groups.window is not None and groups.window is not panel:
            groups.hide()
        if office and office.window is not None and office.window is not panel:
            office.close()
        if self.collapsed:
            self.toggle_collapse()
        left_width = max(MIN_W-4, self.shell.winfo_width())
        self.sidebar_open = True
        self.minimum_size = (MIN_W+560+11, 550)
        self.workspace.paneconfigure(self.shell, width=left_width, stretch="never")
        self.workspace.add(panel, minsize=560, width=720, stretch="always")
        self.width = max(self.minimum_size[0], min(self.width+727, self.root.winfo_screenwidth()))
        self.height = max(550, self.height)
        x = min(self.root.winfo_x(), max(0, self.root.winfo_screenwidth()-self.width))
        self.set_geometry(x, self.root.winfo_y())
        self.root.deiconify()

    def hide_group_sidebar(self, panel):
        left_width = max(MIN_W, self.shell.winfo_width()+4)
        self.workspace.forget(panel)
        self.sidebar_open = False
        self.minimum_size = (MIN_W, MIN_H)
        self.workspace.paneconfigure(self.shell, stretch="always")
        self.width = left_width
        self.set_geometry(self.root.winfo_x(), self.root.winfo_y())

    def toggle_collapse(self):
        if not self.collapsed and self.sidebar_open:
            if self.office_view.window is not None:self.office_view.close()
            elif self.project_groups.window is not None:self.project_groups.hide()
        self.collapsed = not self.collapsed
        active = self.chat_view.frame if self.chat_view.thread_id else self.body
        if self.collapsed:
            active.pack_forget()
            self.token_banner.pack_forget()
        else:
            self.token_banner.pack(fill="x", after=self.header)
            active.pack(fill="both", expand=True)
        self.fold_button.configure(text="+" if self.collapsed else "−")
        self.set_geometry(self.root.winfo_x(), self.root.winfo_y())
        self.resize_borders.update()
        self.render()

    def start_drag(self, event):
        self.drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def move_drag(self, event):
        if self.drag:
            self.set_geometry(event.x_root - self.drag[0], event.y_root - self.drag[1])

    def end_drag(self, _):
        self.drag = None
        self.remember()

    def close(self):
        if not self.project_groups.allow_close() or not self.chat_view.allow_close():
            return
        self.remember()
        self.office_view.close()
        self.project_groups.close()
        self.chat_view.session.close()
        self.root.destroy()

    def escape(self):
        if not self.collapsed and self.chat_view.thread_id:
            self.back_from_chat()
        elif not self.collapsed and self.show_blocked:
            self.toggle_blocked_view()
        else:
            self.toggle_collapse()

    def show_chat(self, row):
        if not 0 <= row < len(self.visible):
            return
        self.body.pack_forget()
        self.chat_view.open(self.visible[row])
        self.refresh(force=True)

    def new_chat(self):
        if self.new_chat_dialog and self.new_chat_dialog.window.winfo_exists():
            self.new_chat_dialog.window.lift()
            return
        if self.chat_view.inflight:
            self.show_notice("请等当前一轮发送结束后再新建。", 4)
            return
        self.new_chat_dialog = NewChatDialog(self)

    def created_chat(self, tid, cwd, text):
        self.avatars.assignments.ensure([tid])
        if self.new_chat_dialog and self.new_chat_dialog.window.winfo_exists():
            self.new_chat_dialog.window.destroy()
        self.prefs["last_new_cwd"] = cwd
        self.remember()
        chat = Chat(tid, " ".join(text.split())[:120], cwd, "本地", time.time(), "running")
        self.snapshot = replace(self.snapshot,
                                chats=(chat,) + tuple(c for c in self.snapshot.chats if c.id != tid))
        self.body.pack_forget()
        self.chat_view.inflight = tid
        self.chat_view.acknowledged = False
        self.chat_view.finished_turn = False
        self.chat_view.drafts[tid] = text
        self.chat_view.saved[tid] = ()
        self.chat_view.open(chat)
        self.chat_view.set_note("聊天已创建 · 正在发送第一条消息")
        self.refresh()

    def rename_chat(self, chat):
        if self.rename_dialog and self.rename_dialog.window.winfo_exists():
            if self.rename_dialog.busy or self.rename_dialog.chat.id == chat.id:
                self.rename_dialog.window.lift()
                return
            self.rename_dialog.window.destroy()
        self.rename_dialog = RenameChatDialog(self, chat)

    def renamed_chat(self, tid, name):
        self.snapshot = replace(self.snapshot, chats=tuple(replace(c, title=name) if c.id == tid else c
                                                         for c in self.snapshot.chats))
        for saved in (self.pinned_chats, self.blocked_chats):
            if tid in saved:
                saved[tid]["title"] = name
        view = self.chat_view
        if view.chat and view.thread_id == tid:
            view.chat = replace(view.chat, title=name)
            view.update_layout()
        if self.rename_dialog and self.rename_dialog.window.winfo_exists() and self.rename_dialog.chat.id == tid:
            self.rename_dialog.window.destroy()
        self.remember()
        self.render_key = None
        self.render()
        self.show_notice("聊天名称已更新", 4)
        self.refresh()

    def back_from_chat(self):
        self.chat_view.leave()
        self.body.pack(fill="both", expand=True)
        self.render()

    def after_chat_delta(self):
        if self.chat_delta_job is not None:
            return

        def render():
            self.chat_delta_job = None
            self.chat_view.redraw()

        self.chat_delta_job = self.root.after(110, render)

    def refresh(self, force=False):
        if self.polling:
            return
        self.polling = True
        self.last_poll = time.monotonic()
        tid, epoch = self.chat_view.thread_id, self.chat_view.epoch
        excluded = frozenset(self.blocked_chats)
        pinned_chats = frozenset(self.pinned_chats)
        if force:
            self.show_notice("正在读取本地会话…", 2)

        def read():
            try:
                result = self.store.snapshot(excluded=excluded, pinned=pinned_chats, include_usage=False)
            except Exception as exc:
                self.channel.put(("error", f"读取失败 · {type(exc).__name__}"))
            else:
                if tid:
                    meta = self.store.meta.get(tid)
                    try:
                        messages = self.transcript.read(tid, meta.path if meta else None)
                    except (OSError, ValueError):
                        pass
                    else:
                        self.channel.put(("history", (tid, epoch, messages)))
                self.channel.put(("snapshot", result))

        threading.Thread(target=read, daemon=True).start()

    def sample_tokens(self):
        # Token sampling has its own 500 ms clock and worker, so history reads
        # and slower conversation-status updates cannot set its cadence.
        self.root.after(TOKEN_POLL_MS, self.sample_tokens)
        if self.token_polling:
            return
        self.token_polling = True
        def read_usage():
            try:
                result = self.usage_tracker.snapshot()
            except Exception:
                self.channel.put(("token_error", "Token 统计暂时无法读取"))
            else:
                self.channel.put(("token_usage", result))
        threading.Thread(target=read_usage, daemon=True).start()

    def apply_token_samples(self):
        usage = self.token_samples
        if usage is None:
            return
        self.snapshot = replace(self.snapshot,
                                chats=tuple(replace(chat, usage=usage.chats.get(chat.id))
                                            for chat in self.snapshot.chats),
                                total_usage=usage.total, token_warning=usage.warning)

    def drain(self):
        while True:
            try:
                kind, result = self.channel.get_nowait()
            except queue.Empty:
                break
            if kind == "snapshot":
                self.polling = False
                self.snapshot = result
                self.avatars.assignments.ensure(chat.id for chat in result.chats)
                self.apply_token_samples()
                self.update_token_labels()
                self.render()
            elif kind == "token_usage":
                self.token_polling = False
                self.token_samples = result
                self.apply_token_samples()
                self.update_token_labels()
                self.render()
            elif kind == "token_error":
                self.token_polling = False
                self.snapshot = replace(self.snapshot, token_warning=result)
            elif kind == "error":
                self.polling = False
                self.show_notice(result, 5)
            elif kind == "launch":
                self.opening = False
                self.show_notice(result, 7)
                if self.chat_view.thread_id:
                    self.chat_view.set_note(result)
            elif kind == "history":
                self.chat_view.update_history(*result)
            elif kind == "chat":
                if result[0] == "renamed":
                    self.renamed_chat(*result[1:])
                elif result[0] == "rename_error":
                    if self.rename_dialog and self.rename_dialog.window.winfo_exists() and (
                            self.rename_dialog.chat.id == result[1]):
                        self.rename_dialog.error(result[2])
                    self.show_notice(result[2], 5)
                elif result[0] == "created":
                    self.created_chat(*result[1:])
                elif result[0] == "new_error":
                    if self.chat_view.inflight == "__new__":
                        self.chat_view.inflight = ""
                    if self.new_chat_dialog and self.new_chat_dialog.window.winfo_exists():
                        self.new_chat_dialog.error(result[2])
                    self.show_notice(result[2], 5)
                else:
                    self.chat_view.handle(*result)
        self.project_groups.drain()
        if time.monotonic() - self.last_poll >= POLL_MS / 1000:
            self.refresh()
        if self.notice_until and self.notice_until < time.monotonic():
            self.notice_until = 0.0
            self.notice = ""
        self.refresh_footer()
        self.root.after(25, self.drain)

    def show_notice(self, message, seconds):
        self.notice, self.notice_until = message, time.monotonic() + seconds
        self.refresh_footer()

    def refresh_footer(self):
        hint = "点击「恢复」取消屏蔽" if self.show_blocked else "点左侧图钉固定首页 · 右键更多"
        message = (self.notice or self.snapshot.warning or self.snapshot.token_warning or
                   self.avatars.warning or self.avatars.assignments.warning or hint)
        if self.footer.cget("text") != message:
            self.footer.configure(text=message)

    def update_token_labels(self):
        text = ("全部 · " + usage_label(self.snapshot.total_usage) if self.snapshot.total_usage is not None
                else "全部 Token · 正在读取日志…")
        self.total_tokens.configure(text=text)
        view = self.chat_view
        if view.thread_id:
            current = next((chat for chat in self.snapshot.chats if chat.id == view.thread_id), None)
            if current:
                view.chat = replace(view.chat, usage=current.usage) if view.chat else current
            view.update_usage()

    @staticmethod
    def fit(text, width, measure):
        if measure.measure(text) <= width:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            m = (lo + hi + 1) // 2
            if measure.measure(text[:m] + "…") <= width:
                lo = m
            else:
                hi = m - 1
        return text[:lo] + "…"

    def render(self):
        c = self.list
        width = c.winfo_width()
        if width < 30:
            return
        now = time.time()
        current = {chat.id: chat for chat in self.snapshot.chats}
        if self.show_blocked:
            blocked_rows = []
            for thread_id, cached in self.blocked_chats.items():
                chat = current.get(thread_id)
                if chat is None:
                    chat = Chat(thread_id, cached["title"], cached["cwd"], cached["source"],
                                cached["updated"], "unknown")
                blocked_rows.append(chat)
            visible = tuple(sorted(blocked_rows, key=lambda chat: (-chat.updated, chat.id)))
        else:
            fixed = []
            for thread_id, cached in self.pinned_chats.items():
                chat = current.get(thread_id) or Chat(
                    thread_id, cached["title"], cached["cwd"], cached["source"],
                    cached["updated"], "unknown")
                fixed.append(chat)
            normal = filter_chats(tuple(chat for chat in self.snapshot.chats
                                       if chat.id not in self.blocked_chats and chat.id not in self.pinned_chats),
                                  self.mode, self.limit, now)
            visible = tuple(fixed) + normal
        self.group_selection.intersection_update(chat.id for chat in visible)
        running = sum(chat.state == "running" for chat in visible)
        waiting = sum(self.question_pending(chat) or chat.state in (
            "approval", "input", "paused", "blocked", "uncertain") for chat in visible)
        if self.show_blocked:
            self.summary.configure(text=f"{len(visible)} 条已屏蔽  ·  点击「恢复」显示")
        else:
            pin_count = len(self.pinned_chats)
            fixed_count = f" · {pin_count} 固定" if pin_count else ""
            self.summary.configure(text=(f"已选 {len(self.group_selection)} 位 · 右键添加项目组" if self.group_selection else
                                         f"{len(visible)} 条{fixed_count} · {running} 运行 · {waiting} 待处理"))
        self.header.itemconfigure(self.header_count, text="屏蔽名单" if self.show_blocked
                                  else f"{running} 运行中" if running else "本地监听")
        key = (self.show_blocked, frozenset(self.group_selection), tuple(self.pinned_chats), visible, width, c.winfo_height(),
               tuple(self.question_pending(chat) for chat in visible),
               tuple(age_text(chat.updated, now) for chat in visible))
        if key == self.render_key:
            return
        self.render_key = key
        old_id = self.visible[self.selected].id if 0 <= self.selected < len(self.visible) else None
        self.visible = visible
        self.selected = next((i for i, chat in enumerate(visible) if chat.id == old_id), -1)
        self.hovered = -1
        position = c.yview()[0]
        c.delete("all")
        self.avatar_items = []
        self.avatars.assignments.ensure(chat.id for chat in visible)
        if not visible:
            first_line = "屏蔽名单为空" if self.show_blocked else "这个范围没有活跃的聊天"
            second_line = "右键聊天行或点击「屏蔽」可以添加" if self.show_blocked else "试试近 3 天，或选择最新 N 条"
            c.create_text(width / 2, 66, text=first_line, fill=TEXT, font=self.titlefont)
            c.create_text(width / 2, 94, text=second_line, fill=DIM, font=self.base)
        for i, chat in enumerate(visible):
            y = i * ROW + 4
            label, color, tint = STATES[chat.state]
            c.create_rectangle(4, y, width-4, y+86, fill="#39482e" if chat.id in self.group_selection else BOARD,
                               outline=GREEN if chat.id in self.group_selection else LINE, tags=("bg"+str(i),))
            c.create_rectangle(5, y+1, 11, y+85, fill=color, outline="")
            avatar = c.create_image(12, y+22, anchor="nw", tags=("avatar", "avatar-"+chat.id))
            self.avatar_items.append((avatar, chat.id))
            is_pinned = chat.id in self.pinned_chats
            pin_color = "#f1d477" if is_pinned else "#96a58b"
            pin_background = "#51452b" if is_pinned else "#343e2e"
            c.create_rectangle(12, y+8, 32, y+29, fill=pin_background,
                               outline="#b79a48" if is_pinned else LINE, tags=("pin"+str(i),))
            # Integer pixels keep the thumbtack readable at desktop scale.
            c.create_rectangle(17, y+11, 27, y+13, fill=pin_color, outline="")
            c.create_rectangle(19, y+14, 25, y+19, fill=pin_color, outline="")
            c.create_rectangle(16, y+20, 28, y+21, fill=pin_color, outline="")
            c.create_line(22, y+22, 22, y+26, fill=pin_color, width=2)
            question = self.question_pending(chat)
            title_x = 107 if question else 84
            if question:
                badge = "question-alert-" + chat.id
                c.create_rectangle(84, y+8, 103, y+28, fill="#ba302b", outline="#ff8071",
                                   tags=(badge, "question-alert"))
                c.create_text(93, y+18, text="!", fill="#fff3df", font=("Consolas", 14, "bold"),
                              tags=(badge, "question-alert"))
            c.create_text(title_x, y+18, anchor="w", fill=TEXT, font=self.titlefont,
                          text=self.fit(chat.title, width-131-(title_x-38), self.measure))
            pill_left = width-15-max(66, self.small_measure.measure(label)+14)
            c.create_rectangle(pill_left, y+8, width-15, y+28, fill=tint, outline="")
            c.create_text((pill_left+width-15)/2, y+18, text=label, fill=color, font=self.small)
            cwd = chat.cwd.rstrip("/\\").replace("\\", "/").split("/")[-1]
            meta_parts = [chat.source, cwd or "无工作区"]
            if chat.goal:
                meta_parts.append(f"目标{chat.goal}")
            if chat.plan:
                done = sum(status == "completed" for _, status in chat.plan)
                active = next((step for step, status in chat.plan if status in ("in_progress", "inProgress")), "")
                meta_parts = [f"步骤 {done}/{len(chat.plan)}", active or (f"目标{chat.goal}" if chat.goal else chat.source)]
            action_left = width-126
            c.create_text(84, y+42, anchor="w", fill=DIM, font=self.small,
                          text=self.fit("  ·  ".join(meta_parts), max(40, width-226), self.small_measure))
            action = "恢复" if self.show_blocked else "屏蔽"
            action_color = "#e7dcaa" if self.show_blocked else "#f0c49e"
            action_bg = "#51452b" if self.show_blocked else "#45362a"
            c.create_rectangle(action_left, y+34, width-80, y+56, fill=action_bg, outline=LINE,
                               tags=("block"+str(i),))
            c.create_text((action_left+width-80)/2, y+45, fill=action_color, font=self.small,
                          text=action, tags=("block"+str(i),))
            c.create_rectangle(width-70, y+34, width-15, y+56, fill="#364c2c", outline="#547140")
            c.create_text(width-42, y+45, fill="#e4f4d1", font=self.small, text="聊天 ›")
            c.create_text(84, y+57, anchor="w", fill="#84917c", font=self.small,
                          text=("等你回答 · " if question else "") +
                               ("已固定 · " if is_pinned else "") + age_text(chat.updated, now))
            c.create_text(84, y+76, anchor="w", fill="#c2d8a0", font=self.small,
                          text=self.fit(usage_label(chat.usage), width-99, self.small_measure))
        c.configure(scrollregion=(0, 0, width, max(c.winfo_height(), len(visible)*ROW+4)))
        c.yview_moveto(position)
        if self.selected >= 0:
            c.itemconfigure("bg"+str(self.selected), fill="#39482e", outline=GREEN)
        self.paint_avatars()

    def busy_chat_ids(self):
        busy = {chat.id for chat in self.snapshot.chats if chat.state == "running"}
        if self.chat_view.inflight and not self.chat_view.finished_turn:
            busy.add(self.chat_view.inflight)
        for members in self.project_groups.busy_members.values():
            busy.update(members)
        return busy

    def paint_avatars(self):
        frame = int(time.monotonic() * 1000 / self.avatars.duration)
        busy = self.busy_chat_ids()
        for item, tid in self.avatar_items:
            image = self.avatars.image(tid, tid in busy, frame, size=64)
            self.list.itemconfigure(item, image=image or "")
        view = self.chat_view
        if view.thread_id:
            view.avatar.configure(image=self.avatars.image(view.thread_id, view.thread_id in busy, frame) or "")
        self.project_groups.paint_avatars(frame, busy)

    def animate_avatars(self):
        self.avatar_job = None
        self.paint_avatars()
        self.avatar_job = self.root.after(self.avatars.duration, self.animate_avatars)

    def stop_avatar_animation(self, event):
        if event.widget is self.root and self.avatar_job:
            self.root.after_cancel(self.avatar_job)
            self.avatar_job = None

    def highlight(self, row):
        if row == self.hovered:
            return
        if 0 <= self.hovered < len(self.visible):
            selected = self.hovered == self.selected or self.visible[self.hovered].id in self.group_selection
            self.list.itemconfigure("bg"+str(self.hovered),
                                    fill="#39482e" if selected else BOARD, outline=GREEN if selected else LINE)
        self.hovered = row if 0 <= row < len(self.visible) else -1
        self.list.configure(cursor="hand2" if self.hovered >= 0 else "")
        if self.hovered >= 0:
            self.list.itemconfigure("bg"+str(self.hovered), fill="#39482e", outline=GREEN)

    def question_pending(self, chat):
        view = getattr(self, "chat_view", None)
        return chat.needs_reply or chat.state == "input" or bool(
            view and view.blocking_questions.get(chat.id))

    def row_at(self, event):
        y = int(self.list.canvasy(event.y)) - 4
        return y // ROW if y >= 0 and y % ROW < ROW-5 else -1

    def hover(self, event):
        self.highlight(self.row_at(event))

    def click(self, event):
        self.list.focus_set()
        row = self.row_at(event)
        if event.state & 0x0004:
            if 0 <= row < len(self.visible):
                tid = self.visible[row].id
                if tid in self.group_selection:
                    self.group_selection.remove(tid)
                else:
                    self.group_selection.add(tid)
                self.selected = -1
                self.render()
            return "break"
        if self.group_selection:
            self.group_selection.clear()
            self.render()
        relative_y = int(self.list.canvasy(event.y)) - 4 - row * ROW
        if row >= 0 and 10 <= event.x <= 34 and 6 <= relative_y <= 30:
            self.toggle_chat_pin(row)
        elif 0 <= row < len(self.visible) and 82 <= event.x <= 105 and 6 <= relative_y <= 30 and (
                self.question_pending(self.visible[row])):
            self.show_chat(row)
        elif row >= 0 and self.list.winfo_width()-130 <= event.x < self.list.winfo_width()-77 and 31 <= relative_y <= 60:
            self.toggle_chat_block(row)
        elif row >= 0 and event.x >= self.list.winfo_width() - 74 and 31 <= relative_y <= 60:
            self.show_chat(row)
        else:
            self.launch(row)

    def wheel(self, event):
        if event.state & 4:
            widget = event.widget
            while widget is not None:
                if widget is self.chat_view.frame or widget is self.project_groups.window:
                    return self.chat_fonts.wheel(event)
                widget = getattr(widget, "master", None)
        if not self.collapsed and event.widget in (self.list, self.scrollbar):
            self.list.yview_scroll(-int(event.delta / 120) * 3, "units")
            return "break"

    def scroll_set(self, first, last):
        first, last = float(first), float(last)
        height = self.scrollbar.winfo_height()
        thumb = min(height, max(14, (last - first) * height))
        top = first * (height - thumb) / max(0.001, 1 - (last - first))
        self.scrollbar.coords(self.scroll_thumb, 1, top, 8, top + thumb)
        self.scrollbar.itemconfigure(self.scroll_thumb, state="normal" if last - first < 1 else "hidden")

    def scroll_to(self, event):
        first, last = self.list.yview()
        size = last - first
        height = max(1, self.scrollbar.winfo_height())
        thumb = min(height, max(14, size * height))
        position = max(0, min(1, (event.y - thumb / 2) / max(1, height - thumb)))
        self.list.yview_moveto(position * (1 - size))

    def step(self, delta):
        if not self.visible:
            return "break"
        old = self.selected
        self.selected = max(0, min(len(self.visible)-1, old+delta))
        if old >= 0 and old != self.hovered:
            chosen = self.visible[old].id in self.group_selection
            self.list.itemconfigure("bg"+str(old), fill="#39482e" if chosen else BOARD,
                                    outline=GREEN if chosen else LINE)
        self.list.itemconfigure("bg"+str(self.selected), fill="#39482e", outline=GREEN)
        y, height = self.selected*ROW, self.list.winfo_height()
        top = self.list.canvasy(0)
        if y < top or y+ROW > top+height:
            total = max(height, len(self.visible)*ROW+4)
            self.list.yview_moveto((y if y < top else y+ROW-height)/total)
        return "break"

    def launch(self, row):
        if not 0 <= row < len(self.visible):
            return
        self.launch_chat(self.visible[row])

    def launch_chat(self, chat):
        if self.opening:
            return
        self.opening = True
        self.show_notice("正在切换到 VS Code…", 12)

        def run():
            try:
                result = open_chat(chat.id, chat.cwd)
            except (EditorError, OSError) as exc:
                result = str(exc)
            except Exception as exc:
                result = f"跳转失败 · {type(exc).__name__}"
            self.channel.put(("launch", result))

        threading.Thread(target=run, daemon=True).start()


def main():
    parser = argparse.ArgumentParser(description="Codex chat watchtower")
    parser.add_argument("--codex-home", type=Path, default=default_home())
    parser.add_argument("--check", action="store_true", help="read local data without opening a window")
    args = parser.parse_args()
    store = Store(args.codex_home)
    if args.check:
        result = store.snapshot()
        from collections import Counter
        print(json.dumps({"chats": len(result.chats), "sources": Counter(c.source for c in result.chats),
                          "states": Counter(c.state for c in result.chats), "warning": result.warning},
                         ensure_ascii=True))
        return 0 if result.chats or not result.warning else 1
    init_dpi()
    root = tk.Tk()
    Watchtower(root, store)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

