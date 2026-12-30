"""Project launcher and recent-project list."""
import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from preview_scene import PROJECT_TYPES
from ui_theme import apply_theme, FONT_FAMILY


def registry_path():
    root = os.environ.get("CSCRATCH_HOME")
    if not root:
        root = str(Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "CScratch")
    return Path(root) / "projects.json"


def recent_projects():
    try:
        paths = json.loads(registry_path().read_text(encoding="utf-8"))
        return [str(p) for p in paths if Path(p).is_file()]
    except (OSError, ValueError, TypeError): return []


def remember(path):
    path = str(Path(path).resolve())
    target = registry_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    paths = [path] + [p for p in recent_projects() if os.path.normcase(p) != os.path.normcase(path)]
    target.write_text(json.dumps(paths, indent=2), encoding="utf-8")


def new_document(kind, name):
    from blockcpp import visual_sample, make_block, configured
    if kind in ("2d", "3d"):
        tick = make_block("tick")
        shape = configured("scene_rect") if kind == "2d" else configured("scene_cube", rotation="25")
        tick["body"] = [configured("scene_clear"), shape, make_block("scene_present")]
        blocks = [tick]
    else: blocks = visual_sample()
    return {"version": 4, "name": name, "project_type": kind, "resolution": [960, 720],
            "blocks": blocks, "workspaces": {"main.cpp": {"type": "main", "blocks": blocks, "dependencies": []}},
            "files": {}, "assets": {}, "scene_objects": [], "desktop_ui": []}


class Home(tk.Tk):
    def __init__(self):
        super().__init__()
        apply_theme(self)
        self.title("CScratch — Projects")
        self.geometry("900x620")
        self.minsize(620, 420)
        self.configure(bg="#f3f6fb")
        bar = tk.Frame(self, bg="#147bc1", padx=20, pady=13)
        bar.pack(fill="x")
        try:
            im = tk.PhotoImage(file=str(Path(__file__).with_name("CScratch.png")))
            self.icon = im.subsample(max(1, max(im.width(), im.height())//34))
            self.iconphoto(True, self.icon)
            tk.Label(bar, image=self.icon, bg="#147bc1").pack(side="left", padx=(0, 8))
        except tk.TclError: pass
        tk.Label(bar, text="CScratch", font=(FONT_FAMILY, 22, "bold"), fg="white", bg="#147bc1").pack(side="left")
        body = ttk.Frame(self, padding=22)
        body.pack(fill="both", expand=True)
        top = ttk.Frame(body); top.pack(fill="x", pady=(0, 5))
        ttk.Label(top, text="Your projects", font=(FONT_FAMILY, 22, "bold")).pack(side="left")
        ttk.Button(top, text="＋ New project", command=self.new, style="Accent.TButton").pack(side="right", padx=4)
        ttk.Button(top, text="Open project", command=self.open_file).pack(side="right", padx=4)
        ttk.Label(body, text="Open a recent project or create a new workspace.",
                  style="Muted.TLabel").pack(anchor="w", pady=(0, 14))
        self.list = ttk.Treeview(body, columns=("type", "path"), show="tree headings", selectmode="browse")
        self.list.heading("#0", text="Project"); self.list.heading("type", text="Type"); self.list.heading("path", text="Location")
        self.list.column("#0", width=180); self.list.column("type", width=110); self.list.column("path", width=360)
        self.list.pack(fill="both", expand=True)
        self.list.bind("<Double-1>", lambda e: self.open_selected())
        self.list.bind("<Return>", lambda e: self.open_selected())
        open_selected = ttk.Button(body, text="Open selected", command=self.open_selected, state="disabled")
        open_selected.pack(anchor="e", pady=10)
        self.list.bind("<<TreeviewSelect>>", lambda e: open_selected.configure(
            state="normal" if self.list.selection() else "disabled"))
        self.paths = {}
        for i, path in enumerate(recent_projects()):
            try:
                doc = json.loads(Path(path).read_text(encoding="utf-8-sig"))
                kind = doc.get("project_type", "terminal")
                ident = str(i); self.paths[ident] = path
                self.list.insert("", "end", iid=ident, text=doc.get("name", Path(path).stem),
                                 values=(PROJECT_TYPES.get(kind, "Terminal app"), path))
            except (OSError, ValueError, TypeError): continue
        if not self.paths:
            ttk.Label(body, text="No recent projects yet. Choose New project to get started.",
                      style="Muted.TLabel").pack(anchor="w", before=self.list, pady=(0, 8))

    def launch(self, path):
        from blockcpp import Editor
        try: remember(path)
        except OSError: pass
        self.destroy()
        Editor(project_path=path, on_home=launch_home).mainloop()

    def open_selected(self):
        selection = self.list.selection()
        if selection: self.launch(self.paths[selection[0]])

    def open_file(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[("CScratch projects", "*.bcp.json *.json"), ("All files", "*")])
        if path: self.launch(path)

    def new(self):
        dialog = tk.Toplevel(self); dialog.title("New project"); dialog.transient(self); dialog.grab_set()
        body = ttk.Frame(dialog, padding=18); body.pack(fill="both", expand=True)
        name = tk.StringVar(value="My project"); kind = tk.StringVar(value="2d")
        ttk.Label(body, text="Project name").pack(anchor="w")
        ttk.Entry(body, textvariable=name, width=36).pack(fill="x", pady=(2, 10))
        ttk.Label(body, text="Project type").pack(anchor="w")
        for key, title in PROJECT_TYPES.items():
            ttk.Radiobutton(body, text=title, variable=kind, value=key).pack(anchor="w")
        def create():
            title = name.get().strip()
            if not title: return
            path = filedialog.asksaveasfilename(parent=dialog, defaultextension=".bcp.json",
                initialfile=title.replace("/", "_").replace("\\", "_") + ".bcp.json",
                filetypes=[("CScratch project", "*.bcp.json")])
            if not path: return
            try: Path(path).write_text(json.dumps(new_document(kind.get(), title), indent=2), encoding="utf-8")
            except OSError as e:
                messagebox.showerror("Create failed", str(e), parent=dialog); return
            dialog.destroy(); self.launch(path)
        ttk.Button(body, text="Create project", command=create).pack(anchor="e", pady=(14, 0))


def launch_home():
    Home().mainloop()
