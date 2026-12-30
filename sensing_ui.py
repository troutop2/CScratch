"""Small editor for nested reporter expressions."""
import tkinter as tk
from tkinter import ttk
from sensing_blocks import REPORTERS, reporter, choices, decode, encode, describe


def edit_reporter(parent, initial, apply, variables=(), objects=()):
    win = tk.Toplevel(parent); win.title("Block expression"); win.transient(parent)
    win.grab_set()
    kinds = list(REPORTERS)
    titles = {REPORTERS[k][0] + " · " + k: k for k in kinds}
    reverse = {v:k for k,v in titles.items()}
    node = decode(initial) or reporter("sense_key")
    selected = tk.StringVar(value=reverse[node["kind"]])
    bar = ttk.Frame(win, padding=10); bar.pack(fill="x")
    ttk.Label(bar, text="Block").pack(side="left")
    picker = ttk.Combobox(bar, textvariable=selected, values=list(titles), state="readonly", width=28)
    picker.pack(side="left", padx=8)
    body = ttk.Frame(win, padding=10); body.pack(fill="both", expand=True)
    values = {}
    def redraw(event=None):
        nonlocal values
        kind = titles[selected.get()]
        if event:
            node.clear(); node.update(reporter(kind))
        for child in body.winfo_children(): child.destroy()
        values = {}
        for key, value in node["fields"].items():
            row = ttk.Frame(body); row.pack(fill="x", pady=3)
            ttk.Label(row, text=key.title(), width=10).pack(side="left")
            var = tk.StringVar(value=describe(value) if isinstance(value,dict) else value)
            opts = choices(kind,key)
            if key == "target": opts = tuple(opts) + tuple(o["name"] for o in objects)
            if key in ("a","b") and variables: opts = tuple(variables)
            widget = ttk.Combobox(row, textvariable=var, values=opts) if opts else ttk.Entry(row, textvariable=var)
            widget.pack(side="left", fill="x", expand=True)
            values[key] = (var, value if isinstance(value,dict) else None)
            if key in ("a","b"):
                def nested(k=key, v=var):
                    for field,(value, child) in values.items():
                        if child is None: node["fields"][field] = value.get()
                    def save(expr):
                        node["fields"][k] = decode(expr)
                        redraw()
                    current = node["fields"][k]
                    edit_reporter(win, encode(current) if isinstance(current,dict) else "", save, variables, objects)
                ttk.Button(row, text="Block…", command=nested).pack(side="right", padx=3)
    def save():
        for key,(var, nested) in values.items():
            if nested is None: node["fields"][key] = var.get()
        apply(encode(node)); win.destroy()
    picker.bind("<<ComboboxSelected>>", redraw)
    redraw()
    ttk.Button(win, text="Apply", command=save).pack(anchor="e", padx=10, pady=10)
