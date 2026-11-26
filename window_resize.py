"""Resizable borders for a Tk window without a system title bar."""

import tkinter as tk


def resized_bounds(bounds, edge, dx, dy, minimum):
    x, y, width, height = bounds
    min_width, min_height = minimum
    if "e" in edge:
        width = max(min_width, width + dx)
    elif "w" in edge:
        new_width = max(min_width, width - dx)
        x += width - new_width
        width = new_width
    if "s" in edge:
        height = max(min_height, height + dy)
    elif "n" in edge:
        new_height = max(min_height, height - dy)
        y += height - new_height
        height = new_height
    return x, y, width, height


class ResizeBorders:
    def __init__(self, host):
        self.host = host
        self.drag = None
        self.grips = {}
        specs = {
            "n": (dict(relx=0, rely=0, relwidth=1, height=6), "size_ns"),
            "s": (dict(relx=0, rely=1, relwidth=1, height=6, anchor="sw"), "size_ns"),
            "w": (dict(relx=0, rely=0, relheight=1, width=6), "size_we"),
            "e": (dict(relx=1, rely=0, relheight=1, width=6, anchor="ne"), "size_we"),
            "nw": (dict(relx=0, rely=0, width=11, height=11), "size_nw_se"),
            "ne": (dict(relx=1, rely=0, width=11, height=11, anchor="ne"), "size_ne_sw"),
            "sw": (dict(relx=0, rely=1, width=11, height=11, anchor="sw"), "size_ne_sw"),
            "se": (dict(relx=1, rely=1, width=11, height=11, anchor="se"), "size_nw_se"),
        }
        for edge, (place, cursor) in specs.items():
            grip = tk.Canvas(host.root, bg="#273122", highlightthickness=0, bd=0,
                             cursor=cursor, takefocus=False)
            grip.place(**place)
            grip.bind("<ButtonPress-1>", lambda event, side=edge: self.begin(side, event))
            grip.bind("<B1-Motion>", self.move)
            grip.bind("<ButtonRelease-1>", self.end)
            self.grips[edge] = grip
        for offset in (3, 6, 9):
            self.grips["se"].create_line(10-offset, 10, 10, 10-offset, fill="#a0b47c", width=1)

    def begin(self, edge, event):
        if self.host.collapsed:
            return "break"
        root = self.host.root
        self.drag = (edge, event.x_root, event.y_root,
                     (root.winfo_x(), root.winfo_y(), root.winfo_width(), root.winfo_height()))
        return "break"

    def move(self, event):
        if self.drag:
            edge, sx, sy, bounds = self.drag
            x, y, width, height = resized_bounds(bounds, edge, event.x_root-sx, event.y_root-sy,
                                                 self.host.minimum_size)
            self.host.width, self.host.height = width, height
            self.host.set_geometry(x, y)
        return "break"

    def end(self, _):
        if self.drag:
            self.drag = None
            self.host.remember()
        return "break"

    def update(self):
        for grip in self.grips.values():
            grip.configure(cursor="" if self.host.collapsed else grip.cget("cursor"))
        if not self.host.collapsed:
            cursors = {"n": "size_ns", "s": "size_ns", "w": "size_we", "e": "size_we",
                       "nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw"}
            for edge, cursor in cursors.items():
                self.grips[edge].configure(cursor=cursor)
