"""Small Qt Designer .ui layout editor."""
import tkinter as tk
from tkinter import ttk, filedialog
import xml.etree.ElementTree as ET

WIDGETS = {"Label":"QLabel", "Button":"QPushButton", "Text field":"QLineEdit", "Text area":"QTextEdit"}


def qt_ui(elements, width=800, height=600):
    root = ET.Element("ui", version="4.0")
    ET.SubElement(root, "class").text = "MainWindow"
    win = ET.SubElement(root, "widget", {"class":"QWidget", "name":"MainWindow"})
    prop = ET.SubElement(win, "property", name="geometry")
    rect = ET.SubElement(prop, "rect")
    for key,value in (("x",0),("y",0),("width",width),("height",height)): ET.SubElement(rect,key).text=str(value)
    for e in elements:
        widget = ET.SubElement(win, "widget", {"class":e["class"],"name":e["name"]})
        prop = ET.SubElement(widget, "property", name="geometry"); rect=ET.SubElement(prop,"rect")
        for key in ("x","y","width","height"): ET.SubElement(rect,key).text=str(int(e[key]))
        prop=ET.SubElement(widget,"property",name="text" if e["class"] != "QTextEdit" else "plainText")
        ET.SubElement(prop,"string").text=e["text"]
    ET.SubElement(root,"resources"); ET.SubElement(root,"connections")
    return '<?xml version="1.0" encoding="UTF-8"?>\n'+ET.tostring(root,encoding="unicode")+"\n"


class DesktopDesigner:
    def __init__(self, editor):
        self.editor = editor
        self.win = tk.Toplevel(editor); self.win.title("CScratch — Qt UI designer"); self.win.geometry("900x650")
        self.selected = None; self.drag = None
        bar=ttk.Frame(self.win,padding=8); bar.pack(fill="x")
        for title, cls in WIDGETS.items():
            ttk.Button(bar,text="+ "+title,command=lambda c=cls: self.add(c)).pack(side="left",padx=2)
        ttk.Button(bar,text="Export .ui",command=self.export).pack(side="right")
        self.canvas=tk.Canvas(self.win,bg="#e8ebf1",highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<ButtonPress-1>",self.down); self.canvas.bind("<B1-Motion>",self.motion)
        self.canvas.bind("<ButtonRelease-1>",lambda e: setattr(self,"drag",None))
        bottom=ttk.Frame(self.win,padding=8); bottom.pack(fill="x")
        ttk.Label(bottom,text="Text").pack(side="left")
        self.text=tk.StringVar(); ttk.Entry(bottom,textvariable=self.text).pack(side="left",fill="x",expand=True,padx=6)
        ttk.Button(bottom,text="Apply",command=self.apply).pack(side="left")
        ttk.Button(bottom,text="Delete",command=self.delete).pack(side="left",padx=4)
        self.draw()

    def add(self, cls):
        items=self.editor.desktop_ui
        names={e["name"] for e in items}; n=1
        while cls.lower()+str(n) in names: n+=1
        items.append({"class":cls,"name":cls.lower()+str(n),"text":cls[1:],"x":40,"y":40+len(items)*25,
                      "width":160,"height":36 if cls != "QTextEdit" else 120})
        self.selected=len(items)-1; self.editor.dirty=True; self.select(); self.draw()

    def select(self):
        if self.selected is not None: self.text.set(self.editor.desktop_ui[self.selected]["text"])

    def draw(self):
        c=self.canvas; c.delete("all")
        c.create_rectangle(20,20,820,620,fill="white",outline="#8993a3")
        for i,e in enumerate(self.editor.desktop_ui):
            x,y=e["x"]+20,e["y"]+20
            c.create_rectangle(x,y,x+e["width"],y+e["height"],fill="#e2e8f1",
                               outline="#147bc1" if i==self.selected else "#9ba8b9",width=2,tags=("item"+str(i),))
            c.create_text(x+8,y+e["height"]/2,text=e["text"],anchor="w",fill="#253244",tags=("item"+str(i),))

    def down(self,e):
        self.selected=None
        for item in reversed(self.canvas.find_overlapping(e.x,e.y,e.x,e.y)):
            tags=self.canvas.gettags(item)
            if tags and tags[0].startswith("item"):
                self.selected=int(tags[0][4:]); break
        if self.selected is not None:
            obj=self.editor.desktop_ui[self.selected]; self.drag=(e.x,e.y,obj["x"],obj["y"]); self.select()
        self.draw()

    def motion(self,e):
        if self.drag is None or self.selected is None: return
        x,y,ox,oy=self.drag; obj=self.editor.desktop_ui[self.selected]
        obj["x"]=max(0,min(800-obj["width"],ox+e.x-x)); obj["y"]=max(0,min(600-obj["height"],oy+e.y-y))
        self.editor.dirty=True; self.draw()

    def apply(self):
        if self.selected is not None:
            self.editor.desktop_ui[self.selected]["text"]=self.text.get(); self.editor.dirty=True; self.draw()

    def delete(self):
        if self.selected is not None:
            self.editor.desktop_ui.pop(self.selected); self.selected=None; self.editor.dirty=True; self.draw()

    def export(self):
        path=filedialog.asksaveasfilename(parent=self.win,defaultextension=".ui",filetypes=[("Qt UI","*.ui")])
        if path:
            from pathlib import Path
            Path(path).write_text(qt_ui(self.editor.desktop_ui),encoding="utf-8")
