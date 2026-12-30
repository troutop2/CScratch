"""Pass preview keyboard and pointer state to a running project."""
from pathlib import Path


def key_name(key):
    return {"Return":"enter", "Escape":"escape", "BackSpace":"backspace",
            "Shift_L":"shift", "Shift_R":"shift", "Control_L":"control",
            "Control_R":"control", "ISO_Left_Tab":"tab"}.get(key, key.lower())


class InputBridge:
    def __init__(self, root, path, size):
        self.root, self.path, self.size = root, Path(path), size
        self.keys, self.buttons = set(), 0
        self.x = self.y = 0
        self.canvases = set()
        self.write()

    def write(self):
        try:
            self.path.write_text(f"{self.x:.4f} {self.y:.4f} {self.buttons} |" +
                                 "|".join(sorted(self.keys)) + "|", encoding="utf-8")
        except OSError: pass  # The next input event retries if a reader has the file open.

    def attach(self, canvas, bounds=None):
        self.canvases.add(canvas)
        def move(e):
            x,y,w,h = bounds() if bounds else (0,0,canvas.winfo_width(),canvas.winfo_height())
            if w and h:
                sw,sh = self.size()
                self.x = (e.x-x)/w*sw-sw/2
                self.y = sh/2-(e.y-y)/h*sh
            self.write()
        def down(e):
            canvas.focus_set()
            self.buttons |= {1:1, 2:2, 3:4}.get(e.num, 0)
            move(e)
        def up(e):
            self.buttons &= ~{1:1, 2:2, 3:4}.get(e.num, 0)
            move(e)
        canvas.bind("<Motion>", move, add="+")
        for event in ("<B1-Motion>", "<B2-Motion>", "<B3-Motion>"):
            canvas.bind(event, move, add="+")
        canvas.bind("<KeyPress>", self.key_down, add="+")
        canvas.bind("<KeyRelease>", self.key_up, add="+")
        canvas.bind("<ButtonPress>", down, add="+")
        canvas.bind("<ButtonRelease>", up, add="+")
        canvas.bind("<FocusOut>", self.clear, add="+")
        canvas.bind("<Destroy>", lambda e: self.canvases.discard(canvas), add="+")

    def clear(self, _event=None):
        self.keys.clear(); self.buttons = 0; self.write()

    def key_down(self, e):
        if e.widget in self.canvases:
            self.keys.add(key_name(e.keysym)); self.write()

    def key_up(self, e):
        if key_name(e.keysym) in self.keys:
            self.keys.discard(key_name(e.keysym)); self.write()
