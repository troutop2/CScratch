"""A small SVG vector editor built with Tk."""
from pathlib import Path
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

from svg_support import parse_svg, svg_document


class VectorEditor:
    WIDTH = 640
    HEIGHT = 480

    def __init__(self, parent):
        self.window = tk.Toplevel(parent)
        self.window.title("CScratch Vector Editor")
        self.window.geometry("860x620")
        self.window.minsize(700, 540)
        self.tool = tk.StringVar(value="select")
        self.fill = tk.StringVar(value="#73b9ee")
        self.stroke = tk.StringVar(value="#243447")
        self.stroke_width = tk.DoubleVar(value=2)
        self.elements = []
        self.selected = None
        self.draft = None
        self.drag_origin = None
        self.drag_index = None
        self.item_to_index = {}

        toolbar = ttk.Frame(self.window, padding=6)
        toolbar.pack(fill="x")
        for value, label in (("select", "Select"), ("rect", "Rectangle"),
                             ("ellipse", "Ellipse"), ("line", "Line"),
                             ("freehand", "Freehand")):
            ttk.Radiobutton(toolbar, text=label, value=value,
                            variable=self.tool).pack(side="left", padx=2)
        ttk.Button(toolbar, text="Fill…", command=self.choose_fill).pack(side="left", padx=(10, 2))
        ttk.Button(toolbar, text="Stroke…", command=self.choose_stroke).pack(side="left", padx=2)
        ttk.Label(toolbar, text="Width").pack(side="left", padx=(8, 2))
        ttk.Spinbox(toolbar, from_=1, to=32, textvariable=self.stroke_width,
                    width=4).pack(side="left")
        ttk.Button(toolbar, text="Apply style", command=self.apply_style).pack(side="left", padx=5)

        actions = ttk.Frame(self.window, padding=(6, 0, 6, 6))
        actions.pack(fill="x")
        ttk.Button(actions, text="Open SVG", command=self.open_svg).pack(side="left", padx=2)
        ttk.Button(actions, text="Save SVG", command=self.save_svg).pack(side="left", padx=2)
        ttk.Button(actions, text="Undo", command=self.undo).pack(side="left", padx=2)
        ttk.Button(actions, text="Delete selected", command=self.delete_selected).pack(side="left", padx=2)
        ttk.Label(actions, text="Draw by dragging; select and drag to move.",
                  foreground="#555").pack(side="right", padx=4)

        self.canvas = tk.Canvas(self.window, width=self.WIDTH, height=self.HEIGHT,
                                bg="white", highlightthickness=1,
                                highlightbackground="#aeb8c2")
        self.canvas.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.canvas.bind("<ButtonPress-1>", self.pointer_down)
        self.canvas.bind("<B1-Motion>", self.pointer_motion)
        self.canvas.bind("<ButtonRelease-1>", self.pointer_up)
        self.window.bind("<Delete>", lambda _event: self.delete_selected())
        self.window.bind("<BackSpace>", lambda _event: self.delete_selected())
        self.window.bind("<Control-z>", lambda _event: self.undo())
        self.render()

    def choose_fill(self):
        color = colorchooser.askcolor(color=self.fill.get(), parent=self.window)[1]
        if color:
            self.fill.set(color)

    def choose_stroke(self):
        color = colorchooser.askcolor(color=self.stroke.get(), parent=self.window)[1]
        if color:
            self.stroke.set(color)

    def apply_style(self):
        if self.selected is None:
            return
        element = self.elements[self.selected]
        element["fill"] = None if element["kind"] in ("line", "freehand") else self.fill.get()
        element["stroke"] = self.stroke.get()
        element["stroke_width"] = float(self.stroke_width.get())
        self.render()

    def style(self, kind):
        return {"kind": kind, "fill": None if kind in ("line", "freehand") else self.fill.get(),
                "stroke": self.stroke.get(), "stroke_width": float(self.stroke_width.get())}

    def pointer_down(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        self.drag_origin = (x, y)
        self.drag_index = None
        if self.tool.get() == "select":
            for item in reversed(self.canvas.find_overlapping(x - 4, y - 4, x + 4, y + 4)):
                if item in self.item_to_index:
                    self.drag_index = self.item_to_index[item]
                    self.selected = self.drag_index
                    break
            else:
                self.selected = None
            self.render()
        elif self.tool.get() == "freehand":
            self.draft = self.style("freehand")
            self.draft["points"] = [(x, y)]
        else:
            self.draft = self.style(self.tool.get())
            self.draft.update(x1=x, y1=y, x2=x, y2=y)

    def pointer_motion(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        if self.drag_index is not None and self.drag_origin is not None:
            dx, dy = x - self.drag_origin[0], y - self.drag_origin[1]
            element = self.elements[self.drag_index]
            if element["kind"] in ("line", "freehand", "polygon"):
                element["points"] = [(px + dx, py + dy) for px, py in element["points"]]
            else:
                for key in ("x1", "x2"):
                    element[key] += dx
                for key in ("y1", "y2"):
                    element[key] += dy
            self.drag_origin = (x, y)
            self.render()
        elif self.draft is not None:
            if self.draft["kind"] == "freehand":
                self.draft["points"].append((x, y))
            else:
                self.draft.update(x2=x, y2=y)
            self.render()

    def pointer_up(self, event):
        if self.draft is not None:
            x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
            if self.draft["kind"] == "freehand":
                self.draft["points"].append((x, y))
                valid = len(self.draft["points"]) > 1
            else:
                self.draft.update(x2=x, y2=y)
                valid = abs(self.draft["x2"] - self.draft["x1"]) + \
                    abs(self.draft["y2"] - self.draft["y1"]) > 1
            if valid:
                self.elements.append(self.draft)
                self.selected = len(self.elements) - 1
            self.draft = None
        self.drag_index = None
        self.drag_origin = None
        self.render()

    def draw_element(self, element, index):
        kind = element["kind"]
        options = {"fill": element.get("fill") or "",
                   "outline": element.get("stroke") or "",
                   "width": element.get("stroke_width", 1),
                   "tags": ("shape",)}
        if kind in ("rect", "ellipse"):
            draw = self.canvas.create_rectangle if kind == "rect" else self.canvas.create_oval
            item = draw(element["x1"], element["y1"], element["x2"], element["y2"], **options)
        else:
            points = [coord for point in element["points"] for coord in point]
            if kind == "polygon":
                item = self.canvas.create_polygon(points, **options)
            else:
                item = self.canvas.create_line(points, fill=element.get("stroke") or "#222",
                                               width=element.get("stroke_width", 1),
                                               capstyle=tk.ROUND, joinstyle=tk.ROUND,
                                               tags=("shape",))
        self.item_to_index[item] = index

    def render(self):
        self.canvas.delete("all")
        self.item_to_index.clear()
        visible = list(self.elements)
        if self.draft is not None:
            visible.append(self.draft)
        for index, element in enumerate(visible):
            self.draw_element(element, index)
        if self.selected is not None and self.selected < len(self.elements):
            item = next((item for item, index in self.item_to_index.items()
                         if index == self.selected), None)
            bounds = self.canvas.bbox(item) if item else None
            if bounds:
                left, top, right, bottom = bounds
                self.canvas.create_rectangle(left - 4, top - 4, right + 4, bottom + 4,
                                             outline="#1686d9", dash=(4, 3),
                                             tags=("selection",))

    def undo(self):
        if self.elements:
            self.elements.pop()
            self.selected = None
            self.render()

    def delete_selected(self):
        if self.selected is not None:
            self.elements.pop(self.selected)
            self.selected = None
            self.render()

    def open_svg(self):
        filename = filedialog.askopenfilename(parent=self.window, title="Open SVG",
                                              filetypes=[("SVG files", "*.svg"), ("All files", "*.*")])
        if not filename:
            return
        try:
            elements = parse_svg(Path(filename).read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError) as error:
            messagebox.showerror("Open SVG", str(error), parent=self.window)
            return
        self.elements = elements
        self.selected = None
        self.render()

    def save_svg(self):
        filename = filedialog.asksaveasfilename(parent=self.window, title="Save SVG",
                                                defaultextension=".svg",
                                                filetypes=[("SVG files", "*.svg")])
        if not filename:
            return
        try:
            Path(filename).write_text(svg_document(self.elements, self.WIDTH, self.HEIGHT),
                                      encoding="utf-8")
        except OSError as error:
            messagebox.showerror("Save SVG", str(error), parent=self.window)
