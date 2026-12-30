"""Shared colors and ttk styles for the editor and project launcher."""
from tkinter import ttk

BLUE = "#147bc1"
NAVY = "#155b91"
SURFACE = "#f1f5fa"
INK = "#26394e"
MUTED = "#52677e"
CANVAS = "#f8faff"


def apply_theme(root):
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    style.configure(".", font=("Segoe UI", 10), background=SURFACE, foreground=INK)
    style.configure("TFrame", background=SURFACE)
    style.configure("TLabel", background=SURFACE, foreground=INK)
    style.configure("TButton", padding=(9, 5), background="#ffffff", bordercolor="#cbd8e5",
                    foreground=INK, relief="flat")
    style.map("TButton", background=[("active","#dcecff"),("pressed","#c8dff6")],
              foreground=[("disabled","#8291a2")])
    style.configure("Accent.TButton", background=BLUE, foreground="white", bordercolor=BLUE)
    style.map("Accent.TButton", background=[("active",NAVY),("pressed",NAVY)],
              foreground=[("disabled","#c4d3e1")])
    style.configure("TNotebook", background=SURFACE, borderwidth=0)
    style.configure("TNotebook.Tab", padding=(12, 7), background="#dfe8f2", foreground=MUTED)
    style.map("TNotebook.Tab", background=[("selected","#ffffff"),("active","#eaf3ff")],
              foreground=[("selected",NAVY)])
    style.configure("Treeview", background="#ffffff", fieldbackground="#ffffff",
                    foreground=INK, rowheight=26, bordercolor="#cbd8e5")
    style.map("Treeview", background=[("selected",BLUE)], foreground=[("selected","white")])
    style.configure("Treeview.Heading", background="#dfeaf5", foreground=INK, padding=5)
    style.configure("TLabelframe", background=SURFACE, bordercolor="#cbd8e5")
    style.configure("TLabelframe.Label", background=SURFACE, foreground=NAVY,
                    font=("Segoe UI",10,"bold"))
    style.configure("TEntry", fieldbackground="#ffffff", foreground=INK, padding=4)
    style.configure("TCombobox", fieldbackground="#ffffff", foreground=INK, padding=4)
    style.configure("Heading.TLabel", font=("Segoe UI",14,"bold"), foreground=NAVY)
    style.configure("Muted.TLabel", foreground=MUTED)
