"""Tk project-room picker, group transcript and run lifecycle."""
from __future__ import annotations

import copy
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, filedialog
from pathlib import Path
from tkinter.scrolledtext import ScrolledText

from monitor import Chat, source_label
from project_groups import GroupError, GroupRun, GroupStore, TurnExecutor

BG, BOARD, TEXT, DIM, GREEN = "#1e211d", "#292f26", "#eef2df", "#aeb9a3", "#a8e365"


class ProjectGroups:
    def __init__(self, host, folder):
        self.host = host
        self.error = ""
        try:
            self.store = GroupStore(folder, host.store.home)
        except (GroupError, OSError) as exc:
            self.store = GroupStore(None, host.store.home)
            self.error = str(exc)
        self.events = queue.SimpleQueue()
        self.active = {}  # group ID -> independent cancellation event
        self.window = None
        self.picker = None
        self.current = ""
        self.drafts = {}
        self.statuses = {}
        self.render_key = None
        self.busy_members = {}
        self.member_avatar_labels = {}
        self.message_avatar_items = []
        self.member_avatar_key = None

    def available(self):
        rows = {c.id: dict(id=c.id, title=c.title, cwd=c.cwd, source=c.source) for c in self.host.snapshot.chats}
        for tid, meta in getattr(self.host.store, "meta", {}).items():
            rows.setdefault(tid, dict(id=tid, title=meta.title or "未命名聊天", cwd=meta.cwd,
                                      source=source_label(meta.source, meta.originator)))
        return list(rows.values())

    def create_selected_dialog(self, members):
        if self.error:
            messagebox.showerror("项目组文件", self.error, parent=self.host.root)
            return
        if len({m["id"] for m in members}) < 2:
            self.host.show_notice("请按住 Ctrl 选择至少两位聊天 Agent，再右键添加项目组。", 5)
            return
        if self.picker and self.picker.winfo_exists():
            self.picker.destroy()
        win = self.picker = tk.Toplevel(self.host.root)
        win.title("添加项目组")
        win.configure(bg=BG)
        win.geometry("620x330")
        win.minsize(460, 300)
        win.attributes("-topmost", self.host.pinned)
        tk.Label(win, text=f"已选 {len(members)} 位 Agent：" + "、".join(m["title"] for m in members),
                 bg=BG, fg=GREEN, anchor="w", justify="left", wraplength=580).pack(fill="x", padx=14, pady=12)
        tk.Label(win, text="项目组名称", bg=BG, fg=TEXT).pack(anchor="w", padx=14)
        name = tk.Entry(win, bg=BOARD, fg=TEXT, insertbackground=TEXT, font=self.host.base)
        name.pack(fill="x", padx=14, pady=(4, 10))
        tk.Label(win, text="项目位置（工作目录）", bg=BG, fg=TEXT).pack(anchor="w", padx=14)
        row = tk.Frame(win, bg=BG)
        row.pack(fill="x", padx=14, pady=4)
        location = tk.StringVar(value=next((m.get("cwd", "") for m in members
                                          if m.get("cwd") and Path(m["cwd"]).is_dir()), ""))
        tk.Entry(row, textvariable=location, bg=BOARD, fg=TEXT, insertbackground=TEXT,
                 font=self.host.base).pack(side="left", fill="x", expand=True)
        def browse():
            folder = filedialog.askdirectory(parent=win, title="选择项目位置", mustexist=True,
                                             initialdir=location.get() or str(Path.home()))
            if folder:
                location.set(folder)
        self.host.button(row, "浏览…", browse).pack(side="right", padx=(8, 0))
        tk.Label(win, text="协调者：" + members[0]["title"], bg=BG, fg=DIM, anchor="w").pack(fill="x", padx=14, pady=8)
        def create():
            try:
                if not location.get().strip():
                    raise GroupError("请选择项目位置。")
                gid = self.store.create(name.get(), members, location.get())
            except (GroupError, OSError) as exc:
                messagebox.showerror("无法建组", str(exc), parent=win)
                return
            win.destroy()
            self.host.group_selection.clear()
            self.host.render()
            self.open(gid)
        self.host.button(win, "创建项目组", create, bg="#345421").pack(anchor="e", padx=14, pady=10)
        name.focus_set()

    def create_dialog(self):
        if self.error:
            messagebox.showerror("项目组文件", self.error, parent=self.host.root)
            return
        if self.picker and self.picker.winfo_exists():
            self.picker.lift()
            return
        win = self.picker = tk.Toplevel(self.host.root)
        win.title("选择聊天 Agent · 建立临时项目组")
        win.configure(bg=BG)
        win.geometry("650x510")
        win.minsize(460, 370)
        win.attributes("-topmost", self.host.pinned)
        tk.Label(win, text="项目组名称", bg=BG, fg=TEXT).pack(anchor="w", padx=14, pady=(14, 3))
        name = tk.Entry(win, bg=BOARD, fg=TEXT, insertbackground=TEXT, font=self.host.base)
        name.pack(fill="x", padx=14)
        name.focus_set()
        tk.Label(win, text="Ctrl / Shift 多选成员（至少 2 个）；可选择不同工作区的已有聊天", bg=BG, fg=DIM).pack(anchor="w", padx=14, pady=8)
        search = tk.StringVar()
        entry = tk.Entry(win, textvariable=search, bg=BOARD, fg=TEXT, insertbackground=TEXT)
        entry.pack(fill="x", padx=14)
        tk.Label(win, text="搜索名称、目录或会话 ID；筛选时保留已选成员", bg=BG, fg=DIM).pack(anchor="w", padx=14)
        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=14, pady=5)
        listing = tk.Listbox(frame, selectmode="extended", exportselection=False, bg=BOARD, fg=TEXT,
                             selectbackground="#466737", font=self.host.base)
        scroll = tk.Scrollbar(frame, command=listing.yview)
        scroll.pack(side="right", fill="y")
        listing.configure(yscrollcommand=scroll.set)
        listing.pack(fill="both", expand=True)
        members = self.available()
        visible, chosen = [], set()
        leader = tk.StringVar()
        info = tk.StringVar(value="已选 0 位 · 首位所选成员默认作为协调者")
        tk.Label(win, textvariable=info, bg=BG, fg=GREEN, anchor="w").pack(fill="x", padx=14)
        choices = tk.Frame(win, bg=BG)
        choices.pack(fill="x", padx=14, pady=5)
        tk.Label(choices, text="协调者：", bg=BG, fg=TEXT).pack(side="left")
        from tkinter import ttk
        combo = ttk.Combobox(choices, textvariable=leader, state="readonly", width=45)
        combo.pack(side="left", fill="x", expand=True)
        leader_map = {}

        def selection(_=None):
            chosen.difference_update(m["id"] for m in visible)
            chosen.update(visible[i]["id"] for i in listing.curselection())
            selected = [m for m in members if m["id"] in chosen]
            leader_map.clear()
            leader_map.update({f"{m['title'][:48]} [{m['id'][:8]}]": m["id"] for m in selected})
            combo.configure(values=list(leader_map))
            if leader.get() not in leader_map:
                leader.set(next(iter(leader_map), ""))
            info.set(f"已选 {len(chosen)} 位 Agent")

        def filter_rows(*_):
            query = search.get().strip().casefold()
            visible[:] = [m for m in members if query in (m["title"] + m["cwd"] + m["id"]).casefold()]
            listing.delete(0, "end")
            for i, member in enumerate(visible):
                listing.insert("end", f"{member['title'][:65]} · {member['source']} · {member['cwd']}")
                if member["id"] in chosen:
                    listing.selection_set(i)

        listing.bind("<<ListboxSelect>>", selection)
        search.trace_add("write", filter_rows)
        filter_rows()

        def create():
            selected = [m for m in members if m["id"] in chosen]
            selected.sort(key=lambda m: m["id"] != leader_map.get(leader.get()))
            try:
                gid = self.store.create(name.get(), selected)
            except (GroupError, OSError) as exc:
                messagebox.showerror("无法建组", str(exc), parent=win)
                return
            win.destroy()
            self.open(gid)

        self.host.button(win, "建立项目组", create, bg="#345421").pack(anchor="e", padx=14, pady=12)

    def open(self, gid=None):
        if self.error:
            messagebox.showerror("项目组文件", self.error, parent=self.host.root)
            return
        if self.window and self.window.winfo_exists():
            self.window.lift()
            self.refresh_rooms()
            if gid:
                self.select(gid)
            return
        win = self.window = tk.Frame(getattr(self.host, "workspace", self.host.root), bg=BG,
                                     highlightbackground="#4c573d", highlightthickness=2)
        if hasattr(self.host, "show_group_sidebar"):
            self.host.show_group_sidebar(win)
        else:
            # Minimal embedded host used by the isolated CLI integration check.
            win.pack(fill="both", expand=True)
            self.host.root.geometry("880x650")
            self.host.root.deiconify()
        toolbar = tk.Frame(win, bg="#242c21")
        toolbar.pack(fill="x")
        tk.Label(toolbar, text="项目组 / 群聊", bg="#242c21", fg=GREEN,
                 font=self.host.titlefont).pack(side="left", padx=10, pady=6)
        self.host.button(toolbar, "收起 ›", self.hide, base=self.host.small).pack(side="right", padx=6)
        content = tk.Frame(win, bg=BG)
        content.pack(fill="both", expand=True)
        side = tk.Frame(content, bg=BG, width=145)
        side.pack(side="left", fill="y", padx=(9, 4), pady=9)
        self.host.button(side, "+ 建立项目组", self.create_dialog).pack(fill="x", pady=(0, 6))
        self.rooms = tk.Listbox(side, bg=BOARD, fg=TEXT, width=16, exportselection=False,
                               selectbackground="#466737", font=self.host.base)
        self.rooms.pack(fill="both", expand=True)
        self.rooms.bind("<<ListboxSelect>>", self.room_selected)
        self.host.button(side, "修改组名", self.rename).pack(fill="x", pady=5)
        self.host.button(side, "解散项目组", self.delete).pack(fill="x")
        main = tk.Frame(content, bg=BG)
        main.pack(side="left", fill="both", expand=True, padx=9, pady=9)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(3, weight=1)
        self.title = tk.Label(main, bg=BG, fg=GREEN, font=self.host.titlefont, anchor="w")
        self.title.grid(row=0, column=0, sticky="ew")
        self.members = tk.Label(main, bg=BG, fg=DIM, font=self.host.small, anchor="w", justify="left", wraplength=570)
        self.members.grid(row=1, column=0, sticky="ew", pady=4)
        self.avatar_strip = tk.Frame(main, bg=BG)
        self.avatar_strip.grid(row=2, column=0, sticky="ew", pady=(0, 4))
        self.member_avatar_key = None
        chat_fonts = getattr(self.host, "chat_fonts", None)
        self.log = ScrolledText(main, bg="#141a15", fg=TEXT, font=chat_fonts.body if chat_fonts else self.host.base,
                                wrap="word", state="disabled", width=1)
        self.log.grid(row=3, column=0, sticky="nsew")
        for tag, color in (("user", GREEN), ("agent", "#9ed6f1"), ("system", "#e1cc97"), ("delivery", DIM)):
            self.log.tag_configure(tag, foreground=color, spacing1=8)
        self.status = tk.Label(main, bg=BG, fg="#e1cc97", font=self.host.small, anchor="w", justify="left", wraplength=570)
        self.status.grid(row=4, column=0, sticky="ew", pady=5)
        self.input = tk.Text(main, height=3, bg=BOARD, fg=TEXT, insertbackground=TEXT,
                             font=chat_fonts.body if chat_fonts else self.host.base, wrap="word")
        self.input.grid(row=5, column=0, sticky="ew")
        self.input.bind("<Control-Return>", lambda _: (self.send(), "break")[1])
        if chat_fonts:
            chat_fonts.bind(self.log)
            chat_fonts.bind(self.input)
        bar = tk.Frame(main, bg=BG)
        bar.grid(row=6, column=0, sticky="ew", pady=(6, 0))
        tk.Label(bar, text="最多回合", bg=BG, fg=DIM).pack(side="left")
        self.budget = tk.StringVar(value="12")
        tk.Spinbox(bar, from_=3, to=200, width=4, textvariable=self.budget, bg=BOARD, fg=TEXT).pack(side="left", padx=4)
        self.stop_button = self.host.button(bar, "停止协作", self.stop)
        self.stop_button.pack(side="left", padx=4)
        self.send_button = self.host.button(bar, "发送群任务", self.send, bg="#345421")
        self.send_button.pack(side="right")
        # Handle the mouse gesture once at the widget level. Periodic redraws
        # must not invalidate a press between Windows ButtonDown and ButtonUp.
        self._send_pressed = False
        self.send_button.bind("<ButtonPress-1>", self.send_mouse_down)
        self.send_button.bind("<ButtonRelease-1>", self.send_mouse_up)
        self.refresh_rooms()
        target = gid or self.current or next(iter(self.store.groups), "")
        self.current = ""
        self.select(target)
        main.bind("<Configure>", lambda e: (self.members.configure(wraplength=max(200, e.width-10)),
                                           self.status.configure(wraplength=max(200, e.width-10))))

    def hide(self):
        self.drafts[self.current] = self.input.get("1.0", "end-1c")
        if self.current in self.store.groups:
            self.store.groups[self.current]["draft"] = self.drafts[self.current]
            self.persist()
        if hasattr(self.host, "hide_group_sidebar"):
            self.host.hide_group_sidebar(self.window)
        self.window.destroy()
        self.window = None
        self.member_avatar_labels = {}
        self.message_avatar_items = []

    def refresh_rooms(self):
        self.room_ids = list(self.store.groups)
        self.rooms.delete(0, "end")
        for gid in self.room_ids:
            self.rooms.insert("end", ("▶ " if gid in self.active else "") + self.store.groups[gid]["name"])
        if self.current in self.room_ids:
            self.rooms.selection_set(self.room_ids.index(self.current))

    def room_selected(self, _=None):
        selected = self.rooms.curselection()
        if selected:
            self.select(self.room_ids[selected[0]])

    def select(self, gid):
        if self.current == gid and self.render_key is not None:
            return
        if self.current in self.store.groups and self.current != gid:
            self.drafts[self.current] = self.input.get("1.0", "end-1c")
            self.store.groups[self.current]["draft"] = self.drafts[self.current]
        self.current = gid if gid in self.store.groups else ""
        self.input.delete("1.0", "end")
        group = self.store.groups.get(self.current)
        self.input.insert("1.0", self.drafts.get(self.current, group.get("draft", "") if group else ""))
        if group:
            self.budget.set(str(min(200, max(12, len(group["members"]) * 3 + 1))))
        self.render_key = None
        self.refresh_rooms()
        self.render()

    def render(self):
        if not self.window or not self.window.winfo_exists():
            return
        group = self.store.groups.get(self.current)
        self.render_member_avatars(group)
        self.title.configure(text=group["name"] if group else "先建立项目组并选择聊天 Agent")
        self.members.configure(text=("协调者：" + group["members"][0]["title"] + "\n成员：" +
                                   "、".join(m["title"] for m in group["members"]) +
                                   "\n项目位置：" + (group.get("location") or "未指定")) if group else "")
        self.status.configure(text=self.statuses.get(self.current, "发送任务后，协调者分工 → 成员执行与互相交流 → 汇总。"))
        # Tk uses state="active" during a native mouse press. Reapplying
        # state="normal" on every 25 ms drain cancels that click on Windows.
        self.set_enabled(self.send_button, bool(group) and self.current not in self.active)
        self.set_enabled(self.stop_button, self.current in self.active)
        key = (self.current, len(group["messages"]) if group else 0)
        if self.render_key == key:
            return
        self.render_key = key
        self.message_avatar_items = []
        at_end = self.log.yview()[1] >= .98
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        for m in (group["messages"][-300:] if group else []):
            when = time.strftime("%m-%d %H:%M:%S", time.localtime(m["time"]))
            label = m["author"] + (" → " + m["target"] if m.get("target") else "")
            tid = self.message_member_id(m, group)
            avatars = getattr(self.host, "avatars", None)
            if tid and avatars:
                image = avatars.image(tid)
                if image:
                    name = self.log.image_create("end", image=image, align="center")
                    self.message_avatar_items.append((name, tid))
                    self.log.insert("end", " ")
            self.log.insert("end", f"{label} · {when}\n", m["role"])
            self.log.insert("end", m["text"] + "\n")
        self.log.configure(state="disabled")
        if at_end:
            self.log.see("end")
        if getattr(self.host, "avatars", None):
            self.paint_avatars(0, self.current_busy_ids())

    def current_busy_ids(self):
        busy = {chat.id for chat in self.host.snapshot.chats if chat.state == "running"}
        for members in self.busy_members.values():
            busy.update(members)
        return busy

    @staticmethod
    def message_member_id(message, group):
        members = {m["id"] for m in group["members"]}
        tid = message.get("thread_id")
        if tid in members:
            return tid
        # Old agent entries may predate thread_id. Only resolve unique names.
        if message["role"] in ("agent", "delivery"):
            matches = [m["id"] for m in group["members"] if m["title"] == message["author"]]
            if len(matches) == 1:
                return matches[0]
        return None

    def render_member_avatars(self, group):
        if not getattr(self.host, "avatars", None):
            return
        key = (self.current, tuple((m["id"], m["title"]) for m in group["members"])) if group else ()
        if key == self.member_avatar_key:
            return
        self.member_avatar_key = key
        self.member_avatar_labels = {}
        for child in self.avatar_strip.winfo_children():
            child.destroy()
        members = group["members"] if group else []
        self.host.avatars.assignments.ensure(m["id"] for m in members)
        for i, member in enumerate(members):
            label = tk.Label(self.avatar_strip, bg=BOARD, fg=TEXT, font=self.host.small,
                             compound="left", anchor="w", padx=4)
            # Wrap large rosters without expanding the window off screen.
            label.grid(row=i//3, column=i%3, sticky="ew", padx=(0, 4), pady=2)
            self.avatar_strip.columnconfigure(i%3, weight=1, uniform="members")
            self.member_avatar_labels[member["id"]] = (label, member["title"][:10])

    def paint_avatars(self, frame, busy):
        avatars = getattr(self.host, "avatars", None)
        if not avatars or not self.window or not self.window.winfo_exists():
            return
        for tid, (label, title) in self.member_avatar_labels.items():
            label.configure(image=avatars.image(tid, tid in busy, frame) or "",
                            text=f" {title}\n {'忙碌' if tid in busy else '空闲'}")
        for name, tid in self.message_avatar_items:
            self.log.image_configure(name, image=avatars.image(tid, tid in busy, frame) or "")

    @staticmethod
    def set_enabled(button, enabled):
        disabled = str(button.cget("state")) == "disabled"
        if disabled == enabled:
            button.configure(state="normal" if enabled else "disabled")

    def send_mouse_down(self, _):
        self._send_pressed = str(self.send_button.cget("state")) != "disabled"
        if self._send_pressed:
            self.send_button.configure(state="active", relief="sunken")
        return "break"

    def send_mouse_up(self, event):
        pressed, self._send_pressed = self._send_pressed, False
        enabled = str(self.send_button.cget("state")) != "disabled"
        if pressed and enabled:
            self.send_button.configure(state="normal", relief="raised")
        if pressed and enabled and (
                0 <= event.x < self.send_button.winfo_width() and
                0 <= event.y < self.send_button.winfo_height()):
            # Restore Tk's transient visuals because the class release handler
            # is skipped below; command dispatch remains exactly once.
            self.send()
        else:
            self.render()
        return "break"

    def rename(self):
        group = self.store.groups.get(self.current)
        if not group or self.current in self.active:
            return
        name = simpledialog.askstring("修改组名", "项目组名称（1–80 字符）", initialvalue=group["name"], parent=self.window)
        if name is not None:
            if not name.strip() or len(name.strip()) > 80:
                messagebox.showerror("名称无效", "请输入 1–80 字符。", parent=self.window)
                return
            group["name"] = name.strip()
            self.persist()
            self.refresh_rooms()
            self.render()

    def delete(self):
        if not self.current or self.current in self.active:
            return
        if messagebox.askyesno("解散项目组", "删除这个临时组和本地群记录？原 Codex 会话会保留。", parent=self.window):
            del self.store.groups[self.current]
            self.persist()
            self.select(next(iter(self.store.groups), ""))

    def persist(self):
        try:
            self.store.save()
            return True
        except OSError as exc:
            self.error = f"保存群记录失败，已停止后续派发：{exc}"
            for cancelled in self.active.values():
                cancelled.set()
            messagebox.showerror("保存失败", self.error, parent=self.window or self.host.root)
            return False

    def send(self):
        group = self.store.groups.get(self.current)
        if not group:
            self.statuses[self.current] = "请先选择一个项目组。"
            self.render()
            return
        if self.current in self.active:
            self.statuses[self.current] = "本组任务正在执行，请等待完成或点击「停止协作」。"
            self.render()
            return
        member_ids = {m["id"] for m in group["members"]}
        if self.error:
            messagebox.showerror("项目组不可用", self.error, parent=self.window)
            return
        if self.host.chat_view.inflight in member_ids:
            self.statuses[self.current] = "请先等待哨塔单聊的当前任务结束。"
            self.render()
            return
        task = self.input.get("1.0", "end-1c").strip()
        try:
            budget = int(self.budget.get())
            if not len(group["members"])+1 <= budget <= 200:
                raise ValueError()
        except ValueError:
            self.statuses[self.current] = f"最多回合请填 {len(group['members'])+1}–200 的整数。"
            self.render()
            return
        if not task or len(task) > 8000:
            self.statuses[self.current] = "群任务需要 1–8,000 字符。"
            self.render()
            return
        gid = self.current
        cancelled = threading.Event()
        self.active[gid] = cancelled
        self.statuses[gid] = "任务已受理，正在联系协调者…"
        group["state"] = "running"
        group["messages"].append(GroupStore.message("user", "你", task))
        previous_draft = group.get("draft", "")
        group["draft"] = ""
        if not self.persist():
            self.active.pop(gid, None)
            group["state"] = "stopped"
            group["messages"].pop()
            group["draft"] = previous_draft
            self.render()
            return
        self.input.delete("1.0", "end")
        self.drafts[gid] = ""
        snapshot = copy.deepcopy(group)
        def emit(kind, value):
            self.events.put((gid, kind, value))
        def work():
            try:
                executor = TurnExecutor(self.host.store.home, cancelled, lambda s: emit("progress", s))
                GroupRun(snapshot, task, budget, emit, executor).run()
            except Exception as exc:
                emit("failed", str(exc) or type(exc).__name__)
        threading.Thread(target=work, daemon=True).start()
        self.refresh_rooms()
        self.render()

    def stop(self):
        if self.current in self.active:
            self.active[self.current].set()
            self.statuses[self.current] = "正在停止后续派发；VS Code 中已启动的任务可在原会话停止。"
            self.render()

    def drain(self):
        dirty = False
        while True:
            try:
                gid, kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            group = self.store.groups.get(gid)
            if not group:
                continue
            if kind == "message":
                group["messages"].append(value)
                dirty = True
            elif kind in ("status", "progress"):
                self.statuses[gid] = value
            elif kind == "member_state":
                tid, working = value
                members = self.busy_members.setdefault(gid, set())
                members.add(tid) if working else members.discard(tid)
            elif kind in ("finished", "failed"):
                self.busy_members.pop(gid, None)
                group["state"] = "idle" if kind == "finished" else "stopped"
                group["messages"].append(GroupStore.message("system", "系统", value))
                self.statuses[gid] = value
                self.active.pop(gid, None)
                dirty = True
        if dirty:
            self.persist()
            if self.window and self.window.winfo_exists():
                self.refresh_rooms()
        self.render()

    def allow_close(self):
        if self.active and not messagebox.askyesno("协作正在执行", "关闭哨塔会停止后续派发；VS Code 中已发送的任务可能继续。仍要关闭？", parent=self.host.root):
            return False
        return True

    def close(self):
        if self.window and self.window.winfo_exists() and self.current in self.store.groups:
            self.store.groups[self.current]["draft"] = self.input.get("1.0", "end-1c")
        for gid, cancelled in self.active.items():
            cancelled.set()
            self.store.groups[gid]["state"] = "stopped"
            self.store.groups[gid]["messages"].append(GroupStore.message("system", "系统", "哨塔关闭，群协作已停止；已发送的任务请在原会话核对。"))
        if self.active or (self.window and self.window.winfo_exists()):
            self.persist()
