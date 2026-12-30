import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

from blockcpp import configured, generate_workspaces, scene_sample, uses_raylib
from desktop_designer import qt_ui
from preview_scene import frame_objects, make_entity, scene_2d_triangles, scene_triangles
from project_hub import new_document
from scene_targets import SELF, PREFIX, targets_for, resolve_blocks, rename_targets
from sensing_blocks import reporter, encode
from editor_choices import variables_at, field_choices


class ProjectPreviewTests(unittest.TestCase):
    def test_3d_template_uses_builtin_preview(self):
        blocks = scene_sample()
        self.assertFalse(uses_raylib(blocks))
        main, _, _ = generate_workspaces({"main.cpp": {"blocks": blocks}}, scene_objects=[])
        self.assertNotIn("raylib", main)
        self.assertIn("csframe::cube(", main)
        self.assertIn("csframe::present();", main)
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler: return
        import time
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.cpp").write_text(main, encoding="utf-8")
            exe = root / ("app.exe" if os.name == "nt" else "app")
            subprocess.run([compiler, "-std=c++17", str(root / "main.cpp"), "-o", str(exe)],
                           check=True, capture_output=True)
            frame = root / "frame.json"
            proc = subprocess.Popen([str(exe)], env={**os.environ, "CSCRATCH_FRAME_PATH": str(frame)})
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        doc = json.loads(frame.read_text())
                        if doc["objects"][0]["kind"] == "cube": break
                    except (OSError, ValueError, KeyError, IndexError): pass
                    time.sleep(.03)
                else: self.fail("3D template did not publish a cube")
            finally:
                proc.terminate()
                proc.wait(timeout=5)

    def test_scratch_motion_in_vulkan_object(self):
        start = configured("started")
        loop = {"kind":"sc_forever", "fields":{}, "body":[
            {"kind":"sc_waituntil", "fields":{"condition":encode(reporter("sense_mouse"))}},
            {"kind":"sc_move", "fields":{"steps":"5"}}]}
        start["body"] = [configured("scene_clear"), loop]
        objects = [dict(make_entity("rectangle", "Player"), script="objects/Player.cpp")]
        main, files, _ = generate_workspaces({"main.cpp":{"blocks":[]},
            "objects/Player.cpp":{"blocks":[start]}}, scene_objects=objects)
        self.assertIn("blockcpp::timer", files["objects/Player.cpp"])
        self.assertIn("csframe::move", files["objects/Player.cpp"])
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler: return
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"main.cpp").write_text(main, encoding="utf-8")
            (root/"object.cpp").write_text(files["objects/Player.cpp"], encoding="utf-8")
            (root/"input.txt").write_text("0 0 1 ||", encoding="utf-8")
            exe = root/("app.exe" if os.name == "nt" else "app")
            subprocess.run([compiler, "-std=c++17", str(root/"main.cpp"), str(root/"object.cpp"), "-o", str(exe)],
                           check=True, capture_output=True)
            import time
            frame = root/"frame.json"
            proc = subprocess.Popen([str(exe)], env={**os.environ, "CSCRATCH_INPUT_PATH":str(root/"input.txt"),
                                                    "CSCRATCH_FRAME_PATH":str(frame)})
            try:
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    try:
                        x = json.loads(frame.read_text())["overrides"]["Player"]["x"]
                        if x >= 10: break
                    except (OSError, ValueError, KeyError): pass
                    time.sleep(.03)
                else: self.fail("Scene loop did not publish movement")
            finally:
                proc.terminate()
                proc.wait(timeout=5)

    def test_variable_picker_and_string_alias(self):
        start = configured("started")
        read = configured("input", name="name")
        start["body"] = [configured("declare", type="str", name="name", value='""'), read,
                         configured("print", value='"Hello " + name + "!"')]
        self.assertEqual(field_choices("input", "name", [start], read), ("name",))
        self.assertEqual(variables_at([start], read), {"name":"str"})
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler: return
        with tempfile.TemporaryDirectory() as tmp:
            main, _, _ = generate_workspaces({"main.cpp":{"blocks":[start]}}, scene_objects=[])
            root = Path(tmp); (root/"main.cpp").write_text(main, encoding="utf-8")
            exe = root/("app.exe" if os.name == "nt" else "app")
            subprocess.run([compiler, "-std=c++17", str(root/"main.cpp"), "-o", str(exe)],
                           check=True, capture_output=True)
            result = subprocess.run([str(exe)], input="user\n", capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.strip(), "Hello user!")

    def test_sensing_in_object_workspace(self):
        node = reporter("op_and")
        node["fields"] = {"a":dict(reporter("sense_key"), fields={"key":"space"}),
                          "b":dict(reporter("sense_touch"), fields={"target":"mouse-pointer"})}
        tick = configured("tick")
        tick["body"] = [configured("print", value=encode(node)), configured("stop_events")]
        objects = [dict(make_entity("rectangle","Player"), script="objects/Player.cpp")]
        main, files, _ = generate_workspaces({"main.cpp":{"blocks":[]}, "objects/Player.cpp":{"blocks":[tick]}},
                                             scene_objects=objects)
        self.assertIn('csinput::touch("mouse-pointer", "Player")', files["objects/Player.cpp"])
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler: return
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/"main.cpp").write_text(main, encoding="utf-8")
            (root/"object.cpp").write_text(files["objects/Player.cpp"], encoding="utf-8")
            (root/"input.txt").write_text("0 0 1 |space|", encoding="utf-8")
            exe=root/("app.exe" if os.name == "nt" else "app")
            subprocess.run([compiler, "-std=c++17", str(root/"main.cpp"), str(root/"object.cpp"), "-o", str(exe)],
                           check=True, capture_output=True)
            result=subprocess.run([str(exe)], env={**os.environ,"CSCRATCH_INPUT_PATH":str(root/"input.txt")},
                                  capture_output=True, text=True, check=True, timeout=10)
            self.assertEqual(result.stdout.strip(), "1")

    def test_scene_targets_and_rename(self):
        a = dict(make_entity("rectangle", "Player"), script="objects/Player.cpp")
        b = dict(make_entity("rectangle", "Door"), script="objects/Door.cpp")
        c = dict(make_entity("cube", "Cube"), script="objects/Cube.cpp")
        objects = [a, b, c]
        choices = targets_for("object_set_x2d", a["script"], objects)
        self.assertEqual(choices[0][1], SELF)
        self.assertIn(("Door", PREFIX + "Door"), choices)
        self.assertNotIn(("Cube", PREFIX + "Cube"), choices)
        blocks = [configured("object_set_x2d", target=SELF, value="12"),
                  configured("object_change_y2d", target=PREFIX+"Door", value="3")]
        workspaces = {a["script"]: {"blocks": blocks}}
        rename_targets(workspaces, "Door", "Gate")
        b["name"] = "Gate"
        resolved = resolve_blocks(blocks, a["script"], objects)
        self.assertIn('set_number("Player", "x", 12)', resolved[0]["fields"]["code"])
        self.assertIn('change_number("Gate", "y", 3', resolved[1]["fields"]["code"])

    def test_project_types_and_scene_overrides(self):
        for kind in ("terminal", "2d", "3d", "desktop"):
            doc = new_document(kind, "Example")
            self.assertEqual(doc["project_type"], kind)
            self.assertIn("main.cpp", doc["workspaces"])
        scene = [make_entity("rectangle", "Box")]
        changed = frame_objects(scene, {"overrides": {"Box": {"x": 20, "visible": False}}})
        self.assertEqual(changed[0]["x"], 20)
        self.assertEqual(scene[0]["x"], 0)
        self.assertEqual(scene_2d_triangles(changed, 100, 100, (100, 100)), [])
        self.assertEqual(len(scene_2d_triangles(scene, 100, 100, (100, 100))), 2)
        self.assertTrue(scene_triangles([make_entity("cube", "Cube")], 100, 100, {}))

    def test_designer_xml(self):
        ui = qt_ui([dict(name="button1", **{"class": "QPushButton"}, text="Go",
                         x=10, y=20, width=80, height=25)])
        self.assertEqual(ET.fromstring(ui).find("widget/widget").attrib["class"], "QPushButton")

    def test_object_event_workspace(self):
        tick = configured("tick")
        tick["body"] = [configured("scene_position", name='"Box"', x="20"),
                        configured("object_set_x2d", target=SELF, value="42"),
                        configured("scene_present"), configured("stop_events")]
        workspaces = {"main.cpp": {"blocks": []}, "objects/Box.cpp": {"blocks": [tick]}}
        objects = [dict(make_entity("rectangle", "Box"), script="objects/Box.cpp")]
        main, files, _ = generate_workspaces(workspaces, scene_objects=objects)
        self.assertIn("cscratch_register_", main)
        self.assertIn('csframe::position("Box", 20', files["objects/Box.cpp"])
        compiler = shutil.which("g++") or shutil.which("clang++")
        if not compiler: return
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "objects").mkdir()
            (root / "main.cpp").write_text(main, encoding="utf-8")
            (root / "objects/Box.cpp").write_text(files["objects/Box.cpp"], encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-c", str(root / "main.cpp"),
                            "-o", str(root / "main.o")], check=True, capture_output=True)
            subprocess.run([compiler, "-std=c++17", "-c", str(root / "objects/Box.cpp"),
                            "-o", str(root / "box.o")], check=True, capture_output=True)
            exe = root / ("app.exe" if os.name == "nt" else "app")
            subprocess.run([compiler, str(root / "main.o"), str(root / "box.o"), "-o", str(exe)],
                           check=True, capture_output=True)
            frame = root / "frame.json"
            subprocess.run([str(exe)], env={**os.environ, "CSCRATCH_FRAME_PATH": str(frame)},
                           check=True, capture_output=True, timeout=10)
            self.assertEqual(json.loads(frame.read_text())["overrides"]["Box"]["x"], 42)


if __name__ == "__main__":
    unittest.main()
