import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import blockcpp
from blockcpp import (make_block, generate, generate_workspaces, sample, configured, event_sample,
                      graphics_sample, uses_raylib, scheduler_sample, audio_sample,
                      line_buffered_command, cmake_configure_command, cmake_runtime_paths)
from project_support import (project_name, workspace_name, workspace_dependencies, workspace_cycles,
                             asset_name, cmake_text, write_project, VULKAN_PROBE,
                             workspace_registrar_name)
from object_model import block_available
from svg_support import parse_svg, svg_document
from visual_workspace import (CAP_BLOCKS, VisualWorkspace, outline, round_polygon,
                              segments, wobble_coordinates)
from build_diagnostics import explain_build_failure
from sensing_blocks import cpp_expression, encode, reporter
from editor_choices import field_choices
from font_support import FONT_FAMILY
import scratch_features
import addon_manager
from scratch_export import ScratchExportError, write_sb3
import base64


class GeneratorTests(unittest.TestCase):
    def test_dimension_aware_objects(self):
        sprite = configured("object_def", name="Sprite", category="2D Sprite", dimension="2D")
        sprite["body"] = [configured("member", type="int", name="frames", value="4")]
        model = configured("object_def", name="Model", category="3D Model", dimension="3D")
        camera = configured("object_def", name="SceneCamera", category="Camera", dimension="3D")
        light = configured("object_def", name="KeyLight", category="Light", dimension="3D")
        table = configured("object_def", name="Records", category="Table / Data",
                           dimension="Non-spatial")
        main = [
            configured("declare", type="Sprite", name="sprite", value=""),
            configured("declare", type="Model", name="model", value=""),
            configured("declare", type="SceneCamera", name="camera", value=""),
            configured("declare", type="KeyLight", name="light", value=""),
            configured("declare", type="Records", name="records", value=""),
            configured("object_set_x2d", target="sprite", value="100"),
            configured("object_change_y2d", target="sprite", value="10"),
            configured("object_rotate2d", target="sprite", degrees="15"),
            configured("object_position3d", target="model", x="100", y="50", z="20"),
            configured("object_rotate3d", target="model", x="1", y="2", z="3"),
            configured("object_scale3d", target="model", x="2", y="2", z="2"),
            configured("object_camera_target", target="camera", x="0", y="1", z="0", fov="60"),
            configured("object_light", target="light", intensity="2", color='"blue"'),
            configured("object_table_value", target="records", index="0", value='"row"'),
        ]
        workspaces = {
            "main.cpp": {"type": "main", "blocks": main},
            "objects.hpp": {"type": "header", "blocks": [sprite, model, camera, light]},
            "records.hpp": {"type": "header", "blocks": [table]},
        }
        source, generated, _ = generate_workspaces(workspaces)
        self.assertIn('#include "objects.hpp"', source)
        self.assertIn('#include "records.hpp"', source)
        self.assertIn("class Sprite : public cscratch::Object2D", generated["objects.hpp"])
        self.assertIn("class Model : public cscratch::Object3D", generated["objects.hpp"])
        self.assertIn("class SceneCamera : public cscratch::Camera", generated["objects.hpp"])
        self.assertIn("class KeyLight : public cscratch::Light", generated["objects.hpp"])
        self.assertIn("int frames = 4;", generated["objects.hpp"])
        self.assertIn("sprite.x = 100;", source)
        self.assertIn("model.rotation_z += 3;", source)
        self.assertIn("ObjectBackend", generated["objects.hpp"])
        self.assertTrue(block_available("object_position3d", "3D Model"))
        self.assertFalse(block_available("object_position3d", "2D Sprite"))
        self.assertTrue(block_available("object_audio", "Audio Source"))
        self.assertFalse(block_available("object_audio", "3D Model"))
        self.assertTrue(block_available("object_light", "Light"))
        self.assertFalse(block_available("object_light", "3D Model"))

        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler:
            with tempfile.TemporaryDirectory() as folder:
                write_project(folder, source, generated, False)
                executable = os.path.join(folder, "program")
                subprocess.run([compiler, "-std=c++17", os.path.join(folder, "main.cpp"),
                                "-o", executable], check=True, capture_output=True)
                subprocess.run([executable], check=True, capture_output=True, timeout=10)

    def test_graphics_blocks(self):
        nodes = graphics_sample()
        self.assertTrue(uses_raylib(nodes))
        source = generate(nodes)
        self.assertIn("#include <raylib.h>", source)
        self.assertIn("blockcppButton(", source)
        self.assertIn("CloseWindow();", source)
        self.assertIn("find_package(raylib CONFIG REQUIRED)", cmake_text({}, raylib=True))
        self.assertIn("blockcppTone", generate(audio_sample()))
        audio = generate([
            configured("sound_volume", name="effect", volume="0.4f"),
            configured("sound_pitch", name="effect", pitch="1.2f"),
            configured("sound_pan", name="effect", pan="0.25f"),
            configured("sound_pause", name="effect"),
            configured("sound_resume", name="effect"),
            configured("music_stop", name="track"),
            configured("music_pitch", name="track", pitch="0.8f"),
            configured("music_pan", name="track", pan="0.75f"),
            configured("music_loop", name="track", looping="false"),
        ])
        for call in ("SetSoundVolume(effect, 0.4f);", "SetSoundPitch(effect, 1.2f);",
                     "SetSoundPan(effect, 0.25f);", "PauseSound(effect);", "ResumeSound(effect);",
                     "StopMusicStream(track);", "SetMusicPitch(track, 0.8f);",
                     "SetMusicPan(track, 0.75f);", "SetMusicLooping(track, false);"):
            self.assertIn(call, audio)

    def test_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            write_project(folder, generate([]), {}, False,
                          assets={"audio/click.wav": base64.b64encode(b"sample").decode("ascii"),
                                  "graphics/shape.svg": base64.b64encode(b"<svg/>").decode("ascii")})
            with open(os.path.join(folder, "audio", "click.wav"), "rb") as f:
                self.assertEqual(f.read(), b"sample")
            with open(os.path.join(folder, "graphics", "shape.svg"), "rb") as f:
                self.assertEqual(f.read(), b"<svg/>")
        with self.assertRaises(ValueError): asset_name("../bad.wav")

    def test_svg_import_export(self):
        elements = parse_svg(
            '<svg viewBox="0 0 100 50"><g fill="#ff0000" stroke="#000000" '
            'stroke-width="2"><rect x="10" y="5" width="30" height="20"/>'
            '<circle cx="70" cy="25" r="10"/></g><line x1="0" y1="0" '
            'x2="100" y2="50" stroke="blue"/></svg>')
        self.assertEqual([shape["kind"] for shape in elements], ["rect", "ellipse", "line"])
        self.assertEqual(elements[0]["fill"], "#ff0000")
        self.assertEqual(elements[1]["stroke_width"], 12.8)
        restored = parse_svg(svg_document(elements))
        self.assertEqual([shape["kind"] for shape in restored], ["rect", "ellipse", "line"])
        with self.assertRaisesRegex(ValueError, "transforms"):
            parse_svg('<svg><g transform="translate(2 3)"/></svg>')

    def test_block_connector_shapes(self):
        hat = outline(0, 0, 100, 34, hat=True)
        regular = outline(0, 0, 100, 34)
        cap = outline(0, 0, 100, 34, bottom=False)
        self.assertTrue(any(y < 0 for _, y in hat))
        self.assertTrue(any(y > 34 for _, y in hat))
        self.assertTrue(any(y > 34 for _, y in regular))
        self.assertFalse(any(y > 34 for _, y in cap))
        self.assertTrue({"stop_events", "return", "break", "continue",
                         "forever", "sc_forever"} <= CAP_BLOCKS)
        stacks = segments([
            {"kind": "print"},
            {"kind": "return", "linked": True},
            {"kind": "print", "linked": True},
            {"kind": "sc_forever", "linked": True},
            {"kind": "print", "linked": True},
        ])
        self.assertEqual([[block["kind"] for block in stack] for _, stack in stacks],
                         [["print", "return"], ["print", "sc_forever"], ["print"]])

    def test_round_polygon_rounds_vertices_without_smoothing_edges(self):
        rounded = round_polygon([(0, 0), (100, 0), (100, 40), (0, 40)])
        self.assertEqual(len(rounded), 12)
        self.assertAlmostEqual(min(x for x, _ in rounded), 0)
        self.assertAlmostEqual(max(x for x, _ in rounded), 100)
        self.assertTrue(any(0 < x < 100 and y == 0 for x, y in rounded))
        self.assertEqual(round_polygon([(1, 2), (3, 4)]), [(1, 2), (3, 4)])

    def test_workspace_dots_are_limited_to_viewport(self):
        class Canvas:
            def __init__(self):
                self.offset = (0, 0)
                self.dots = []
                self.redraws = 0
            def winfo_width(self): return 800
            def winfo_height(self): return 600
            def canvasx(self, value): return self.offset[0] + value
            def canvasy(self, value): return self.offset[1] + value
            def delete(self, _tag):
                self.redraws += 1
                self.dots.clear()
            def create_oval(self, *args, **kwargs): self.dots.append(args)
            def tag_lower(self, _tag): pass

        workspace = VisualWorkspace.__new__(VisualWorkspace)
        workspace.canvas = Canvas()
        workspace.zoom = 1.0
        workspace.draw_dots()
        first_count = len(workspace.canvas.dots)
        self.assertLessEqual(first_count, 2500)
        workspace.canvas.offset = (20, 20)
        workspace.draw_dots()
        self.assertEqual(workspace.canvas.redraws, 1)
        workspace.canvas.offset = (24000, 12000)
        workspace.draw_dots()
        self.assertLessEqual(len(workspace.canvas.dots), 2500)

    def test_wobbly_block_coordinates(self):
        coords = [10, 10, 30, 30]
        self.assertEqual(wobble_coordinates(coords, 0, 1.2), coords)
        self.assertNotEqual(wobble_coordinates(coords, 2, 1.2), coords)

    def test_build_failure_helper(self):
        vulkan = explain_build_failure(
            "-- Check for working CXX compiler: /usr/bin/c++ - skipped\n"
            "CMake Error at /usr/share/cmake/Modules/FindPackageHandleStandardArgs.cmake:233 (message):\n"
            "  Could NOT find Vulkan (missing: Vulkan_LIBRARY Vulkan_INCLUDE_DIR)\n")
        self.assertIn("Vulkan development files are missing", vulkan)
        if os.name == "nt":
            self.assertIn("Install the Vulkan SDK", vulkan)
        else:
            self.assertIn("libvulkan-dev", vulkan)
        syntax = explain_build_failure("main.cpp:12:8: error: expected ';' before '}' token")
        self.assertIn("main.cpp:12", syntax)
        self.assertIn("invalid C++ syntax", syntax)

    def test_scratch_reporter_runtime_detection(self):
        class DummyEditor:
            def build_ui(self): pass
            def block_parts(self, block): return []

        app = SimpleNamespace(
            COLORS={}, RAY_BLOCKS={}, SPECS={}, Editor=DummyEditor,
            emit=lambda nodes, depth=1: [],
            generate=lambda nodes, main_signature="int main()":
                '#include <iostream>\n\nint main() {\n'
                '    if (csinput::key("w")) {}\n'
                '    blockcpp::run();\n    return 0;\n}',
            generate_translation_unit=lambda nodes, main_signature="int main()", extra_includes=():
                '#include <iostream>\nvoid f() { csinput::key("w"); }\n',
            label=lambda block: block["kind"],
            uses_raylib=lambda nodes: False,
        )
        scratch_features.install(app)
        node = {"kind": "print", "fields": {"value": encode(reporter("op_random"))}}
        generated = app.generate([node])
        self.assertIn("namespace sc", generated)
        self.assertIn('sc::keyDown("w")', generated)
        self.assertNotIn("csinput::key", generated)
        translation_unit = app.generate_translation_unit([node], None)
        self.assertIn('sc::keyDown("w")', translation_unit)
        self.assertNotIn("csinput::key", translation_unit)

    def test_workspace_registrar_uses_raylib_keyboard_input(self):
        class DummyEditor:
            def build_ui(self): pass
            def block_parts(self, block): return []

        filename = "objects/player.cpp"
        registrar = workspace_registrar_name(filename)
        app = SimpleNamespace(
            COLORS={}, RAY_BLOCKS={}, SPECS={}, Editor=DummyEditor, emit=lambda nodes, depth=1: [],
            generate=lambda nodes: "", generate_translation_unit=lambda *args: "",
            generate_workspaces=lambda workspaces, *args, **kwargs:
                ("", {filename: 'void ' + registrar + '() { if (csinput::key("w")) {} }'}, []),
            label=lambda block: block["kind"], uses_raylib=lambda nodes: False,
            cpp_string=lambda value: json.dumps(value))
        scratch_features.install(app)
        workspaces = {filename: {"blocks": [
            {"kind": "sc_goto", "fields": {"x": "0", "y": "0"}}]}}
        sprites = [{"kind": "sprite", "script": filename, "asset": "assets/player.png"}]
        _, generated, _ = app.generate_workspaces(workspaces, scene_objects=sprites)
        self.assertIn('sc::keyDown("w")', generated[filename])
        self.assertNotIn("csinput::key", generated[filename])
        self.assertIn('sc::loadCostume("assets/player.png");', generated[filename])

    def test_builtin_forever_yields_to_scratch_renderer(self):
        class DummyEditor:
            def build_ui(self): pass
            def block_parts(self, block): return []

        def emit(nodes, depth=1):
            lines = []
            pad = "    " * depth
            for block in nodes:
                if block["kind"] == "forever":
                    lines.extend((pad + "while (true) {", *emit(block["body"], depth + 1),
                                  pad + "}"))
                else:
                    lines.append(pad + "work();")
            return lines

        app = SimpleNamespace(
            COLORS={}, RAY_BLOCKS={}, SPECS={}, Editor=DummyEditor, emit=emit,
            generate=lambda nodes: "", generate_translation_unit=lambda *args: "",
            label=lambda block: block["kind"], uses_raylib=lambda nodes: False,
            cpp_string=blockcpp.cpp_string)
        scratch_features.install(app)
        loop = {"kind": "forever", "fields": {},
                "body": [{"kind": "sc_move", "fields": {"steps": "1"}}]}
        generated = app.emit([loop])
        self.assertIn('blockcpp::timer("scratch_forever_', generated[0])
        self.assertIn(", 60, [=]() mutable {", generated[0])
        self.assertEqual(generated[-2], "        sc::step();")

    def test_project_main_starts_object_and_schedules_forever_ticks(self):
        class DummyEditor:
            def build_ui(self): pass
            def block_parts(self, block): return []

        app = SimpleNamespace(
            COLORS={}, RAY_BLOCKS={}, SPECS={}, Editor=DummyEditor,
            emit=blockcpp.emit, generate=blockcpp.generate,
            generate_translation_unit=blockcpp.generate_translation_unit,
            generate_workspaces=blockcpp.generate_workspaces,
            label=blockcpp.label, uses_raylib=blockcpp.uses_raylib,
            cpp_string=blockcpp.cpp_string)
        scratch_features.install(app)
        started = configured("started")
        forever = configured("forever")
        forever["body"] = [{"kind": "sc_move", "fields": {"steps": "1"}, "body": []}]
        started["body"] = [forever]
        filename = "objects/melonport.cpp"
        ignored_filename = "objects/ignored.cpp"
        project = {
            "main.cpp": {"type": "main", "blocks": [
                configured("include_script", script=filename)]},
            filename: {"type": "source", "blocks": [started]},
            ignored_filename: {"type": "source", "blocks": [configured("started")]},
        }
        project[ignored_filename]["blocks"][0]["body"] = [
            configured("print", value='"not included"')]
        objects = [{"kind": "sprite", "name": "melonport", "asset": "assets/melonport.png",
                    "script": filename}]

        with patch.object(blockcpp, "emit", app.emit), \
                patch.object(blockcpp, "generate", app.generate), \
                patch.object(blockcpp, "generate_translation_unit", app.generate_translation_unit):
            main, generated, cycles = app.generate_workspaces(project, scene_objects=objects)

        registrar = workspace_registrar_name(filename)
        ignored_registrar = workspace_registrar_name(ignored_filename)
        self.assertEqual(cycles, [])
        self.assertLess(main.index(registrar + "();"), main.index("blockcpp::run();"))
        self.assertNotIn(ignored_registrar + "();", main)
        self.assertIn("int main()", main)
        self.assertIn("blockcpp::timer(", generated[filename])
        self.assertIn(", 60, [=]() mutable {", generated[filename])
        self.assertIn("csframe::present();", generated[filename])
        self.assertNotIn("while (true)", generated[filename])
        self.assertEqual(field_choices(
            "include_script", "script", [], {}, workspaces=project),
            (filename, ignored_filename))

    def test_include_script_requires_a_startable_source_workspace(self):
        project = {
            "main.cpp": {"type": "main", "blocks": [
                configured("include_script", script="objects/missing.cpp")]},
        }
        with self.assertRaisesRegex(ValueError, "has no startup/event handler"):
            generate_workspaces(project)

    def test_scratch_editor_keeps_build_command_options(self):
        class DummyEditor:
            def block_parts(self, block): return []
            def execute_command(self, command, cwd, data=None, env=None,
                                interactive=False, diagnose=False):
                return interactive, diagnose

        app = SimpleNamespace(Editor=DummyEditor, SPECS={})
        scratch_features.fix_editor(app)
        self.assertEqual(app.Editor().execute_command([], ".", interactive=True, diagnose=True),
                         (True, True))

    def test_comic_sans_ui_font(self):
        self.assertEqual(FONT_FAMILY, "Comic Sans MS")

    def test_cmake_output_is_line_buffered_when_supported(self):
        command = ["cmake", "-S", "src"]
        if os.name == "nt":
            self.assertEqual(line_buffered_command(command), command)
        else:
            with patch("blockcpp.shutil.which", return_value="/usr/bin/stdbuf"):
                self.assertEqual(line_buffered_command(command),
                                 ["/usr/bin/stdbuf", "-oL", "-eL", *command])

    def test_cmake_runtime_paths_include_debug_and_release_dlls(self):
        with tempfile.TemporaryDirectory() as folder:
            prefix = Path(folder)
            (prefix / "debug" / "bin").mkdir(parents=True)
            (prefix / "bin").mkdir()
            self.assertEqual(cmake_runtime_paths(str(prefix)),
                             [str(prefix / "debug" / "bin"), str(prefix / "bin")])

    def test_cmake_configure_command_passes_package_prefix(self):
        command = cmake_configure_command(
            "cmake", "source", "build", "Debug", r"C:\raylib;C:\other")
        self.assertEqual(command, [
            "cmake", "-S", "source", "-B", "build", "-DCMAKE_BUILD_TYPE=Debug",
            r"-DCMAKE_PREFIX_PATH=C:\raylib;C:\other"])

    def test_scratch_random_and_join_reporters(self):
        self.assertEqual(cpp_expression(reporter("op_random")), "sc::random(1, 10)")
        self.assertEqual(cpp_expression(reporter("op_join")), 'sc::join("hello ", "world")')

    def test_json_addon_registration(self):
        manifest = {
            "id": "helpers",
            "colors": {"Helpers": "#546E7A"},
            "blocks": [{"kind": "log", "title": "Log value", "category": "Helpers",
                        "fields": {"value": '"hello"'}, "cpp": "std::cout << {value};"}],
        }
        app = SimpleNamespace(SPECS={}, RAY_BLOCKS={}, COLORS={})
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "helpers.json")
            with open(path, "w", encoding="utf-8") as stream:
                json.dump(manifest, stream)
            installed, failures = addon_manager.install(app, [folder])
        self.assertEqual(installed, ["helpers"])
        self.assertEqual(failures, [])
        self.assertIn("addon_helpers_log", app.SPECS)
        self.assertEqual(app.RAY_BLOCKS["addon_helpers_log"][3], "std::cout << {value};")

    def test_scratch_3_export_archive(self):
        project = {
            "main.cpp": {"blocks": [{
                "kind": "started", "fields": {}, "pos": [45, 25],
                "body": [
                    {"kind": "sc_move", "fields": {"steps": "10"}},
                    {"kind": "sc_forever", "fields": {}, "body": [
                        {"kind": "sc_wait", "fields": {"secs": "1"}}]},
                ],
            }]},
        }
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "project.sb3")
            write_sb3(path, project)
            with zipfile.ZipFile(path) as archive:
                document = json.loads(archive.read("project.json"))
                stage = document["targets"][0]
                blocks = stage["blocks"]
                hat = next(block_id for block_id, block in blocks.items()
                           if block["opcode"] == "event_whenflagclicked")
                move = blocks[hat]["next"]
                loop = blocks[move]["next"]
                wait = blocks[loop]["inputs"]["SUBSTACK"][1]
                self.assertEqual(blocks[move]["opcode"], "motion_movesteps")
                self.assertEqual(blocks[loop]["opcode"], "control_forever")
                self.assertEqual(blocks[wait]["opcode"], "control_wait")
                self.assertEqual(blocks[wait]["parent"], loop)
                for block_id, block in blocks.items():
                    if block["next"]:
                        self.assertEqual(blocks[block["next"]]["parent"], block_id)
                    for value in block["inputs"].values():
                        if value[0] == 2 and value[1]:
                            self.assertEqual(blocks[value[1]]["parent"], block_id)
                self.assertIn("project.json", archive.namelist())

    def test_scratch_3_export_rejects_cpp_only_blocks(self):
        with self.assertRaisesRegex(ScratchExportError, "not supported"):
            write_sb3("unused.sb3", {
                "main.cpp": {"blocks": [{"kind": "raw", "fields": {"code": "int x;"}}]}
            })

    def test_multi_file_workspaces(self):
        player = configured("class_def", name="Player")
        public = configured("access", level="public")
        public["body"] = [configured("method_decl", type="void", name="jump")]
        private = configured("access", level="private")
        private["body"] = [configured("member", type="int", name="health", value="100")]
        player["body"] = [public, private]
        base = configured("class_def", name="Base")
        player["fields"]["inherits"] = "public Base"
        implementation = configured("method_impl", type="void", class_name="Player", name="jump")
        implementation["body"] = [configured("print", value='"jumped"')]
        explicit_include = configured("include", header="player.hpp")
        main = [configured("declare", type="Player", name="player", value=""),
                configured("call", name="player.jump", args="")]
        workspaces = {
            "main.cpp": {"type": "main", "blocks": main},
            "player.hpp": {"type": "header", "blocks": [player]},
            "player.cpp": {"type": "source", "blocks": [explicit_include, implementation]},
            "base.hpp": {"type": "header", "blocks": [base]},
            "unused.hpp": {"type": "header", "blocks": [configured("class_def", name="Unused")]},
        }
        dependencies = workspace_dependencies(workspaces)
        self.assertEqual(dependencies["main.cpp"], ["player.hpp"])
        self.assertEqual(dependencies["player.cpp"], ["player.hpp"])
        self.assertEqual(dependencies["player.hpp"], ["base.hpp"])
        main_source, generated, cycles = generate_workspaces(workspaces)
        self.assertIn('#include "player.hpp"', main_source)
        self.assertNotIn("unused.hpp", main_source)
        self.assertIn("#pragma once", generated["player.hpp"])
        self.assertIn("void jump();", generated["player.hpp"])
        self.assertIn("int health = 100;", generated["player.hpp"])
        self.assertIn("void Player::jump()", generated["player.cpp"])
        self.assertEqual(generated["player.cpp"].count('#include "player.hpp"'), 1)
        self.assertEqual(cycles, [])
        self.assertEqual(workspace_name("player.hpp"), "player.hpp")
        with self.assertRaises(ValueError):
            workspace_name("player.txt")

        with tempfile.TemporaryDirectory() as folder:
            write_project(folder, main_source, generated, False)
            with open(os.path.join(folder, "CMakeLists.txt"), encoding="utf-8") as source:
                self.assertIn('"player.cpp"', source.read())
            compiler = shutil.which("g++") or shutil.which("clang++")
            if compiler:
                exe = os.path.join(folder, "program")
                subprocess.run([compiler, "-std=c++17", os.path.join(folder, "main.cpp"),
                                os.path.join(folder, "player.cpp"), "-o", exe],
                               check=True, capture_output=True)
                result = subprocess.run([exe], check=True, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.stdout.splitlines(), ["jumped"])

        cyclic = {"a.hpp": {"blocks": []}, "b.hpp": {"blocks": []}}
        self.assertEqual(workspace_cycles({"a.hpp": ["b.hpp"], "b.hpp": ["a.hpp"]}, cyclic),
                         [["a.hpp", "b.hpp", "a.hpp"]])

    @unittest.skipUnless(shutil.which("g++") or shutil.which("clang++"), "Compiler unavailable")
    def test_event_runtime(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        start = make_block("started")
        start["body"] = [configured("send", name="list", value="std::vector<int>{3, 7}")]
        receive = configured("receiver", name="list", payload="payload")
        receive["body"] = [configured("unpack", type="std::vector<int>", name="values"),
                           configured("print", value="values[1]"), make_block("stop_events")]
        scheduler = scheduler_sample()
        next(b for b in scheduler if b["kind"] == "timer")["fields"]["rate"] = "1000"
        for nodes, expected in (([start, receive], ["7"]),
                                (event_sample(), ["Event demo started"] + [str(i) for i in range(1, 11)]),
                                (scheduler, ["Completed task " + str(i) for i in range(1, 4)])):
            with tempfile.TemporaryDirectory() as folder:
                src = os.path.join(folder, "main.cpp")
                exe = os.path.join(folder, "program.exe" if os.name == "nt" else "program")
                with open(src, "w", encoding="utf-8") as f: f.write(generate(nodes))
                cmd = [compiler, "-std=c++17", src, "-o", exe]
                if os.name != "nt": cmd.append("-pthread")
                subprocess.run(cmd, check=True, capture_output=True)
                result = subprocess.run([exe], check=True, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.stdout.splitlines(), expected)

    def test_project_files(self):
        with tempfile.TemporaryDirectory() as folder:
            write_project(folder, generate(sample()), {"src/app.cpp": "int f() { return 1; }"}, True)
            with open(os.path.join(folder, "CMakeLists.txt"), encoding="utf-8") as f:
                cmake = f.read()
            self.assertIn("Vulkan::Vulkan", cmake)
            self.assertIn("src/app.cpp", cmake)
            self.assertTrue(os.path.isfile(os.path.join(folder, "src", "app.cpp")))
        for name in ("../bad.cpp", "/bad.cpp", "main.cpp", "a;bad.cpp"):
            with self.assertRaises(ValueError): project_name(name)

    def test_vulkan_shader_configuration(self):
        self.assertIn("glslc", cmake_text({"shaders/basic.vert": ""}, True))
        self.assertIn("vkCreateInstance", VULKAN_PROBE)
        self.assertIn('instance.\\n"', VULKAN_PROBE)

    @unittest.skipUnless(shutil.which("cmake") and (shutil.which("g++") or shutil.which("clang++")),
                         "CMake and compiler required")
    def test_multifile_build(self):
        with tempfile.TemporaryDirectory() as folder:
            src, build = os.path.join(folder, "src"), os.path.join(folder, "build")
            write_project(src, '#include "app.hpp"\nint main() { return answer() == 42 ? 0 : 1; }\n',
                          {"app.hpp": "int answer();", "app.cpp": '#include "app.hpp"\nint answer() { return 42; }'}, False)
            compiler = shutil.which("g++") or shutil.which("clang++")
            args = ["cmake", "-S", src, "-B", build, "-DCMAKE_BUILD_TYPE=Debug"]
            if os.name != "nt": args.append("-DCMAKE_CXX_COMPILER=" + compiler)
            subprocess.run(args, check=True, capture_output=True)
            subprocess.run(["cmake", "--build", build, "--config", "Debug"], check=True, capture_output=True)
            exe = "blockcpp_app.exe" if os.name == "nt" else "blockcpp_app"
            candidates = [os.path.join(build, "bin", exe), os.path.join(build, "bin", "Debug", exe)]
            subprocess.run([next(p for p in candidates if os.path.isfile(p))], check=True)

    def test_sample(self):
        code = generate(sample())
        self.assertIn("int main()", code)
        self.assertIn("for (int i = 0; i < 5; ++i)", code)
        self.assertIn('std::cout << "Count: " << i', code)

    def test_nested_and_function(self):
        fn = make_block("function")
        fn["body"] = [make_block("print")]
        branch = make_block("else")
        branch["body"] = [make_block("call")]
        branch["otherwise"] = [make_block("print")]
        code = generate([fn, branch])
        self.assertIn("void work()", code)
        self.assertIn("} else {", code)
        self.assertIn("work();", code)

    @unittest.skipUnless(shutil.which("g++") or shutil.which("clang++"), "Compiler unavailable")
    def test_compile_and_run(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as folder:
            src = os.path.join(folder, "main.cpp")
            exe = os.path.join(folder, "program.exe" if os.name == "nt" else "program")
            with open(src, "w", encoding="utf-8") as f:
                f.write(generate(sample()))
            subprocess.run([compiler, "-std=c++17", src, "-o", exe], check=True, capture_output=True)
            result = subprocess.run([exe], check=True, capture_output=True, text=True)
            self.assertEqual(result.stdout.splitlines(), ["Hello, world!"] + ["Count: " + str(i) for i in range(5)])


if __name__ == "__main__":
    unittest.main()
