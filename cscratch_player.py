"""Run a CScratch scene executable with the Vulkan preview player.

Usage: python cscratch_player.py path/to/blockcpp_app[.exe] [arguments...]
"""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox
from preview_scene import render_scene, frame_objects
from vulkan_preview import VulkanPreview
from input_bridge import InputBridge


class Player(tk.Tk):
    def __init__(self, command):
        super().__init__()
        root = Path(__file__).resolve().parent
        self.doc = json.loads((root/"cscratch_scene.json").read_text(encoding="utf-8"))
        self.root_dir = root
        self.assets = {}
        for name in self.doc.get("asset_paths", []):
            path = (root/name).resolve()
            if path.is_relative_to(root) and path.is_file():
                self.assets[name] = base64.b64encode(path.read_bytes()).decode("ascii")
        self.tmp = tempfile.TemporaryDirectory(prefix="cscratch-player-")
        self.frame = Path(self.tmp.name)/"frame.json"
        self.input_bridge = InputBridge(self, Path(self.tmp.name)/"input.txt", lambda: self.doc.get("resolution",[960,720]))
        env=os.environ.copy(); env["CSCRATCH_FRAME_PATH"]=str(self.frame); env["BLOCKCPP_ASSET_DIR"]=str(root)
        env["CSCRATCH_INPUT_PATH"]=str(self.input_bridge.path)
        self.proc=subprocess.Popen(command,env=env,cwd=root)
        self.renderer=None; self.stamp=None; self.photo=None
        self.title("CScratch player"); self.geometry("960x720")
        self.canvas=tk.Canvas(self,bg="#172033",highlightthickness=0); self.canvas.pack(fill="both",expand=True)
        self.input_bridge.attach(self.canvas)
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.after(30,self.poll)

    def poll(self):
        try:
            if self.frame.exists() and self.frame.stat().st_mtime_ns != self.stamp:
                frame=json.loads(self.frame.read_text(encoding="utf-8"))
                self.stamp=self.frame.stat().st_mtime_ns
                rw,rh=self.doc.get("resolution",[960,720])
                ratio=min(max(1,self.canvas.winfo_width())/rw,max(1,self.canvas.winfo_height())/rh,1)
                w,h=max(1,int(rw*ratio)),max(1,int(rh*ratio))
                if not self.renderer: self.renderer=VulkanPreview()
                rgba=render_scene(self.renderer,frame_objects(self.doc.get("scene_objects",[]),frame),
                    self.doc["project_type"],w,h,self.assets,frame.get("background","#202b40"),(rw,rh))
                rgb=bytearray(w*h*3); rgb[0::3],rgb[1::3],rgb[2::3]=rgba[0::4],rgba[1::4],rgba[2::4]
                self.photo=tk.PhotoImage(data=b"P6\n%d %d\n255\n"%(w,h)+rgb,format="PPM")
                self.canvas.delete("all"); self.canvas.create_image(self.canvas.winfo_width()/2,self.canvas.winfo_height()/2,image=self.photo)
        except (OSError,ValueError,RuntimeError,AttributeError) as e:
            messagebox.showerror("Vulkan player",str(e),parent=self); self.close(); return
        if self.proc.poll() is not None:
            self.close(); return
        self.after(50,self.poll)

    def close(self):
        if self.proc.poll() is None: self.proc.terminate()
        if self.renderer: self.renderer.close()
        self.destroy(); self.tmp.cleanup()


if __name__=="__main__":
    if len(sys.argv)<2: raise SystemExit("Usage: python cscratch_player.py executable [arguments...]")
    Player(sys.argv[1:]).mainloop()
