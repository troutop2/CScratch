"""Scratch-style canvas, palette and snapping interactions."""
from copy import deepcopy
from bisect import bisect_left, bisect_right
import math
import tkinter as tk
from tkinter import ttk, font, simpledialog
from sensing_blocks import REPORTERS, decode, encode, reporter, describe
from font_support import FONT_FAMILY, register_bundled_font
from ui_theme import BLUE, NAVY, SURFACE, MUTED, CANVAS


register_bundled_font()

CAP_BLOCKS = {"stop_events", "return", "break", "continue", "forever", "sc_forever"}
ALT_MASK = 0x0008


def segments(nodes):
    """Root scripts are consecutive nodes, with linked nodes following their head."""
    result = []
    for i, b in enumerate(nodes):
        if (not b.get("linked", False) or not result
                or result[-1][1][-1]["kind"] in CAP_BLOCKS):
            result.append([i, []])
        result[-1][1].append(b)
    return result


def outline(x, y, w, h, hat=False, bottom=True):
    r = min(7, w / 4)
    top = [(x, y+r)]
    if hat:
        top += [(x+3, y+3), (x+12, y-4), (x+23, y-9), (x+37, y-11),
                (x+51, y-10), (x+65, y-6), (x+78, y), (x+w-r, y)]
    else:
        top += [(x+r, y), (x+15, y), (x+19, y+4), (x+31, y+4), (x+35, y), (x+w-r, y)]
    lower = [(x+w, y+r), (x+w, y+h-r), (x+w-r, y+h)]
    if bottom:
        lower += [(x+35, y+h), (x+31, y+h+4), (x+19, y+h+4), (x+15, y+h)]
    lower += [(x+r, y+h)]
    return top + lower + [(x, y+h-r)]


def round_polygon(points, radius=2.8):
    """Round polygon vertices without smoothing or reshaping its straight edges."""
    if len(points) < 3 or radius <= 0:
        return points
    rounded = []
    for i, corner in enumerate(points):
        previous, following = points[i-1], points[(i+1) % len(points)]
        incoming = math.hypot(previous[0]-corner[0], previous[1]-corner[1])
        outgoing = math.hypot(following[0]-corner[0], following[1]-corner[1])
        if incoming == 0 or outgoing == 0:
            rounded.append(corner)
            continue
        r = min(radius, incoming*.45, outgoing*.45)
        start = (corner[0] + (previous[0]-corner[0])*r/incoming,
                 corner[1] + (previous[1]-corner[1])*r/incoming)
        end = (corner[0] + (following[0]-corner[0])*r/outgoing,
               corner[1] + (following[1]-corner[1])*r/outgoing)
        rounded.extend((start,
                        ((start[0]+2*corner[0]+end[0])*.25,
                         (start[1]+2*corner[1]+end[1])*.25),
                        end))
    return rounded


def wobble_coordinates(coords, amplitude, phase, origin=(0, 0)):
    result = []
    for i in range(0, len(coords), 2):
        x, y = coords[i], coords[i+1]
        result.extend((
            x + amplitude * math.sin((y-origin[1])*.045 + phase),
            y + amplitude*.3 * math.sin((x-origin[0])*.035 + phase + math.pi/2),
        ))
    return result


class VisualWorkspace:
    def build_palette(self, panes):
        self.palette_pane = palette = ttk.Frame(panes, padding=5, width=215)
        panes.add(palette, weight=0)
        self.palette_hint = tk.Label(palette, text="Block library", bg=SURFACE, fg=NAVY,
                                     font=("Segoe UI", 12, "bold"), pady=7)
        self.palette_hint.pack(fill="x")
        context_values = getattr(self, "object_context_values", ())
        if context_values:
            self.object_context_var = tk.StringVar(value=context_values[0])
            ttk.Combobox(palette, textvariable=self.object_context_var, values=context_values,
                         state="readonly").pack(fill="x", pady=(0, 4))
        rail_frame = ttk.Frame(palette)
        rail_frame.pack(side="left", fill="y")
        rail_canvas = tk.Canvas(rail_frame, width=85, highlightthickness=0, bg=SURFACE)
        rail_canvas.pack(side="left", fill="y")
        rail_scroll = ttk.Scrollbar(rail_frame, orient="vertical", command=rail_canvas.yview)
        rail_scroll.pack(side="right", fill="y")
        rail_canvas.configure(yscrollcommand=rail_scroll.set)
        rail = ttk.Frame(rail_canvas)
        rail_canvas.create_window(0, 0, window=rail, anchor="nw")
        rail.bind("<Configure>", lambda e: rail_canvas.configure(scrollregion=rail_canvas.bbox("all")))
        pane = ttk.Frame(palette)
        pane.pack(side="left", fill="both", expand=True, padx=(5, 0))
        self.palette_category = tk.StringVar(value="Events")
        self.palette_query = tk.StringVar()
        ttk.Label(pane, text="Search blocks", style="Muted.TLabel").pack(anchor="w")
        ttk.Entry(pane, textvariable=self.palette_query, width=18).pack(fill="x", pady=(2, 8))
        scroll = ttk.Scrollbar(pane, orient="vertical")
        scroll.pack(side="right", fill="y")
        pc = tk.Canvas(pane, width=178, highlightthickness=0, bg=SURFACE)
        pc.pack(fill="both", expand=True)
        scroll.configure(command=pc.yview)
        pc.configure(yscrollcommand=scroll.set)
        palette_font = font.Font(root=self, family=FONT_FAMILY, size=9, weight="bold")
        def geometry(spec, hat):
            text_width = palette_font.measure(spec[0])
            w = min(168, max(92, text_width + 22))
            h = 44 if text_width > w-14 else 29
            return w, h, h + (20 if hat else 13)
        def populate(*args):
            pc.delete("all")
            query = self.palette_query.get().strip().lower()
            cat = self.palette_category.get()
            available = getattr(self, "palette_kind_available", lambda _kind: True)
            y = 20
            for category, color in self.block_colors.items():
                kinds = [(k, spec) for k, spec in self.block_specs.items()
                         if spec[1] == category and
                         available(k) and
                         ((query in spec[0].lower() or query in category.lower()) if query else category == cat)]
                if not kinds: continue
                pc.create_text(5, y-7, anchor="w", text=category.upper(), fill=MUTED, font=("Segoe UI", 9, "bold"))
                y += 10
                for kind, spec in kinds:
                    hat = kind in self.hat_kinds
                    w, h, step = geometry(spec, hat)
                    if kind in REPORTERS:
                        pc.create_oval(4,y,4+w,y+h,fill=color,outline=self.shade(color))
                    else:
                        points = outline(4, y+10 if hat else y, w, h, hat,
                                         kind not in CAP_BLOCKS)
                        points = round_polygon(points)
                        pc.create_polygon(*[v for p in points for v in p], fill=color,
                                           outline=self.shade(color))
                    pc.create_text(11, y+(10 if hat else 0)+h/2, anchor="w", text=spec[0],
                                   width=w-14, fill="#ffffff", font=palette_font)
                    y += step
            pc.configure(scrollregion=(0, 0, 178, y+10))
            pc.yview_moveto(0)
        def choose(cat):
            self.palette_category.set(cat)
            self.palette_query.set("")
            highlight(cat)
            populate()
        category_buttons = {}
        def highlight(cat):
            for name, button in category_buttons.items():
                button.configure(bg="#d5e8fa" if name == cat else SURFACE,
                                 relief="flat", fg=NAVY if name == cat else self.block_colors[name])
        for category, color in self.block_colors.items():
            short = {"Window & UI": "UI", "Text & Data": "Data", "2D / 3D": "Graphics"}.get(category, category)
            button = tk.Button(rail, text="●\n" + short, fg=color, relief="flat",
                               bg=SURFACE, font=("Segoe UI", 9, "bold"),
                               width=7, command=lambda cat=category: choose(cat))
            button.pack(fill="x", pady=1)
            category_buttons[category] = button
            button.bind("<MouseWheel>", lambda e: rail_canvas.yview_scroll(-int(e.delta/120), "units"))
            button.bind("<Button-4>", lambda e: rail_canvas.yview_scroll(-1, "units"))
            button.bind("<Button-5>", lambda e: rail_canvas.yview_scroll(1, "units"))
        self.palette_query.trace_add("write", populate)
        def down(e):
            y = pc.canvasy(e.y)
            item = pc.find_overlapping(0, y-2, 150, y+2)
            for ident in reversed(item):
                tags = pc.gettags(ident)
                if tags and tags[0].startswith("kind:"): break
            # Block hit regions are kept separately for reliable text/polygon selection.
            for top, bottom, kind in getattr(pc, "block_hits", []):
                if top <= y <= bottom:
                    self.palette_down(e, kind)
                    return
        old_populate = populate
        # Rebuild hit regions with the same layout used for the palette.
        def hits():
            query = self.palette_query.get().strip().lower()
            cat = self.palette_category.get()
            available = getattr(self, "palette_kind_available", lambda _kind: True)
            y = 20
            regions = []
            for category in self.block_colors:
                kinds = [(k, spec) for k, spec in self.block_specs.items()
                         if spec[1] == category and
                         available(k) and
                         ((query in spec[0].lower() or query in category.lower()) if query else category == cat)]
                if not kinds: continue
                y += 10
                for kind, spec in kinds:
                    _, _, size = geometry(spec, kind in self.hat_kinds)
                    regions.append((y-8 if kind in self.hat_kinds else y, y+size-4, kind))
                    y += size
            pc.block_hits = regions
        def redraw(*args):
            old_populate()
            hits()
        self.refresh_palette = redraw
        # Search updates both drawing and hit testing.
        self.palette_query.trace_add("write", redraw)
        if context_values:
            self.object_context_var.trace_add("write", redraw)
        pc.bind("<ButtonPress-1>", down)
        pc.bind("<B1-Motion>", self.drag_motion)
        pc.bind("<ButtonRelease-1>", self.palette_up)
        pc.bind("<MouseWheel>", lambda e: pc.yview_scroll(-int(e.delta/120), "units"))
        pc.bind("<Button-4>", lambda e: pc.yview_scroll(-1, "units"))
        pc.bind("<Button-5>", lambda e: pc.yview_scroll(1, "units"))
        def choose_with_hits(cat):
            choose(cat)
            hits()
        # Category buttons also refresh the hit map.
        for button, cat in zip(rail.winfo_children(), self.block_colors):
            button.configure(command=lambda c=cat: choose_with_hits(c))
        highlight(self.palette_category.get())
        redraw()

    @staticmethod
    def shade(color):
        rgb = [int(color[i:i+2], 16) for i in (1, 3, 5)]
        return "#" + "".join(f"{int(v*.78):02x}" for v in rgb)

    def ensure_layout(self):
        x, y = 35, 45
        for idx, b in enumerate(self.nodes):
            if "pos" in b or b.get("linked"):
                continue
            b["pos"] = [x, y]
            if b["kind"] in self.hat_kinds:
                x += 280
                if x > 900: x, y = 35, y+320
            else:
                b["linked"] = False
                # Legacy projects have a single setup stack.
                for following in self.nodes[idx+1:]:
                    if following["kind"] in self.block_roots or "pos" in following: break
                    following["linked"] = True
                x += 280
        roots = segments(self.nodes)
        next_x = max((stack[0]["pos"][0] + self.measure_block(stack[0])[0] + 80
                      for _, stack in roots if "pos" in stack[0]), default=35)
        for _, stack in roots:
            if "pos" not in stack[0]:
                stack[0]["pos"] = [next_x, 45]
                next_x += self.measure_block(stack[0])[0] + 80
            stack[0].pop("linked", None)

    def block_text(self, b):
        return self.block_label(b).replace("\n", " ")

    def block_parts(self, b):
        k, f = b["kind"], b["fields"]
        # Strings denote labels. One-element tuples denote editable fields.
        formats = {
            "print": ["print", ("value",)], "input": ["read into", ("name",)],
            "declare": ["declare", ("type",), ("name",), "=", ("value",)],
            "assign": ["set", ("name",), "to", ("value",)],
            "increment": ["increment", ("name",)],
            "if": ["if", ("condition",), "then"], "else": ["if", ("condition",), "then / else"],
            "while": ["while", ("condition",)], "for": ["for", ("init",), ("condition",), ("step",)],
            "timer": ["every", ("rate",), "ticks/s", ("name",)],
            "receiver": ["when I receive", ("name",), "as", ("payload",)],
            "send": ["broadcast", ("name",), "with", ("value",)],
            "unpack": ["read", ("type",), ("name",), "from", ("payload",)],
            "call": ["call", ("name",), ("args",)], "return": ["return", ("value",)],
            "ui_button": ["when button", ("text",), "clicked"],
        }
        if k not in formats:
            if f: return [self.block_specs[k][0].lower()] + [(str(f[key]), key) for key in f]
            return [self.block_text(b)]
        return [(str(f.get(v[0], "")), v[0]) if isinstance(v, tuple) else v for v in formats[k]]

    def part_layout(self, b):
        if not hasattr(self, "block_font"):
            self.block_font = font.Font(root=self, family=FONT_FAMILY, size=10, weight="bold")
        result = []
        for part in self.block_parts(b):
            editable = isinstance(part, tuple)
            text, key = part if editable else (part, None)
            node = decode(text)
            if node: text = describe(node)
            elif key == "target" and text == "@self": text = "this object"
            elif key == "target" and text.startswith("@scene:"): text = text[7:]
            text = text.replace("\n", " ")
            if len(text) > 28: text = text[:27] + "…"
            width = self.block_font.measure(text) + (14 if editable else 0)
            result.append((text, key, width))
        return result

    def measure_block(self, b):
        cache = getattr(self, "_measure_cache", None)
        cached = cache.get(id(b)) if cache is not None else None
        if cached is not None:
            return cached
        width = max(105, 20 + sum(w+5 for _, _, w in self.part_layout(b)))
        head = 42 if b["kind"] in self.hat_kinds else 34
        height = head
        if "body" in b:
            body_h = self.measure_sequence(b["body"])
            if b["kind"] in self.hat_kinds:
                result = (max([width] + [self.measure_block(v)[0] for v in b["body"]]),
                          head + body_h)
                if cache is not None: cache[id(b)] = result
                return result
            height += max(25, body_h) + 15
            width = max(width, 135)
            for child in b["body"]:
                width = max(width, 18+self.measure_block(child)[0])
            if "otherwise" in b:
                other_h = self.measure_sequence(b["otherwise"])
                height += 25 + max(25, other_h)
                for child in b["otherwise"]:
                    width = max(width, 18+self.measure_block(child)[0])
        result = (width, height)
        if cache is not None: cache[id(b)] = result
        return result

    def measure_sequence(self, items):
        return (sum(self.measure_block(b)[1]-4 for b in items)
                + 12 * sum(b["kind"] in CAP_BLOCKS for b in items[:-1]))

    def draw_dots(self):
        c = self.canvas
        if not c.winfo_width() or not c.winfo_height():
            return
        z = getattr(self, "zoom", 1.0)
        spacing = max(12, int(24*z))
        left, top = c.canvasx(0), c.canvasy(0)
        right, bottom = c.canvasx(c.winfo_width()), c.canvasy(c.winfo_height())
        bounds = getattr(self, "_dot_bounds", None)
        if bounds and left >= bounds[0] and top >= bounds[1] and right <= bounds[2] and bottom <= bounds[3]:
            return
        margin_x, margin_y = c.winfo_width() // 4, c.winfo_height() // 4
        start_x = max(0, int((left-margin_x) // spacing) * spacing)
        start_y = max(0, int((top-margin_y) // spacing) * spacing)
        end_x, end_y = int(right+margin_x), int(bottom+margin_y)
        c.delete("dots")
        for x in range(start_x, end_x + spacing, spacing):
            for y in range(start_y, end_y + spacing, spacing):
                c.create_oval(x, y, x+1.6, y+1.6, fill="#d5dfeb", outline="", tags="dots")
        self._dot_bounds = (start_x, start_y, end_x, end_y)
        c.tag_lower("dots")

    def scroll_canvas(self, canvas, axis, *args):
        getattr(canvas, axis + "view")(*args)
        if canvas is self.canvas:
            self.draw_dots()

    def pan_canvas(self, event, canvas):
        canvas.scan_dragto(event.x, event.y, gain=1)
        if canvas is self.canvas:
            self.draw_dots()

    def draw(self, animate=False):
        if not hasattr(self, "canvas"): return
        self._measure_cache = {}
        self.ensure_layout()
        c = self.canvas
        previous = {id(b): (l, t) for b, l, t, r, bot in self.block_boxes}
        self.layout_serial = getattr(self, "layout_serial", 0) + 1
        serial = self.layout_serial
        c.delete("all")
        self._dot_bounds = None
        self.drop_indicator = None
        self.rows = []
        self.snap_zones = []
        self.block_boxes = []
        self.field_boxes = []
        z = getattr(self, "zoom", 1.0)
        max_x, max_y = max(c.winfo_width()/z, 400), max(c.winfo_height()/z, 300)
        for _, stack in segments(self.nodes):
            x, y = stack[0]["pos"]
            for b in stack:
                w, h = self.measure_block(b)
                max_x, max_y = max(max_x, x+w+100), max(max_y, y+h+100)
                y += h-4
        c.configure(scrollregion=(0, 0, int(max_x*z), int(max_y*z)))
        self.draw_dots()
        if not self.nodes:
            c.create_text(36*z, 44*z, anchor="nw", text="Start a script",
                          fill=NAVY, font=("Segoe UI", 16, "bold"))
            c.create_text(36*z, 76*z, anchor="nw", text="Choose a category, then drag a block here.",
                          fill=MUTED, font=("Segoe UI", 10))
        def poly(points, color, tag):
            rounded = round_polygon(points)
            return c.create_polygon(*[v*z for point in rounded for v in point], fill=color,
                                    outline=self.shade(color), width=max(1, z),
                                    tags=(tag,))
        def render_list(items, x, y, parent=None, key=""):
            start = y
            for i, b in enumerate(items):
                w, h = self.measure_block(b)
                kind = b["kind"]
                color = self.block_colors[self.block_specs[kind][1]]
                tag = "node" + str(id(b))
                head = 42 if kind in self.hat_kinds else 34
                has_next = kind not in CAP_BLOCKS
                head_width = max(105, 20 + sum(pw+5 for _, _, pw in self.part_layout(b)))
                drawn_width = head_width if kind in self.hat_kinds else w
                if "body" in b and kind not in self.hat_kinds:
                    # The C shape leaves a cavity for nested blocks.
                    body_h = max(25, self.measure_sequence(b["body"]))
                    other_h = max(25, self.measure_sequence(b.get("otherwise", [])))
                    pts = outline(x, y, w, head, kind in self.hat_kinds)
                    pts = pts[:len(pts)-7] + [(x+w, y+head), (x+18, y+head),
                           (x+18, y+head+body_h)]
                    if "otherwise" in b:
                        pts += [(x+w, y+head+body_h), (x+w, y+head+body_h+25),
                                (x+18, y+head+body_h+25), (x+18, y+head+body_h+25+other_h)]
                    if kind in CAP_BLOCKS:
                        pts += [(x+w, y+h-15), (x+w, y+h), (x, y+h)]
                    else:
                        pts += [(x+w, y+h-15), (x+w, y+h), (x+35, y+h),
                                (x+31, y+h+4), (x+19, y+h+4), (x+15, y+h), (x, y+h)]
                else:
                    pts = outline(x, y, drawn_width,
                                  head if kind in self.hat_kinds else h,
                                  kind in self.hat_kinds, has_next)
                poly(pts, color, tag)
                if b is self.selected:
                    c.create_rectangle(x*z-2, (y-(11 if kind in self.hat_kinds else 0))*z-2,
                                       (x+drawn_width)*z+2, (y+(head if kind in self.hat_kinds else h))*z+2,
                                       outline="#ffffff", width=2, tags=("selection", tag))
                px = x+9
                for text, key, pw in self.part_layout(b):
                    cy = y+head/2+2
                    if key:
                        c.create_oval(px*z, (cy-10)*z, (px+18)*z, (cy+10)*z, fill="#fff5df", outline="", tags=(tag,))
                        c.create_oval((px+pw-18)*z, (cy-10)*z, (px+pw)*z, (cy+10)*z, fill="#fff5df", outline="", tags=(tag,))
                        c.create_rectangle((px+9)*z, (cy-10)*z, (px+pw-9)*z, (cy+10)*z, fill="#fff5df", outline="", tags=(tag,))
                        self.field_boxes.append((b, key, px, cy-11, px+pw, cy+11))
                    c.create_text((px+(7 if key else 0))*z, cy*z, anchor="w", text=text,
                                  fill="#483629" if key else "white",
                                  font=(FONT_FAMILY, max(7, int(10*z)), "bold"), tags=(tag,))
                    px += pw+5
                self.block_boxes.append((b, x, y- (11 if kind in self.hat_kinds else 0), x+drawn_width,
                                         y+(head if kind in self.hat_kinds else h)))
                if parent is not None:
                    self.snap_zones.append((items, i, x, y, w, parent))
                if "body" in b:
                    if kind in self.hat_kinds:
                        render_list(b["body"], x, y+head-4, b, "body")
                        if not b["body"] or b["body"][-1]["kind"] not in CAP_BLOCKS:
                            self.snap_zones.append((b["body"], len(b["body"]), x, y+h, w, b))
                        y += h-4
                        if parent is not None:
                            self.snap_zones.append((items, i+1, x, y, w, parent))
                        continue
                    by = y+head
                    render_list(b["body"], x+18, by, b, "body")
                    if not b["body"] or b["body"][-1]["kind"] not in CAP_BLOCKS:
                        self.snap_zones.append((b["body"], len(b["body"]), x+18, by+body_h, w-18, b))
                    if "otherwise" in b:
                        oy = by+body_h+25
                        c.create_text((x+7)*z, (by+body_h+12)*z, anchor="w", text="else",
                                      fill="white", font=("TkDefaultFont", max(7, int(9*z)), "bold"), tags=(tag,))
                        render_list(b["otherwise"], x+18, oy, b, "otherwise")
                        if not b["otherwise"] or b["otherwise"][-1]["kind"] not in CAP_BLOCKS:
                            self.snap_zones.append((b["otherwise"], len(b["otherwise"]), x+18, oy+other_h, w-18, b))
                y += h + (8 if kind in CAP_BLOCKS and i < len(items)-1 else -4)
                if parent is not None and has_next:
                    self.snap_zones.append((items, i+1, x, y, w, parent))
            return y-start
        for start_index, stack in segments(self.nodes):
            x, y = stack[0]["pos"]
            height = render_list(stack, x, y)
            if stack[0]["kind"] not in self.hat_kinds and stack[-1]["kind"] not in CAP_BLOCKS:
                width = max(self.measure_block(block)[0] for block in stack)
                self.snap_zones.append((self.nodes, start_index+len(stack), x,
                                        y+height, width, stack[-1]))
        self.snap_zones.sort(key=lambda zone: zone[3])
        self.snap_zone_ys = [zone[3] for zone in self.snap_zones]
        node_items = {}
        for item in c.find_all():
            for tag in c.gettags(item):
                if tag.startswith("node"):
                    node_items.setdefault(tag, []).append(item)
        self.node_items = node_items
        offsets = []
        if animate:
            for b, l, t, r, bot in self.block_boxes:
                if id(b) not in previous: continue
                ox, oy = previous[id(b)]
                dx, dy = (ox-l)*z, (oy-t)*z
                if 0 < abs(dx)+abs(dy) < 400:
                    tag = "node" + str(id(b))
                    c.move(tag, dx, dy)
                    offsets.append((tag, dx, dy))
        if offsets:
            def settle(frame=1):
                if serial != self.layout_serial: return
                step = ((1-frame/10)**3 - (1-(frame-1)/10)**3)
                for tag, dx, dy in offsets: c.move(tag, dx*step, dy*step)
                if frame < 10: self.after(16, lambda: settle(frame+1))
            self.after(16, settle)
        self._measure_cache = None

    def set_zoom(self, value):
        self.zoom = max(0.5, min(1.8, value))
        self.draw()

    def cancel_drag(self):
        self.drag = None
        self.clear_drag_preview()

    def canvas_double(self, e):
        x, y = self.canvas.canvasx(e.x)/self.zoom, self.canvas.canvasy(e.y)/self.zoom
        for b, key, l, t, r, bot in reversed(self.field_boxes):
            if l <= x <= r and t <= y <= bot:
                if decode(b["fields"][key]):
                    from sensing_ui import edit_reporter
                    def apply_expr(value):
                        b["fields"][key] = value; self.selected = b; self.refresh(True)
                    edit_reporter(self, b["fields"][key], apply_expr)
                    return "break"
                from editor_choices import field_choices, VARIABLE_FIELDS
                opts = field_choices(b["kind"], key, self.nodes, b, getattr(self, "scene_objects", ()))
                if opts or key in VARIABLE_FIELDS.get(b["kind"], ()):
                    dlg = tk.Toplevel(self); dlg.title("Choose " + key); dlg.transient(self); dlg.grab_set()
                    val = tk.StringVar(value=b["fields"][key])
                    box = ttk.Combobox(dlg, textvariable=val, values=opts, width=26)
                    box.pack(padx=12, pady=12)
                    def apply_choice():
                        b["fields"][key] = val.get(); self.selected = b; dlg.destroy(); self.refresh(True)
                    ttk.Button(dlg, text="Apply", command=apply_choice).pack(pady=(0,12))
                    box.focus_set()
                    return "break"
                if key == "code":
                    dialog = tk.Toplevel(self)
                    dialog.title("Edit C++ block")
                    dialog.geometry("720x450")
                    dialog.transient(self)
                    dialog.grab_set()
                    editor = tk.Text(dialog, undo=True, wrap="none", font=("Consolas", 11))
                    editor.pack(fill="both", expand=True, padx=8, pady=8)
                    editor.insert("1.0", b["fields"][key])
                    def apply():
                        b["fields"][key] = editor.get("1.0", "end-1c")
                        self.selected = b
                        dialog.destroy()
                        self.refresh(True)
                    ttk.Button(dialog, text="Apply", command=apply).pack(pady=6)
                    return "break"
                value = simpledialog.askstring("Edit block", key.capitalize(), initialvalue=b["fields"][key], parent=self)
                if value is not None:
                    b["fields"][key] = value
                    self.selected = b
                    self.refresh(True)
                return "break"
        return "break"

    def canvas_down(self, e):
        self.canvas.focus_set()
        self.wobble_pointer = (e.x_root, e.y_root)
        z = self.zoom
        x, y = self.canvas.canvasx(e.x)/z, self.canvas.canvasy(e.y)/z
        b = next((b for b, l, t, r, bot in reversed(self.block_boxes)
                  if l <= x <= r and t <= y <= bot), None)
        if b:
            self.selected = b
            kind = "duplicate" if e.state & ALT_MASK else "block"
            self.drag = (kind, b, e.x_root, e.y_root)
            self.drag_offset = next(((x-l, y-t) for v, l, t, r, bot in reversed(self.block_boxes) if v is b), (0, 0))
            span = self.moving_range(b)
            self.drag_subtree_ids = set()
            if span:
                items, start, end = span
                def add_tree(node):
                    self.drag_subtree_ids.add(id(node))
                    for key in ("body", "otherwise"):
                        for child in node.get(key, []):
                            add_tree(child)
                for node in items[start:end]:
                    add_tree(node)
        else:
            self.selected = None
            self.drag = None
            self.drag_subtree_ids = None
        self.update_selection()
        self.inspect()

    def update_selection(self):
        c = self.canvas
        c.delete("selection")
        if self.selected is None:
            return
        box = next((entry for entry in self.block_boxes if entry[0] is self.selected), None)
        if box:
            _, left, top, right, bottom = box
            z = self.zoom
            c.create_rectangle(left*z-2, top*z-2, right*z+2, bottom*z+2,
                               outline="#ffffff", width=2,
                               tags=("selection", "node" + str(id(self.selected))))

    def hide_drag_source(self, block):
        span = self.moving_range(block)
        if not span:
            return
        items, start, end = span
        hidden = []
        def hide_tree(node):
            tag = "node" + str(id(node))
            self.canvas.itemconfigure(tag, state="hidden")
            hidden.append(tag)
            for key in ("body", "otherwise"):
                for child in node.get(key, []):
                    hide_tree(child)
        for node in items[start:end]:
            hide_tree(node)
        self.drag_hidden_tags = hidden

    def clear_drop_indicator(self):
        if getattr(self, "drop_indicator", None):
            self.canvas.delete(self.drop_indicator)
            self.drop_indicator = None

    def palette_down(self, e, kind):
        self.drag = ("palette", kind, e.x_root, e.y_root)
        self.drag_offset = (12, 12)
        self.wobble_pointer = (e.x_root, e.y_root)

    def palette_up(self, e): self.drop(e)
    def canvas_up(self, e): self.drop(e)

    def snap_target(self, x, y, b):
        best = None
        distance = 28
        zones = self.snap_zones
        low = bisect_left(self.snap_zone_ys, y-distance)
        high = bisect_right(self.snap_zone_ys, y+distance)
        moving_ids = getattr(self, "drag_subtree_ids", None)
        for items, index, sx, sy, width, parent in zones[low:high]:
            if b["kind"] in self.block_roots: continue
            vertical = abs(y-sy)
            if vertical >= distance: continue
            horizontal = max(0, sx-x, x-(sx+width))*.6
            d = vertical + horizontal
            if (d < distance and
                    (id(parent) not in moving_ids if moving_ids is not None
                     else not self.descendant(b, parent))):
                best = (items, index, sx, sy)
                distance = d
        return best

    @staticmethod
    def descendant(node, target):
        return node is target or any(VisualWorkspace.descendant(child, target)
            for key in ("body", "otherwise") for child in node.get(key, []))

    def moving_range(self, b):
        """Return the owning list and the slice carried by a drag."""
        old = self.locate(b)
        if not old: return None
        items, index = old[1], old[2]
        return items, index, self.stack_end(items, index)

    def stack_end(self, items, index):
        end = index + 1
        while end < len(items) and items[end-1]["kind"] not in CAP_BLOCKS:
            if items is self.nodes and not items[end].get("linked"):
                break
            end += 1
        return end

    def over_palette(self, x, y):
        p = self.palette_pane
        return (p.winfo_rootx() <= x < p.winfo_rootx() + p.winfo_width()
                and p.winfo_rooty() <= y < p.winfo_rooty() + p.winfo_height())

    def stack_preview(self, b):
        """Copy the rendered blocks at canvas scale, including nested bodies."""
        span = self.moving_range(b)
        if not span: return None
        items, start, end = span
        def descendants(node):
            yield node
            for key in ("body", "otherwise"):
                for child in node.get(key, []): yield from descendants(child)
        ids = []
        for node in items[start:end]:
            for child in descendants(node):
                ids.extend(self.node_items.get("node" + str(id(child)), ()))
        if not ids: return None
        bounds = self.canvas.bbox(*ids)
        if not bounds: return None
        left, top, right, bottom = bounds
        preview = tk.Canvas(self.ghost, width=max(1, right-left+4), height=max(1, bottom-top+4),
                            bg="#f5f6f8", highlightthickness=0)
        self.ghost_canvas = preview
        self.ghost_items = []
        self.ghost_origin = (0, 0)
        for ident in ids:
            kind = self.canvas.type(ident)
            if kind not in ("polygon", "rectangle", "oval", "text", "line"): continue
            coords = self.canvas.coords(ident)
            coords = [v - (left-2 if i % 2 == 0 else top-2) for i, v in enumerate(coords)]
            options = {}
            keys = (("text", "fill", "font", "anchor", "justify", "width") if kind == "text"
                    else ("fill", "outline", "width")
                    if kind == "polygon" else ("fill", "outline", "width")
                    if kind != "line" else ("fill", "width"))
            for key in keys:
                value = self.canvas.itemcget(ident, key)
                if value: options[key] = value
            preview_id = getattr(preview, "create_" + kind)(*coords, **options)
            self.ghost_items.append((preview_id, coords))
        preview.pack()
        return left, top

    def drag_motion(self, e):
        if not self.drag: return
        kind, obj, sx, sy = self.drag
        previous = getattr(self, "wobble_pointer", (sx, sy))
        delta = (e.x_root-previous[0], e.y_root-previous[1])
        self.wobble_pointer = (e.x_root, e.y_root)
        if not self.ghost and abs(e.x_root-sx)+abs(e.y_root-sy) < 7: return
        if not self.ghost:
            b = self.new_block(obj) if kind == "palette" else obj
            self.ghost = tk.Toplevel(self)
            self.ghost.overrideredirect(True)
            self.ghost.attributes("-topmost", True)
            try: self.ghost.attributes("-alpha", .9)
            except tk.TclError: pass
            bounds = self.stack_preview(b) if kind in ("block", "duplicate") else None
            if bounds:
                left, top = bounds
                self.ghost_offset = (self.canvas.canvasx(sx-self.canvas.winfo_rootx())-left+2,
                                     self.canvas.canvasy(sy-self.canvas.winfo_rooty())-top+2)
            else:
                color = self.block_colors[self.block_specs[b["kind"]][1]]
                width = min(420, max(120, self.block_font.measure(self.block_text(b)[:48])+24))
                hat = b["kind"] in self.hat_kinds
                preview = tk.Canvas(self.ghost, width=width+4, height=52 if hat else 40,
                                    bg="#f5f6f8", highlightthickness=0)
                self.ghost_canvas = preview
                self.ghost_items = []
                self.ghost_origin = (0, 0)
                points = outline(2, 12 if hat else 2, width, 34, hat,
                                 b["kind"] not in CAP_BLOCKS)
                polygon = [v for p in round_polygon(points) for v in p]
                polygon_id = preview.create_polygon(*polygon, fill=color,
                                                    outline=self.shade(color))
                text_id = preview.create_text(11, 29 if hat else 19, anchor="w",
                                              text=self.block_text(b)[:48], fill="white",
                                              font=(FONT_FAMILY, 10, "bold"))
                self.ghost_items = [(polygon_id, polygon), (text_id, [11, 29 if hat else 19])]
                preview.pack()
                self.ghost_offset = (12, 19)
            if kind == "block":
                self.hide_drag_source(obj)
        self.update_ghost_position(e.x_root-self.ghost_offset[0],
                                   e.y_root-self.ghost_offset[1])
        self.kick_wobble(*delta)
        c = self.canvas
        deleting = kind == "block" and self.over_palette(e.x_root, e.y_root)
        self.palette_hint.configure(text="Drop to delete" if deleting else "Block library",
                                    fg="#a83e4a" if deleting else NAVY)
        if deleting:
            self.clear_drop_indicator()
            return
        x, y = e.x_root-c.winfo_rootx(), e.y_root-c.winfo_rooty()
        if 0 <= x < c.winfo_width() and 0 <= y < c.winfo_height():
            if y < 24: self.scroll_canvas(c, "y", "scroll", -1, "units")
            elif y > c.winfo_height()-24: self.scroll_canvas(c, "y", "scroll", 1, "units")
            if x < 20: self.scroll_canvas(c, "x", "scroll", -1, "units")
            elif x > c.winfo_width()-20: self.scroll_canvas(c, "x", "scroll", 1, "units")
            b = self.new_block(obj) if kind == "palette" else obj
            target = self.snap_target(c.canvasx(x)/self.zoom, c.canvasy(y)/self.zoom, b)
            if target:
                _, _, tx, ty = target
                coords = (tx*self.zoom, ty*self.zoom, (tx+130)*self.zoom, ty*self.zoom)
                if self.drop_indicator:
                    c.coords(self.drop_indicator, *coords)
                else:
                    self.drop_indicator = c.create_line(*coords, fill="#65a5ff", width=5)
                return
        self.clear_drop_indicator()

    def update_ghost_position(self, x, y):
        if self.ghost:
            self.ghost.geometry(f"+{max(0,int(x))}+{max(0,int(y))}")

    def kick_wobble(self, dx, dy):
        if not getattr(self, "wobbly_blocks", False) or math.hypot(dx, dy) < 1:
            return
        self.wobble_amplitude = min(3.2, getattr(self, "wobble_amplitude", 0) +
                                   min(1.0, math.hypot(dx, dy)*.16))
        self.wobble_phase = math.atan2(dy, dx)
        if not getattr(self, "wobble_timer", None):
            self.animate_wobble()

    def animate_wobble(self):
        self.wobble_timer = None
        canvas = getattr(self, "ghost_canvas", None)
        amplitude = getattr(self, "wobble_amplitude", 0)
        if not canvas or amplitude <= .08:
            if canvas:
                for item, coords in self.ghost_items:
                    canvas.coords(item, *coords)
            self.wobble_amplitude = 0
            return
        for item, coords in self.ghost_items:
            canvas.coords(item, *wobble_coordinates(
                coords, amplitude, self.wobble_phase, self.ghost_origin))
        self.wobble_amplitude *= .82
        self.wobble_phase += .38
        self.wobble_timer = self.after(33, self.animate_wobble)

    def clear_drag_preview(self):
        if getattr(self, "wobble_timer", None):
            self.after_cancel(self.wobble_timer)
            self.wobble_timer = None
        if self.ghost:
            self.ghost.destroy()
            self.ghost = None
        self.ghost_canvas = None
        self.ghost_items = []
        self.wobble_amplitude = 0
        self.wobble_pointer = None
        for tag in getattr(self, "drag_hidden_tags", ()):
            self.canvas.itemconfigure(tag, state="normal")
        self.drag_hidden_tags = []
        self.drag_subtree_ids = None
        self.palette_hint.configure(text="Block library", fg=NAVY)
        self.clear_drop_indicator()

    def drop(self, e):
        if not self.drag: return
        kind, obj, sx, sy = self.drag
        moved = abs(e.x_root-sx)+abs(e.y_root-sy) >= 7
        self.clear_drag_preview()
        self.drag = None
        if kind == "palette" and obj in REPORTERS:
            c = self.canvas
            x = c.canvasx(e.x_root-c.winfo_rootx())/self.zoom
            y = c.canvasy(e.y_root-c.winfo_rooty())/self.zoom
            for b,key,l,t,r,bot in reversed(self.field_boxes):
                if l <= x <= r and t <= y <= bot:
                    if key not in ("value", "condition", "args", "a", "b"):
                        continue
                    b["fields"][key] = encode(reporter(obj))
                    self.selected = b; self.refresh(True)
                    return
            self.status.configure(text="Drop a reporter into a block input.")
            return
        if kind in ("block", "duplicate") and not moved: return
        if kind == "block" and self.over_palette(e.x_root, e.y_root):
            span = self.moving_range(obj)
            if span:
                items, start, end = span
                del items[start:end]
                self.selected = None
                self.refresh(True)
                self.status.configure(text="Stack deleted")
            return
        b = self.new_block(obj) if kind == "palette" else obj
        if kind == "duplicate":
            span = self.moving_range(obj)
            if not span: return
            source, start, end = span
            moving = deepcopy(source[start:end])
            b = moving[0]
        c = self.canvas
        if kind == "palette" and not moved:
            # Clicking a palette block creates an independent script in view.
            x, y = c.canvasx(c.winfo_width()/2)/self.zoom, c.canvasy(65)/self.zoom
            target = None
        else:
            x0, y0 = e.x_root-c.winfo_rootx(), e.y_root-c.winfo_rooty()
            if not (0 <= x0 < c.winfo_width() and 0 <= y0 < c.winfo_height()): return
            x, y = c.canvasx(x0)/self.zoom, c.canvasy(y0)/self.zoom
            target = self.snap_target(x, y, b)
        old = self.locate(b) if kind != "duplicate" else None
        old_root_index = old[2] if old and old[1] is self.nodes else None
        moving = moving if kind == "duplicate" else [b]
        if old:
            items, index = old[1], old[2]
            end = self.stack_end(items, index)
            moving = items[index:end]
            if target and any(self.descendant(v, target[0]) for v in moving): return
            if target and target[0] is items and index <= target[1] <= end: return
            if target and target[0] is items and target[1] > end:
                target = (target[0], target[1]-(end-index), target[2], target[3])
            del items[index:end]
            if items is self.nodes and index < len(items) and not items[index].get("linked"):
                pass
        for v in moving:
            v.pop("pos", None)
            v.pop("linked", None)
        if target:
            items, index, _, _ = target
            if items is self.nodes:
                for v in moving: v["linked"] = True
                if index == 0:
                    moving[0].pop("linked", None)
                    moving[0]["pos"] = [max(15,x), max(25,y)]
            items[index:index] = moving
        else:
            dx, dy = self.drag_offset if kind in ("block", "duplicate") else (12, 12)
            moving[0]["pos"] = [max(15, x-dx), max(25, y-dy)]
            for v in moving[1:]: v["linked"] = True
            if old_root_index is not None:
                self.nodes[old_root_index:old_root_index] = moving
            else:
                self.nodes.extend(moving)
        self.selected = b
        self.refresh(True)
