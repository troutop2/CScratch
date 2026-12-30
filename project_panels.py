"""Project-type panels, asset import and Vulkan preview for the editor."""
import base64
import json
import math
import os
import re
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
from pathlib import Path

from preview_scene import PROJECT_TYPES, IMAGE_EXT, MODEL_EXT, LIB_EXT, make_entity, render_scene
from project_support import asset_name, project_name
from scene_targets import rename_targets
from project_lifecycle import remove_entity
from font_support import FONT_FAMILY


class ProjectPanels:
    def build_project_panels(self):
        from input_bridge import InputBridge
        self.input_bridge = InputBridge(self, Path(self.temp.name)/"input.txt", lambda: self.resolution)
        self.project_dock = None
        self.preview_renderer = None
        self.preview_photo = None
        self.preview_error = None
        self.preview_timer = None
        self.preview_full = None
        self.frame_stamp = None
        self.runtime_scene = None
        self.scene_selection = None
        self.scene_drag = None
        self.scene_tree_ids = {}
        self.configure_project_panels()
        self.after(150, self.preview_poll)

    def configure_project_panels(self):
        if hasattr(self, "designer_button"):
            self.designer_button.configure(state="normal" if self.project_type == "desktop" else "disabled")
        if hasattr(self, "refresh_palette"): self.refresh_palette()
        if getattr(self, "project_dock", None):
            self.panes.forget(self.project_dock)
            self.project_dock.destroy()
            self.project_dock = None
        if self.project_type not in ("2d", "3d"):
            if hasattr(self, "designer_button"):
                self.designer_button.configure(state="normal" if self.project_type == "desktop" else "disabled")
            return
        dock = self.project_dock = ttk.Frame(self.panes, padding=6, width=340)
        self.panes.add(dock, weight=1)
        bar = ttk.Frame(dock); bar.pack(fill="x")
        ttk.Label(bar, text="Project preview", font=(FONT_FAMILY, 14, "bold")).pack(side="left")
        controls = ttk.Frame(dock); controls.pack(fill="x", pady=3)
        for title, command in (("Build", lambda: self.run(False)), ("Build & Run", self.run),
                               ("Stop", self.stop), ("Fullscreen", self.preview_fullscreen)):
            ttk.Button(controls, text=title, command=command).pack(side="left", padx=1)
        self.preview_canvas = tk.Canvas(dock, bg="#172033", height=220, highlightthickness=0)
        self.preview_canvas.pack(fill="both", expand=True, pady=5)
        self.preview_canvas.bind("<Configure>", lambda e: self.queue_preview())
        self.preview_canvas.bind("<ButtonPress-1>", self.scene_down)
        self.preview_canvas.bind("<B1-Motion>", self.scene_motion)
        self.input_bridge.attach(self.preview_canvas, lambda: getattr(self, "view_box", (0,0,1,1)))
        self.preview_canvas.bind("<ButtonRelease-1>", lambda e: setattr(self, "scene_drag", None))
        ttk.Separator(dock).pack(fill="x", pady=4)
        header = ttk.Frame(dock); header.pack(fill="x")
        ttk.Label(header, text="Project objects", font=(FONT_FAMILY, 14, "bold")).pack(side="left")
        footer = ttk.Frame(dock); footer.pack(fill="x")
        add = ttk.Menubutton(footer, text="＋ Import")
        menu = tk.Menu(add, tearoff=False)
        menu.add_command(label="Import image, model or C++ library…", command=self.import_project_item)
        menu.add_command(label="Add rectangle" if self.project_type == "2d" else "Add cube",
                         command=lambda: self.add_scene_entity("rectangle" if self.project_type == "2d" else "cube"))
        add.configure(menu=menu); add.pack(side="right")
        self.scene_tree = ttk.Treeview(dock, show="tree", height=7, selectmode="browse")
        self.scene_tree.pack(fill="both", expand=True, before=footer)
        self.scene_tree.bind("<<TreeviewSelect>>", self.scene_selected)
        self.scene_tree.bind("<Double-1>", self.scene_double)
        self.scene_tree.bind("<Button-3>", self.scene_context_menu)
        self.scene_tree.bind("<Delete>", lambda e: self.delete_scene_item())
        self.scene_inspector = ttk.Frame(dock); self.scene_inspector.pack(fill="x", pady=5, before=footer)
        self.populate_scene_tree()
        self.queue_preview()

    def populate_scene_tree(self):
        if not getattr(self, "project_dock", None): return
        tree = self.scene_tree
        tree.delete(*tree.get_children())
        self.scene_tree_ids = {}
        for group in ("Scripts", "Sprites", "Meshes", "Libraries"):
            tree.insert("", "end", iid="group_"+group, text=group, open=True)
        for name in self.workspaces:
            ident = tree.insert("group_Scripts", "end", text=name)
            self.scene_tree_ids[ident] = ("script", name)
        for name in self.files:
            ident = tree.insert("group_Libraries", "end", text=name)
            self.scene_tree_ids[ident] = ("library", name)
        for i, obj in enumerate(self.scene_objects):
            group = "Meshes" if obj.get("kind") in ("mesh", "cube") else "Sprites"
            ident = tree.insert("group_"+group, "end", text=obj["name"])
            self.scene_tree_ids[ident] = ("entity", i)
            if self.scene_selection == i: tree.selection_set(ident)

    def scene_selected(self, _event=None):
        choice = self.scene_tree.selection()
        if not choice: return
        item = self.scene_tree_ids.get(choice[0])
        if not item: return
        kind, key = item
        if kind == "script":
            self.workspace_tabs.select(self.workspace_pages[key])
            self.activate_workspace(key)
        elif kind == "entity":
            self.scene_selection = key
            obj = self.scene_objects[key]
            script = obj.get("script")
            if script in self.workspace_pages:
                self.workspace_tabs.select(self.workspace_pages[script])
                self.activate_workspace(script)
            self.show_entity_fields(key)
        elif kind == "library":
            self.scene_selection = None

    def scene_double(self, _event=None):
        choice = self.scene_tree.selection()
        item = self.scene_tree_ids.get(choice[0]) if choice else None
        if item and item[0] == "library": self.edit_library(item[1])

    def scene_context_menu(self, event):
        item = self.scene_tree.identify_row(event.y)
        if item not in self.scene_tree_ids: return
        self.scene_tree.selection_set(item)
        self.scene_tree.focus(item)
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label="Delete", command=self.delete_scene_item)
        try: menu.tk_popup(event.x_root, event.y_root)
        finally: menu.grab_release()

    def delete_scene_item(self):
        choice = self.scene_tree.selection()
        item = self.scene_tree_ids.get(choice[0]) if choice else None
        if not item: return
        kind, key = item
        if kind == "entity": self.delete_entity(key)
        elif kind == "script":
            if key == "main.cpp":
                messagebox.showinfo("Script", "main.cpp is required.", parent=self); return
            self.workspace_tabs.select(self.workspace_pages[key])
            self.activate_workspace(key)
            self.delete_workspace()
        elif kind == "library" and messagebox.askyesno("Delete file", "Delete "+key+" from this project?", parent=self):
            del self.files[key]
            self.dirty = True; self.populate_scene_tree(); self.refresh()

    def delete_entity(self, index, confirm=True):
        if not 0 <= index < len(self.scene_objects): return
        obj = self.scene_objects[index]
        script = obj.get("script")
        exclusive = script and script != "main.cpp" and not any(
            other is not obj and other.get("script") == script for other in self.scene_objects)
        message = "Delete " + obj["name"] + " from this project?"
        if exclusive: message += "\nIts attached script will also be deleted."
        message += "\nThis cannot be undone."
        if confirm and not messagebox.askyesno("Delete object", message, parent=self): return
        # Remove the page while its workspace still exists.
        if exclusive and script in self.workspace_pages:
            page = self.workspace_pages.pop(script)
            self.workspace_canvases.pop(script)
            self.workspace_tabs.forget(page); page.destroy()
            if self.active_workspace == script:
                self.activate_workspace("main.cpp")
                self.workspace_tabs.select(self.workspace_pages["main.cpp"])
        remove_entity(self.scene_objects, self.workspaces, self.files, self.assets, index)
        self.scene_selection = None
        self.dirty = True
        for widget in self.scene_inspector.winfo_children(): widget.destroy()
        self.populate_scene_tree(); self.queue_preview(); self.refresh()

    def delete_project_asset(self, name, parent):
        linked = [obj for obj in self.scene_objects if obj.get("asset") == name]
        message = "Delete " + name + " from this project?"
        if linked:
            message += "\nLinked objects and their exclusive scripts will also be deleted."
        if not messagebox.askyesno("Delete asset", message, parent=parent): return
        for index in reversed(range(len(self.scene_objects))):
            if self.scene_objects[index].get("asset") == name:
                self.delete_entity(index, confirm=False)
        self.assets.pop(name, None)
        self.dirty = True
        self.populate_scene_tree(); self.queue_preview()

    def show_entity_fields(self, index):
        for widget in self.scene_inspector.winfo_children(): widget.destroy()
        obj = self.scene_objects[index]
        values = {}
        for key in (("name","x","y","z","scale","rotation","color") if self.project_type == "3d"
                    else ("name","x","y","width","height","rotation","color")):
            row = ttk.Frame(self.scene_inspector); row.pack(fill="x", pady=1)
            ttk.Label(row, text=key.title(), width=9).pack(side="left")
            v = tk.StringVar(value=str(obj.get(key, 80 if key in ("width","height") else 0)))
            ttk.Entry(row, textvariable=v, width=14).pack(side="left", fill="x", expand=True)
            values[key] = v
        visible = tk.BooleanVar(value=obj.get("visible", True))
        ttk.Checkbutton(self.scene_inspector, text="Visible", variable=visible).pack(anchor="w")
        def apply():
            try:
                update = {k: (v.get() if k in ("name","color") else float(v.get())) for k,v in values.items()}
                update["name"] = update["name"].strip()
                if (not update["name"] or any(other is not obj and other["name"].casefold() == update["name"].casefold()
                                              for other in self.scene_objects)
                        or not all(math.isfinite(v) for v in update.values() if isinstance(v,float))):
                    raise ValueError()
                rename_targets(self.workspaces, obj["name"], update["name"])
                obj.update(update); obj["visible"] = visible.get()
                self.dirty = True; self.populate_scene_tree(); self.queue_preview()
                self.refresh()
            except ValueError: messagebox.showerror("Object", "Use a unique, nonempty name and valid numeric values.", parent=self)
        row = ttk.Frame(self.scene_inspector); row.pack(fill="x")
        ttk.Button(row, text="Apply", command=apply).pack(side="left")
        def remove():
            self.delete_entity(index)
        ttk.Button(row, text="Delete", command=remove).pack(side="right")

    def add_scene_entity(self, kind, asset="", size=None):
        name = Path(asset).stem if asset else ("Cube" if kind == "cube" else "Rectangle")
        taken = {v["name"].casefold() for v in self.scene_objects}
        base, n = name, 2
        while name.casefold() in taken: name, n = base+" "+str(n), n+1
        obj = make_entity(kind, name, asset)
        obj.update(width=size[0] if size else 80, height=size[1] if size else 80)
        # Each object gets an independent C++ workspace.
        slug = re.sub(r"[^A-Za-z0-9_]", "_", name) or "object"
        script = "objects/"+slug+".cpp"; n = 2
        while script in self.workspaces or script in self.files:
            script, n = "objects/"+slug+str(n)+".cpp", n+1
        self.workspaces[script] = {"type":"source", "blocks":[], "dependencies":[]}
        self.add_workspace_page(script)
        obj["script"] = script
        self.scene_objects.append(obj)
        self.scene_selection = len(self.scene_objects)-1
        self.dirty = True
        self.populate_scene_tree(); self.show_entity_fields(self.scene_selection); self.queue_preview()
        self.activate_workspace(script)
        self.workspace_tabs.select(self.workspace_pages[script])

    def import_project_item(self):
        paths = filedialog.askopenfilenames(parent=self, title="Import project items",
            filetypes=[("Images, models and C++", "*.png *.jpg *.jpeg *.webp *.svg *.bmp *.obj *.gltf *.glb *.h *.hpp *.cpp *.cc *.cxx"),
                       ("All files", "*")])
        for path in paths:
            p = Path(path); ext = p.suffix.lower()
            try:
                name = re.sub(r"[^A-Za-z0-9_. -]", "_", p.name)
                if ext in LIB_EXT:
                    project_name(name)
                    if name in self.files or name in self.workspaces: raise ValueError("File already exists: "+name)
                    self.files[name] = p.read_text(encoding="utf-8-sig")
                    self.dirty = True
                elif ext in IMAGE_EXT or ext in MODEL_EXT:
                    if ext in MODEL_EXT and self.project_type != "3d": raise ValueError("Models require a 3D project.")
                    if ext in IMAGE_EXT and self.project_type != "2d": raise ValueError("Images require a 2D project.")
                    dest = asset_name("assets/"+name)
                    raw = p.read_bytes()
                    if dest in self.assets and base64.b64decode(self.assets[dest]) != raw:
                        raise ValueError("A different asset already uses this name: "+dest)
                    size = None
                    if ext in IMAGE_EXT:
                        from svg_render import sprite_size
                        size = sprite_size(raw, ext)
                    # Include external binary buffers referenced by a glTF document.
                    extras = {}
                    if ext == ".gltf":
                        for buf in json.loads(raw).get("buffers", []):
                            uri = buf.get("uri", "")
                            if uri and not uri.startswith("data:"):
                                if Path(uri).name != uri: raise ValueError("Use glTF buffers beside the model.")
                                target = asset_name("assets/"+uri)
                                extras[target] = base64.b64encode((p.parent/uri).read_bytes()).decode("ascii")
                    self.assets.update(extras)
                    self.assets[dest] = base64.b64encode(raw).decode("ascii")
                    self.add_scene_entity("mesh" if ext in MODEL_EXT else "sprite", dest, size)
                else: raise ValueError("Unsupported file type: "+ext)
            except (ValueError, OSError, UnicodeError, ImportError) as e:
                messagebox.showerror("Import failed", str(e), parent=self)
        self.populate_scene_tree()

    def edit_library(self, name):
        win = tk.Toplevel(self); win.title(name); win.geometry("720x480")
        text = tk.Text(win, undo=True, wrap="none", font=("Consolas", 11))
        text.pack(fill="both", expand=True); text.insert("1.0", self.files[name])
        def save():
            self.files[name] = text.get("1.0", "end-1c"); self.dirty = True; win.destroy()
        ttk.Button(win, text="Save", command=save).pack(pady=5)

    def queue_preview(self, live=False):
        if not getattr(self, "project_dock", None): return
        if live and self.preview_timer: return
        if self.preview_timer:
            self.after_cancel(self.preview_timer)
        self.preview_timer = self.after(33 if live else 120, self.render_preview)

    def render_preview(self):
        self.preview_timer = None
        if not self.project_dock: return
        canvas = self.preview_canvas
        cw, ch = max(200, canvas.winfo_width()), max(120, canvas.winfo_height())
        rw, rh = self.resolution
        ratio = min(cw/rw, ch/rh, 1)
        w, h = max(1,int(rw*ratio)), max(1,int(rh*ratio))
        frame = self.runtime_scene or {}
        from preview_scene import frame_objects
        objects = frame_objects(self.scene_objects, frame)
        try:
            if self.preview_renderer is None:
                from vulkan_preview import VulkanPreview
                self.preview_renderer = VulkanPreview()
            rgba = render_scene(self.preview_renderer, objects, self.project_type, w, h, self.assets,
                                frame.get("background", "#202b40"), self.resolution)
            rgb = bytearray(w*h*3)
            rgb[0::3], rgb[1::3], rgb[2::3] = rgba[0::4], rgba[1::4], rgba[2::4]
            self.preview_photo = tk.PhotoImage(data=b"P6\n%d %d\n255\n" % (w,h) + rgb, format="PPM")
            canvas.delete("all")
            ox, oy = (cw-w)/2, (ch-h)/2
            canvas.create_image(ox, oy, image=self.preview_photo, anchor="nw")
            self.view_box = (ox, oy, w, h)
            self.preview_error = None
            if self.preview_full and self.preview_full.winfo_exists(): self.update_fullscreen()
        except (RuntimeError, ValueError, OSError, AttributeError, tk.TclError) as e:
            self.preview_error = str(e)
            canvas.delete("all")
            canvas.create_text(cw/2, ch/2, text="Vulkan preview unavailable\n"+str(e), fill="white", width=cw-16)

    def scene_down(self, e):
        if self.busy: return
        if self.scene_selection is None or not hasattr(self, "view_box"): return
        ox,oy,w,h = self.view_box
        obj = self.scene_objects[self.scene_selection] if self.scene_selection < len(self.scene_objects) else None
        if not obj: return
        self.scene_drag = (e.x,e.y,float(obj.get("x",0)),float(obj.get("y",0)))

    def scene_motion(self, e):
        if not self.scene_drag or self.scene_selection is None: return
        sx,sy,x,y = self.scene_drag
        obj = self.scene_objects[self.scene_selection]
        _,_,w,h = self.view_box
        if self.project_type == "2d": dx,dy = self.resolution[0]/w, self.resolution[1]/h
        else: dx = dy = max(.1, (float(obj.get("z",0))+8)/(.85*h))
        obj["x"],obj["y"] = round(x+(e.x-sx)*dx,2),round(y-(e.y-sy)*dy,2)
        self.dirty = True
        self.queue_preview()

    def preview_fullscreen(self):
        if self.preview_full and self.preview_full.winfo_exists(): return
        win = self.preview_full = tk.Toplevel(self)
        win.title("CScratch preview"); win.attributes("-fullscreen", True)
        self.full_canvas = tk.Canvas(win, bg="black", highlightthickness=0)
        self.full_canvas.pack(fill="both", expand=True)
        self.input_bridge.attach(self.full_canvas, lambda: (
            (self.full_canvas.winfo_width()-self.full_photo.width())/2,
            (self.full_canvas.winfo_height()-self.full_photo.height())/2,
            self.full_photo.width(), self.full_photo.height()) if hasattr(self, "full_photo") else (0,0,1,1))
        self.full_canvas.bind("<Configure>", lambda e: self.update_fullscreen())
        win.bind("<Escape>", lambda e: win.destroy())
        win.protocol("WM_DELETE_WINDOW", win.destroy)

    def update_fullscreen(self):
        if not self.preview_photo or not self.preview_full or not self.preview_full.winfo_exists(): return
        c = self.full_canvas
        c.delete("all")
        # Integer zoom keeps Tk independent of optional image libraries.
        factor = max(1, min(c.winfo_width()//self.preview_photo.width(), c.winfo_height()//self.preview_photo.height(), 4))
        self.full_photo = self.preview_photo.zoom(factor, factor)
        c.create_image(c.winfo_width()/2,c.winfo_height()/2,image=self.full_photo)

    def preview_poll(self):
        if getattr(self, "project_dock", None):
            path = Path(self.temp.name) / "frame.json"
            if self.busy and path.exists():
                try:
                    stamp = path.stat().st_mtime_ns
                    if stamp != self.frame_stamp:
                        frame = json.loads(path.read_text(encoding="utf-8"))
                        if isinstance(frame.get("objects"), list):
                            self.runtime_scene, self.frame_stamp = frame, stamp
                            self.queue_preview(live=True)
                except (OSError, ValueError): pass  # Writer may still be updating the frame.
            elif self.runtime_scene is not None:
                self.runtime_scene, self.frame_stamp = None, None
                self.queue_preview()
        self.after(50, self.preview_poll)

    def project_settings(self):
        win = tk.Toplevel(self); win.title("Project settings"); win.transient(self); win.grab_set()
        frame = ttk.Frame(win, padding=16); frame.pack(fill="both", expand=True)
        kind = tk.StringVar(value=self.project_type)
        ttk.Label(frame, text="Project type").pack(anchor="w")
        for key, title in PROJECT_TYPES.items():
            ttk.Radiobutton(frame, text=title, variable=kind, value=key).pack(anchor="w")
        size = [tk.StringVar(value=str(v)) for v in self.resolution]
        row = ttk.Frame(frame); row.pack(fill="x", pady=10)
        ttk.Label(row, text="Output width").pack(side="left")
        ttk.Entry(row, textvariable=size[0], width=7).pack(side="left", padx=5)
        ttk.Label(row, text="Height").pack(side="left")
        ttk.Entry(row, textvariable=size[1], width=7).pack(side="left", padx=5)
        def save():
            try:
                dims = [int(v.get()) for v in size]
                if not all(64 <= v <= 4096 for v in dims): raise ValueError()
            except ValueError:
                messagebox.showerror("Resolution", "Use dimensions from 64 to 4096.", parent=win); return
            self.project_type, self.resolution = kind.get(), dims
            self.dirty = True
            self.configure_project_panels()
            self.refresh()
            win.destroy()
        ttk.Button(frame, text="Apply", command=save).pack(anchor="e")
