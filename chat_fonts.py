"""Shared chat typography, with wheel bindings before Tk Text scrolling."""
from tkinter import font


class ChatFonts:
    def __init__(self, host):
        self.host = host
        value = host.prefs.get("chat_font_size", 9)
        self.size = max(8, min(28, value if type(value) is int else 9))
        self.body = font.Font(root=host.root, family=host.base[0], size=self.size)
        self.heading = font.Font(root=host.root, family=host.base[0], size=self.size+1, weight="bold")

    def bind(self, widget):
        # Widget bindings run before the Text class's native wheel scrolling.
        widget.bind("<Control-MouseWheel>", self.wheel)
        widget.bind("<Control-Button-4>", lambda event: self.change(1))
        widget.bind("<Control-Button-5>", lambda event: self.change(-1))

    def wheel(self, event):
        delta = getattr(event, "delta", 0)
        if delta:
            self.change(1 if delta > 0 else -1)
        return "break"

    def change(self, step):
        size = max(8, min(28, self.size+step))
        if size != self.size:
            self.size = size
            self.body.configure(size=size)
            self.heading.configure(size=size+1)
            self.host.prefs["chat_font_size"] = size
            self.host.remember()
        return "break"
