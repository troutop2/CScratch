import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import re
import base64
import codecs
import locale
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from project_support import project_name, asset_name, write_project, VULKAN_PROBE
from project_support import (workspace_name, workspace_type, workspace_dependencies,
                             workspace_cycles, workspace_registrar_name)
from build_diagnostics import explain_build_failure
from scratch_export import ScratchExportError, write_sb3
from event_runtime import RUNTIME
from visual_workspace import VisualWorkspace
from ray_blocks import RAY_BLOCKS, BUTTON_FIELDS, BUTTON_HELPER, TEXT_HELPER, ASSET_HELPER, TONE_HELPER
from vector_editor import VectorEditor
from object_model import (BLOCK_DIMENSIONS, OBJECT_CATEGORIES, OBJECT_PREAMBLE, block_available,
                          object_declaration, object_statement)
from scene_blocks import SCENE_BLOCKS, SCENE_RUNTIME
from scene_targets import SELF, PREFIX, targets_for, resolve_blocks
from sensing_blocks import REPORTERS, SENSING_RUNTIME, decode
from sensing_ui import edit_reporter
from editor_choices import field_choices, variables_at, VARIABLE_FIELDS
from ui_theme import apply_theme, BLUE, NAVY, CANVAS
from font_support import FONT_FAMILY
from project_panels import ProjectPanels
from preview_scene import PROJECT_TYPES
from desktop_designer import DesktopDesigner, qt_ui

# Fields are editable C++ expressions or text. Bodies contain nested blocks.


def line_buffered_command(command):
    if os.name != "nt":
        stdbuf = shutil.which("stdbuf")
        if stdbuf:
            return [stdbuf, "-oL", "-eL", *command]
    return command


def cmake_configure_command(cmake, source, build, build_type, prefix_path=""):
    command = [cmake, "-S", str(source), "-B", str(build),
               "-DCMAKE_BUILD_TYPE=" + build_type]
    if prefix_path:
        command.append("-DCMAKE_PREFIX_PATH=" + prefix_path)
    return command


def cmake_runtime_paths(prefixes):
    directories = []
    for prefix in prefixes.split(os.pathsep):
        if not prefix:
            continue
        for relative in ("debug/bin", "bin"):
            directory = Path(prefix) / relative
            if directory.is_dir():
                directories.append(str(directory))
    return directories


SPECS = {
    "started": ("When program started", "Events", {}, True),
    "ended": ("When program ends", "Events", {}, True),
    "tick": ("Every tick (60/s)", "Events", {}, True),
    "timer": ("Named timer", "Events", {"name": "update", "rate": "10"}, True),
    "receiver": ("When signal received", "Events", {"name": "message", "payload": "payload"}, True),
    "include_script": ("Include script", "Events", {"script": "objects/melonport.cpp"}, False),
    "send": ("Send signal", "Events", {"name": "message", "value": "42"}, False),
    "timer_enable": ("Set timer enabled", "Events", {"name": "update", "enabled": "true"}, False),
    "stop_events": ("Stop event loop", "Events", {}, False),
    "unpack": ("Read signal value", "Events", {"type": "int", "name": "value", "payload": "payload"}, False),
    "if_payload": ("If payload has type", "Events", {"type": "int", "name": "value", "payload": "payload"}, True),
    "text_append": ("Append text", "Text & Data", {"name": "text", "value": '"hello"'}, False),
    "getline": ("Read line", "Text & Data", {"stream": "std::cin", "name": "text"}, False),
    "push": ("Add list item", "Text & Data", {"list": "items", "value": "42"}, False),
    "erase": ("Remove list item", "Text & Data", {"list": "items", "index": "0"}, False),
    "file_open": ("Open text file", "Text & Data", {"name": "file", "path": '"notes.txt"', "mode": "std::ios::out"}, False),
    "file_write": ("Write text", "Text & Data", {"stream": "file", "value": "text"}, False),
    "print": ("Print", "Output", {"value": '"Hello, world!"'}, False),
    "input": ("Read input", "Output", {"name": "name"}, False),
    "declare": ("Declare variable", "Variables", {"type": "int", "name": "count", "value": "0"}, False),
    "assign": ("Set variable", "Variables", {"name": "count", "value": "1"}, False),
    "increment": ("Increment", "Variables", {"name": "count"}, False),
    "if": ("If", "Control", {"condition": "count > 0"}, True),
    "else": ("If / else", "Control", {"condition": "count > 0"}, True),
    "for": ("For loop", "Control", {"init": "int i = 0", "condition": "i < 5", "step": "++i"}, True),
    "while": ("While loop", "Control", {"condition": "count < 5"}, True),
    "forever": ("Forever", "Control", {}, True),
    "wait_until": ("Wait until", "Control", {"condition": "true"}, False),
    "wait_seconds": ("Wait seconds", "Control", {"value": "1.0"}, False),
    "range": ("Range loop", "Control", {"item": "const auto& item", "range": "items"}, True),
    "scope": ("Scope", "Control", {}, True),
    "switch": ("Switch state", "Control", {"value": "state"}, True),
    "case": ("State case", "Control", {"value": "State::Running"}, True),
    "default": ("Default case", "Control", {}, True),
    "continue": ("Continue", "Control", {}, False),
    "break": ("Break", "Control", {}, False),
    "call": ("Call function", "Functions", {"name": "work", "args": ""}, False),
    "function": ("Define function", "Functions", {"type": "void", "name": "work", "params": ""}, True),
    "return": ("Return", "Functions", {"value": ""}, False),
    "prototype": ("Function declaration", "Functions", {"signature": "void work()"}, False),
    "global": ("Global declaration", "Advanced", {"code": "int counter = 0;"}, False),
    "struct": ("Struct / class", "Advanced", {"signature": "struct App"}, True),
    "class_def": ("Class", "Types", {"name": "Player", "inherits": ""}, True),
    "enum_def": ("Enum", "Types", {"name": "State", "values": "Idle, Running", "scoped": "true"}, False),
    "access": ("Access section", "Types", {"level": "public"}, True),
    "member": ("Member variable", "Types", {"type": "int", "name": "health", "value": ""}, False),
    "method_decl": ("Method declaration", "Types", {"type": "void", "name": "jump", "params": "", "qualifiers": ""}, False),
    "method_impl": ("Method implementation", "Types",
                    {"type": "void", "class_name": "Player", "name": "jump", "params": "", "qualifiers": ""}, True),
    "constant": ("Constant", "Types", {"type": "int", "name": "max_health", "value": "100"}, False),
    "alias": ("Type alias", "Types", {"name": "Health", "type": "int"}, False),
    "object_def": ("Define object", "Types",
                   {"name": "Sprite", "category": "2D Sprite", "dimension": "2D"}, True),
    "object_set_x2d": ("Set 2D X position", "2D / 3D", {"target": "sprite", "value": "100"}, False),
    "object_change_y2d": ("Change 2D Y position", "2D / 3D", {"target": "sprite", "value": "10"}, False),
    "object_rotate2d": ("Rotate 2D object", "2D / 3D", {"target": "sprite", "degrees": "15"}, False),
    "object_scale2d": ("Set 2D scale", "2D / 3D", {"target": "sprite", "x": "1.0", "y": "1.0"}, False),
    "object_opacity2d": ("Set 2D opacity", "2D / 3D", {"target": "sprite", "value": "1.0"}, False),
    "object_animation2d": ("Set 2D animation", "2D / 3D", {"target": "sprite", "value": '"idle"'}, False),
    "object_layer2d": ("Set 2D layer", "2D / 3D", {"target": "sprite", "value": "0"}, False),
    "object_position3d": ("Set 3D position", "2D / 3D",
                          {"target": "model", "x": "100", "y": "50", "z": "20"}, False),
    "object_rotate3d": ("Rotate around 3D axes", "2D / 3D",
                        {"target": "model", "x": "0", "y": "15", "z": "0"}, False),
    "object_scale3d": ("Set 3D scale", "2D / 3D",
                       {"target": "model", "x": "1.0", "y": "1.0", "z": "1.0"}, False),
    "object_material3d": ("Set 3D material", "2D / 3D", {"target": "model", "value": '"default"'}, False),
    "object_mesh3d": ("Set 3D mesh", "2D / 3D", {"target": "model", "value": '"mesh.obj"'}, False),
    "object_lighting3d": ("Set 3D lighting", "2D / 3D", {"target": "model", "value": '"default"'}, False),
    "object_visibility": ("Set object visibility", "2D / 3D", {"target": "object", "value": "true"}, False),
    "object_collision": ("Set object collision", "2D / 3D", {"target": "object", "value": "false"}, False),
    "object_texture": ("Set object texture", "2D / 3D", {"target": "object", "value": '"texture.png"'}, False),
    "object_audio": ("Set audio source", "2D / 3D",
                     {"target": "audio", "asset": '"sound.ogg"', "volume": "1.0",
                      "pitch": "1.0", "looping": "false"}, False),
    "object_ui_text": ("Set UI text", "2D / 3D", {"target": "button", "value": '"Start"'}, False),
    "object_table_value": ("Set table value", "2D / 3D",
                           {"target": "table", "index": "0", "value": '"value"'}, False),
    "object_light": ("Set light properties", "2D / 3D",
                     {"target": "light", "intensity": "1.0", "color": '"white"'}, False),
    "object_camera_target": ("Set camera target", "2D / 3D",
                             {"target": "camera", "x": "0", "y": "0", "z": "0", "fov": "45.0"}, False),
    "vulkan": ("Vulkan call", "Vulkan", {"code": "vkDeviceWaitIdle(device);"}, False),
    "include": ("Include header", "Advanced", {"header": "vector"}, False),
    "raw": ("C++ statement", "Advanced", {"code": "// your code"}, False),
}
SPECS.update({k: (v[0], v[1], v[2], False) for k, v in RAY_BLOCKS.items()})
SPECS.update({k: (v[0], "Vulkan Scene", v[1], False) for k, v in SCENE_BLOCKS.items()})
SPECS.update({k: (v[0], "Sensing" if k.startswith("sense_") else "Operators", v[1], False)
              for k, v in REPORTERS.items()})
SPECS["ui_button"] = ("When button clicked", "Window & UI", BUTTON_FIELDS, True)

def make_block(kind):
    _, _, fields, container = SPECS[kind]
    b = {"kind": kind, "fields": dict(fields)}
    if container:
        b["body"] = []
    if kind == "else":
        b["otherwise"] = []
    return b

def sample():
    loop = make_block("for")
    loop["body"].append({"kind": "print", "fields": {"value": '"Count: " << i'}})
    return [make_block("print"), loop]

def visual_sample():
    start = make_block("started")
    start["body"] = sample()
    return [start]

def configured(kind, **fields):
    b = make_block(kind)
    b["fields"].update(fields)
    return b

def event_sample():
    state = configured("declare", name="count", value="0")
    start = make_block("started")
    start["body"] = [configured("print", value='"Event demo started"')]
    timer = configured("timer", name="update", rate="10")
    timer["body"] = [configured("increment", name="count"), configured("send", name="progress", value="count")]
    receive = configured("receiver", name="progress", payload="payload")
    done = configured("if", condition="value >= 10")
    done["body"] = [make_block("stop_events")]
    receive["body"] = [make_block("unpack"), configured("print", value="value"), done]
    return [state, start, timer, receive]

def graphics_sample():
    window = configured("window_open", title='"BlockCpp graphics"')
    state = configured("declare", name="clicks", value="0")
    tick = make_block("tick")
    close = configured("else", condition="WindowShouldClose()")
    close["body"] = [make_block("stop_events")]
    button = make_block("ui_button")
    button["body"] = [configured("increment", name="clicks")]
    close["otherwise"] = [make_block("begin_frame"), make_block("clear"),
                          configured("draw_text", text='"Click the button"', x="20", y="20"),
                          button, configured("draw_text", text="std::to_string(clicks).c_str()", x="20", y="140"),
                          make_block("end_frame")]
    tick["body"] = [close]
    end = make_block("ended")
    end["body"] = [make_block("window_close")]
    return [window, state, tick, end]

def text_editor_sample():
    window = configured("window_open", title='"BlockCpp Text Editor"')
    state = configured("declare", type="std::string", name="text", value='""')
    tick = make_block("tick")
    close = configured("else", condition="WindowShouldClose()")
    close["body"] = [make_block("stop_events")]
    save = configured("ui_button", bounds="Rectangle{20, 550, 120, 36}", text='"Save"', size="20")
    save["body"] = [configured("file_open", name="file", path='"notes.txt"'),
                    configured("file_write", stream="file", value="text")]
    close["otherwise"] = [configured("text_edit", name="text"), make_block("begin_frame"),
                          make_block("clear"), configured("draw_text", text="text.c_str()", x="20", y="20"),
                          save, make_block("end_frame")]
    tick["body"] = [close]
    end = make_block("ended")
    end["body"] = [make_block("window_close")]
    return [window, state, tick, end]

def scene_sample():
    """A self-contained scene for the built-in Vulkan preview."""
    tick = make_block("tick")
    tick["body"] = [configured("scene_clear", color='"#202b40"'),
                    configured("scene_cube", rotation="25"),
                    configured("scene_present")]
    return [tick]

def audio_sample():
    notes = [("C", "261.63f"), ("D", "293.66f"), ("E", "329.63f"), ("F", "349.23f")]
    setup = [configured("window_open", title='"BlockCpp Tone Keyboard"'), make_block("audio_open")]
    setup += [configured("tone", name="note" + key, frequency=freq, seconds="0.35f") for key, freq in notes]
    tick = make_block("tick")
    close = configured("else", condition="WindowShouldClose()")
    close["body"] = [make_block("stop_events")]
    body = []
    for key, _ in notes:
        pressed = configured("if", condition="IsKeyPressed(KEY_" + key + ")")
        pressed["body"] = [configured("sound_play", name="note" + key)]
        body.append(pressed)
    body += [make_block("begin_frame"), make_block("clear"),
             configured("draw_text", text='"Play C, D, E, F"', x="20", y="30"), make_block("end_frame")]
    close["otherwise"] = body
    tick["body"] = [close]
    end = make_block("ended")
    end["body"] = [configured("sound_unload", name="note" + key) for key, _ in notes]
    end["body"] += [make_block("audio_close"), make_block("window_close")]
    return setup + [tick, end]

def scheduler_sample():
    types = configured("global", code="enum class State { Idle, Waiting, Running };")
    state = configured("declare", type="State", name="state", value="State::Idle")
    count = configured("declare", name="completed", value="0")
    timer = configured("timer", name="scheduler", rate="2")
    dispatch = configured("switch", value="state")
    idle = configured("case", value="State::Idle")
    idle["body"] = [configured("assign", name="state", value="State::Waiting"),
                    configured("send", name="task", value="completed + 1")]
    waiting = configured("case", value="State::Waiting")
    running = configured("case", value="State::Running")
    done = configured("if", condition="completed >= 3")
    done["body"] = [make_block("stop_events")]
    running["body"] = [configured("increment", name="completed"),
                       configured("print", value='"Completed task " << completed'),
                       configured("assign", name="state", value="State::Idle"), done]
    dispatch["body"] = [idle, waiting, running]
    timer["body"] = [dispatch]
    receiver = configured("receiver", name="task")
    typed = configured("if_payload", type="int", name="job")
    typed["body"] = [configured("assign", name="state", value="State::Running")]
    receiver["body"] = [typed]
    return [types, state, count, timer, receiver]

def label(b):
    k, f = b["kind"], b["fields"]
    if k == "timer": return "Timer " + f["name"] + " (" + f["rate"] + "/s)"
    if k == "receiver": return "When signal " + f["name"] + " received"
    if k == "send": return "Send " + f["name"] + " with " + f["value"]
    if k == "switch": return "Switch  " + f["value"]
    if k == "case": return "Case  " + f["value"]
    if k == "if_payload": return "If " + f["payload"] + " is " + f["type"]
    if k == "ui_button": return "Button " + f["text"]
    if k in ("scene_position", "scene_visible"):
        target = f["name"]
        if target == SELF: target = "this object"
        elif target.startswith(PREFIX): target = target[len(PREFIX):]
        return SPECS[k][0] + " · " + target
    if k in BLOCK_DIMENSIONS:
        target = f["target"]
        if target == SELF: target = "this object"
        elif target.startswith(PREFIX): target = target[len(PREFIX):]
        return SPECS[k][0] + " · " + target + ("  " + ", ".join(v for key,v in f.items() if key != "target") if len(f)>1 else "")
    if k in RAY_BLOCKS: return SPECS[k][0] + ("  " + ", ".join(f.values()) if f else "")
    if k == "print": return "Print  " + f["value"]
    if k == "input": return "Read input into  " + f["name"]
    if k == "declare": return f["type"] + "  " + f["name"] + " = " + f["value"]
    if k == "assign": return f["name"] + " = " + f["value"]
    if k == "increment": return "Increment  " + f["name"]
    if k in ("if", "else", "while"): return SPECS[k][0] + "  " + f["condition"]
    if k == "for": return "For  " + f["init"] + "; " + f["condition"] + "; " + f["step"]
    if k == "range": return "For each  " + f["item"] + " : " + f["range"]
    if k == "function": return f["type"] + " " + f["name"] + "(" + f["params"] + ")"
    if k == "call": return f["name"] + "(" + f["args"] + ")"
    if k == "class_def": return "class " + f["name"] + (" : " + f["inherits"] if f["inherits"] else "")
    if k == "object_def": return f["category"] + " " + f["name"] + " (" + f["dimension"] + ")"
    if k == "enum_def": return ("enum class " if f["scoped"] == "true" else "enum ") + f["name"]
    if k == "access": return f["level"] + ":"
    if k == "member": return f["type"] + " " + f["name"]
    if k in ("method_decl", "method_impl"):
        owner = f.get("class_name", "")
        return f["type"] + " " + ((owner + "::") if owner else "") + f["name"] + "(" + f["params"] + ")"
    if k == "constant": return "inline constexpr " + f["type"] + " " + f["name"]
    if k == "alias": return "using " + f["name"] + " = " + f["type"]
    if k == "return": return "Return " + f["value"]
    if k == "include": return "#include <" + f["header"] + ">"
    if k in ("raw", "global", "vulkan"): return f["code"]
    if k in ("struct", "prototype"): return f["signature"]
    return SPECS[k][0]

def member_declaration(fields):
    return fields["type"] + " " + fields["name"] + (" = " + fields["value"] if fields["value"] else "") + ";"

def method_declaration(fields):
    qualifiers = (" " + fields["qualifiers"].strip()) if fields.get("qualifiers", "").strip() else ""
    return fields["type"] + " " + fields["name"] + "(" + fields["params"] + ")" + qualifiers + ";"

def class_members(nodes, depth=1):
    lines = []
    pad = "    " * depth
    for block in nodes:
        kind, fields = block["kind"], block["fields"]
        if kind == "access":
            lines.append("    " * max(0, depth - 1) + fields["level"] + ":")
            lines.extend(class_members(block["body"], depth))
        elif kind == "member":
            lines.append(pad + member_declaration(fields))
        elif kind == "declare":
            lines.extend(emit([block], depth))
        elif kind == "method_decl":
            lines.append(pad + method_declaration(fields))
        elif kind == "prototype":
            lines.append(pad + fields["signature"].rstrip(";") + ";")
        elif kind in ("raw", "vulkan"):
            lines.extend(pad + line for line in fields["code"].splitlines())
    return lines

def class_definition(block):
    kind, fields = block["kind"], block["fields"]
    if kind == "class_def":
        inherit = " : " + fields["inherits"] if fields["inherits"].strip() else ""
        signature = "class " + fields["name"] + inherit
    else:
        signature = fields["signature"]
    return [signature + " {", *class_members(block["body"]), "};", ""]

def enum_definition(fields):
    keyword = "enum class" if fields["scoped"] == "true" else "enum"
    values = [value.strip() for value in fields["values"].split(",") if value.strip()]
    body = ",\n".join("    " + value for value in values)
    return keyword + " " + fields["name"] + " {\n" + body + "\n};"

def cpp_type(name):
    return {"str": "std::string", "string": "std::string", "bool": "bool",
            "integer": "int", "number": "double"}.get(name.strip(), name)


def emit(nodes, depth=1):
    lines = []
    pad = "    " * depth
    for b in nodes:
        k, f = b["kind"], b["fields"]
        if k in ROOT_ONLY or k in HATS: continue
        if k == "print": s = "std::cout << " + f["value"] + " << std::endl;"
        elif k == "input": s = "std::cin >> " + f["name"] + ";"
        elif k == "declare": s = cpp_type(f["type"]) + " " + f["name"] + (" = " + f["value"] if f["value"] else "") + ";"
        elif k == "assign": s = f["name"] + " = " + f["value"] + ";"
        elif k == "increment": s = "++" + f["name"] + ";"
        elif k == "call": s = f["name"] + "(" + f["args"] + ");"
        elif k == "member": s = member_declaration(f)
        elif k == "method_decl": s = method_declaration(f)
        elif k == "return": s = "return" + (" " + f["value"] if f["value"] else "") + ";"
        elif k == "break": s = "break;"
        elif k == "continue": s = "continue;"
        elif k == "send":
            s = "blockcpp::send(" + cpp_string(f["name"]) + ", std::any(" + f["value"] + "));"
        elif k == "timer_enable":
            s = "blockcpp::enable_timer(" + cpp_string(f["name"]) + ", " + f["enabled"] + ");"
        elif k == "stop_events": s = "blockcpp::stop();"
        elif k == "unpack":
            s = f["type"] + " " + f["name"] + " = std::any_cast<" + f["type"] + ">(" + f["payload"] + ");"
        elif k == "text_append": s = f["name"] + " += " + f["value"] + ";"
        elif k == "getline": s = "std::getline(" + f["stream"] + ", " + f["name"] + ");"
        elif k == "push": s = f["list"] + ".push_back(" + f["value"] + ");"
        elif k == "erase": s = f["list"] + ".erase(" + f["list"] + ".begin() + " + f["index"] + ");"
        elif k == "file_open": s = "std::fstream " + f["name"] + "(" + f["path"] + ", " + f["mode"] + ");"
        elif k == "file_write": s = f["stream"] + " << " + f["value"] + ";"
        elif k == "wait_until":
            s = "while (!(" + f["condition"] + ")) std::this_thread::sleep_for(std::chrono::milliseconds(10));"
        elif k == "wait_seconds":
            s = "std::this_thread::sleep_for(std::chrono::duration<double>(" + f["value"] + "));"
        elif k in ("switch", "case", "default", "if_payload"):
            if k == "switch": head = "switch (" + f["value"] + ")"
            elif k == "case": head = "case " + f["value"] + ":"
            elif k == "default": head = "default:"
            else:
                head = ("if (auto* " + f["name"] + " = std::any_cast<" + f["type"]
                        + ">(&" + f["payload"] + "))")
            lines.append(pad + head + " {")
            lines.extend(emit(b["body"], depth+1))
            if k in ("case", "default"): lines.append(pad + "    break;")
            lines.append(pad + "}")
            continue
        elif k == "scene_property": s = f["code"]
        elif k == "scene_loop":
            import hashlib
            name = "scene_loop_" + hashlib.sha256(repr(b).encode()).hexdigest()[:12]
            lines.append(pad + 'blockcpp::timer("' + name + '", 60, [=]() mutable {')
            for child in b["body"]:
                if child["kind"] == "scene_wait_until":
                    lines.append(pad + "    if (!(" + child["fields"]["condition"] + ")) { csframe::present(); return; }")
                else:
                    lines.extend(emit([child], depth+1))
            lines.append(pad + "    csframe::present();")
            lines.append(pad + "});")
            continue
        elif k == "scene_wait_until":
            s = ("while (!(" + f["condition"] + ")) { csframe::present(); "
                 "std::this_thread::sleep_for(std::chrono::milliseconds(16)); }")
        elif k in SCENE_BLOCKS: s = SCENE_BLOCKS[k][2].format_map(f)
        elif k in RAY_BLOCKS: s = RAY_BLOCKS[k][3].format_map(f)
        elif k in BLOCK_DIMENSIONS: s = object_statement(k, f)
        elif k == "ui_button":
            lines.append(pad + "if (blockcppButton(" + f["bounds"] + ", " + f["text"] + ", " + f["size"] + ")) {")
            lines.extend(emit(b["body"], depth + 1))
            lines.append(pad + "}")
            continue
        elif k in ("raw", "vulkan"): s = f["code"]
        elif k == "scope":
            lines.append(pad + "{")
            lines.extend(emit(b["body"], depth + 1))
            lines.append(pad + "}")
            continue
        elif k in ("if", "else", "while", "for", "range", "forever"):
            if k == "forever": head = "while (true)"
            elif k == "for": head = "for (" + f["init"] + "; " + f["condition"] + "; " + f["step"] + ")"
            elif k == "range": head = "for (" + f["item"] + " : " + f["range"] + ")"
            else: head = ("while" if k == "while" else "if") + " (" + f["condition"] + ")"
            lines.append(pad + head + " {")
            lines.extend(emit(b["body"], depth + 1))
            if k == "else":
                lines.append(pad + "} else {")
                lines.extend(emit(b["otherwise"], depth + 1))
            lines.append(pad + "}")
            continue
        else: continue
        lines.extend(pad + line for line in s.splitlines())
    return lines

def cpp_string(value):
    return json.dumps(value, ensure_ascii=False)

HATS = {"started", "ended", "tick", "timer", "receiver"}
EVENTS = HATS | {"send", "timer_enable", "stop_events", "unpack", "if_payload"}

def uses_events(nodes):
    return any(b["kind"] in EVENTS or b["kind"] == "scene_loop" or any(uses_events(b.get(key, [])) for key in ("body", "otherwise"))
               for b in nodes)

def uses_raylib(nodes):
    return any(b["kind"] in RAY_BLOCKS or b["kind"] == "ui_button"
               or any(uses_raylib(b.get(key, [])) for key in ("body", "otherwise")) for b in nodes)

def any_kind(nodes, kind):
    return any(b["kind"] == kind or any(any_kind(b.get(key, []), kind)
               for key in ("body", "otherwise")) for b in nodes)

def uses_scene(nodes):
    return any(b["kind"] in SCENE_BLOCKS or b["kind"] in ("scene_property", "scene_loop", "scene_wait_until") or uses_sensing([b], False) or any(uses_scene(b.get(k, []))
               for k in ("body", "otherwise")) for b in nodes)


def uses_sensing(nodes, recursive=True):
    return any(any(isinstance(v, str) and "csinput::" in v for v in b["fields"].values())
               or recursive and any(uses_sensing(b.get(k, [])) for k in ("body", "otherwise"))
               for b in nodes)


def uses_console_input(nodes):
    return any(b["kind"] in ("input", "getline") or
               any(isinstance(v, str) and "std::cin" in v for v in b["fields"].values()) or
               any(uses_console_input(b.get(k, [])) for k in ("body", "otherwise"))
               for b in nodes)

def event_registrations(nodes):
    lines = []
    for b in nodes:
        k, f = b["kind"], b["fields"]
        if k == "receiver":
            lines.append("    blockcpp::on(" + cpp_string(f["name"]) + ", [&](const std::any& " + f["payload"] + ") {")
        elif k in ("tick", "timer"):
            name, rate = ("tick60", "60") if k == "tick" else (f["name"], f["rate"])
            lines.append("    blockcpp::timer(" + cpp_string(name) + ", " + rate + ", [&]() {")
        else: continue
        lines.extend(emit(b["body"], 2))
        lines.append("    });")
    for b in nodes:
        if b["kind"] == "started":
            lines.append("    {")
            lines.extend(emit(b["body"], 2))
            lines.append("    }")
    return lines

def include_directive(header):
    header = str(header).strip()
    if header.startswith(("<", '"')) and header.endswith((">", '"')):
        return "#include " + header
    if Path(header).suffix.lower() in (".h", ".hpp", ".cpp", ".cc", ".cxx"):
        return '#include "' + header + '"'
    return "#include <" + header + ">"

def generate(nodes, main_signature="int main()"):
    return generate_translation_unit(nodes, main_signature)

def generate_translation_unit(nodes, main_signature="int main()", extra_includes=()):
    headers = ["iostream", "string"]
    if any(any_kind(nodes, k) for k in ("wait_until", "wait_seconds", "scene_wait_until")): headers.extend(["thread", "chrono"])
    if any_kind(nodes, "object_def"): headers.append("vector")
    if any_kind(nodes, "file_open"): headers.append("fstream")
    ray = uses_raylib(nodes)
    if ray: headers.append("raylib.h")
    lines = ["#include <" + h + ">" for h in headers]
    existing = {h.strip(' <>\"') for h in headers}
    for block in flatten_nodes(nodes):
        if block["kind"] == "include":
            header = block["fields"]["header"]
            normalized = header.strip(' <>\"')
            if normalized not in existing:
                lines.append(include_directive(header))
                existing.add(normalized)
    for header in extra_includes:
        normalized = str(header).strip(' <>\"')
        if normalized not in existing:
            lines.append(include_directive(header))
            existing.add(normalized)
    lines.append("")
    if uses_scene(nodes):
        lines.extend([SCENE_RUNTIME, ""])
    if uses_sensing(nodes):
        lines.extend([SENSING_RUNTIME, ""])
    if any_kind(nodes, "object_def"):
        lines.extend([OBJECT_PREAMBLE, ""])
    has_events = uses_events(nodes)
    if has_events:
        lines.extend([RUNTIME, ""])
    if ray and any_kind(nodes, "ui_button"):
        lines.extend([BUTTON_HELPER, ""])
    if ray and any_kind(nodes, "text_edit"):
        lines.extend([TEXT_HELPER, ""])
    if ray and (any_kind(nodes, "music_load") or any_kind(nodes, "sound_load")):
        lines.extend([ASSET_HELPER, ""])
    if ray and any_kind(nodes, "tone"):
        lines.extend([TONE_HELPER, ""])
    for b in nodes:
        k, f = b["kind"], b["fields"]
        if k == "global": lines.extend([f["code"], ""])
        elif k == "prototype": lines.append(f["signature"].rstrip(";") + ";")
        elif k in ("struct", "class_def"): lines.extend(class_definition(b))
        elif k == "object_def": lines.extend(object_declaration(b, class_members))
        elif k == "enum_def": lines.extend([enum_definition(f), ""])
        elif k == "constant": lines.extend(["inline constexpr " + f["type"] + " " + f["name"] + " = " + f["value"] + ";", ""])
        elif k == "alias": lines.extend(["using " + f["name"] + " = " + f["type"] + ";", ""])
    for b in nodes:
        if b["kind"] == "function":
            f = b["fields"]
            lines.append(f["type"] + " " + f["name"] + "(" + f["params"] + ") {")
            lines.extend(emit(b["body"]))
            lines.extend(["}", ""])
        elif b["kind"] == "method_impl":
            f = b["fields"]
            qualifiers = (" " + f["qualifiers"].strip()) if f.get("qualifiers", "").strip() else ""
            lines.append(f["type"] + " " + f["class_name"] + "::" + f["name"] + "(" + f["params"] + ")" + qualifiers + " {")
            lines.extend(emit(b["body"]))
            lines.extend(["}", ""])
    if main_signature is not None:
        lines.append(main_signature + " {")
        lines.extend(emit(nodes))
        if has_events:
            lines.extend(event_registrations(nodes))
            lines.append("    blockcpp::run();")
            for b in nodes:
                if b["kind"] == "ended":
                    lines.append("    {")
                    lines.extend(emit(b["body"], 2))
                    lines.append("    }")
        lines.extend(["    return 0;", "}", ""])
    return "\n".join(lines)

def generate_header(nodes, extra_includes=()):
    has_objects = any(block["kind"] == "object_def" for block in nodes)
    headers = []
    for block in nodes:
        if block["kind"] == "include":
            header = block["fields"]["header"]
            if header not in headers:
                headers.append(header)
    lines = ["#pragma once"]
    if has_objects:
        headers.extend(header for header in ("string", "vector") if header not in headers)
    existing = {str(header).strip(' <>\"') for header in headers}
    lines.extend(include_directive(header) for header in headers)
    lines.extend(include_directive(header) for header in extra_includes
                 if str(header).strip(' <>\"') not in existing)
    lines.append("")
    if has_objects:
        lines.extend([OBJECT_PREAMBLE, ""])
    for block in nodes:
        kind, fields = block["kind"], block["fields"]
        if kind in ("struct", "class_def"):
            lines.extend(class_definition(block))
        elif kind == "object_def":
            lines.extend(object_declaration(block, class_members))
        elif kind == "enum_def":
            lines.extend([enum_definition(fields), ""])
        elif kind == "constant":
            lines.extend(["inline constexpr " + fields["type"] + " " + fields["name"] + " = " + fields["value"] + ";", ""])
        elif kind == "alias":
            lines.extend(["using " + fields["name"] + " = " + fields["type"] + ";", ""])
        elif kind == "prototype":
            lines.extend([fields["signature"].rstrip(";") + ";", ""])
        elif kind == "function":
            lines.extend([fields["type"] + " " + fields["name"] + "(" + fields["params"] + ");", ""])
        elif kind in ("global", "raw"):
            lines.extend([fields.get("code", ""), ""])
    return "\n".join(lines)

def append_project_includes(source, includes, nodes):
    declared = {str(block.get("fields", {}).get("header", "")).strip(' <>\"')
                for block in flatten_nodes(nodes) if block["kind"] == "include"}
    lines = source.splitlines()
    insert_at = 0
    while insert_at < len(lines) and lines[insert_at].startswith("#include "):
        insert_at += 1
    additions = [include_directive(name) for name in includes
                 if name not in declared and name not in {
                     line.removeprefix("#include ").strip(' <>\"')
                     for line in lines if line.startswith("#include ")}]
    lines[insert_at:insert_at] = additions
    return "\n".join(lines) + ("\n" if source.endswith("\n") else "")

def flatten_nodes(nodes):
    for block in nodes:
        yield block
        for key in ("body", "otherwise"):
            yield from flatten_nodes(block.get(key, []))


def selected_startup_registrars(main_blocks, registrars):
    """Choose explicitly included scripts, or preserve the default auto-start behavior."""
    requested = list(dict.fromkeys(
        block["fields"].get("script", "").strip()
        for block in flatten_nodes(main_blocks)
        if block["kind"] == "include_script"))
    if not requested:
        return list(registrars.values())

    missing = [filename for filename in requested if filename not in registrars]
    if missing:
        raise ValueError("Included script has no startup/event handler: " + ", ".join(missing))
    return [registrars[filename] for filename in requested]


def generate_workspaces(workspaces, main_signature="int main()", scene_objects=None, resolution=(960,720)):
    """Generate main.cpp plus each source/header workspace for one CMake project."""
    if "main.cpp" not in workspaces:
        raise ValueError("A project must contain the main.cpp workspace.")
    dependencies = workspace_dependencies(workspaces)
    def blocks_for(name):
        blocks = workspaces[name]["blocks"]
        return resolve_blocks(blocks, name, scene_objects) if scene_objects is not None else blocks
    main_blocks = blocks_for("main.cpp")
    main_source = append_project_includes(
        generate(main_blocks, main_signature), dependencies["main.cpp"], main_blocks)
    generated = {}
    registrars = {}
    for filename, workspace in workspaces.items():
        if filename == "main.cpp":
            continue
        blocks = blocks_for(filename)
        if workspace_type(filename) == "header":
            generated[filename] = generate_header(blocks, dependencies[filename])
        else:
            generated[filename] = generate_translation_unit(blocks, None, dependencies[filename])
            if uses_events(blocks):
                registrar = workspace_registrar_name(filename)
                declarations = [b for b in blocks if b["kind"] == "declare"]
                setup = [b for b in blocks if b["kind"] != "declare"]
                generated[filename] += "\n" + "\n".join(
                    ["static " + line.strip() for line in emit(declarations, 0)]
                    + ["void " + registrar + "() {"]
                    + emit(setup) + event_registrations(blocks) + ["}", ""])
                registrars[filename] = registrar
        workspace["dependencies"] = dependencies[filename]
    selected_registrars = selected_startup_registrars(
        workspaces["main.cpp"]["blocks"], registrars)
    if selected_registrars:
        marker = main_signature + " {"
        if marker not in main_source:
            raise ValueError("Cannot locate the main function for event registration.")
        declarations = "\n".join("void " + name + "();" for name in selected_registrars) + "\n"
        calls = "\n".join("    " + name + "();" for name in selected_registrars)
        main_source = main_source.replace(marker, declarations + marker + "\n" + calls, 1)
        if not uses_events(main_blocks):
            main_source = RUNTIME + "\n" + main_source
            main_source = main_source.replace("    return 0;\n}", "    blockcpp::run();\n    return 0;\n}", 1)
    all_blocks = [b for name in workspaces for b in blocks_for(name)]
    if uses_sensing(all_blocks):
        if not uses_scene(main_blocks):
            main_source = SCENE_RUNTIME + "\n" + SENSING_RUNTIME + "\n" + main_source
        elif not uses_sensing(main_blocks):
            main_source = main_source.replace(SCENE_RUNTIME, SCENE_RUNTIME + "\n" + SENSING_RUNTIME, 1)
        init = [f"    csinput::stage_width={int(resolution[0])}; csinput::stage_height={int(resolution[1])};"]
        for obj in scene_objects or []:
            name = cpp_string(obj["name"])
            for key, default in (("x",0),("y",0),("z",0),("width",80),("height",80),("scale_x",1),("scale_y",1)):
                value = float(obj.get(key, default))
                init.append(f"    csframe::set_number({name}, {cpp_string(key)}, {value});")
        marker = main_signature + " {"
        main_source = main_source.replace(marker, marker + "\n" + "\n".join(init), 1)
    workspaces["main.cpp"]["dependencies"] = dependencies["main.cpp"]
    return main_source, generated, workspace_cycles(dependencies, workspaces)

COLORS = {"Events": "#d99500", "Control": "#e68a00", "Variables": "#e77716",
          "Sensing": "#328db8", "Operators": "#459c50",
          "Functions": "#d94e73", "Output": "#397fce", "Text & Data": "#479a55",
          "Window & UI": "#368e99", "2D / 3D": "#5271c4", "Audio": "#b24bb4",
          "Vulkan": "#a44864", "Vulkan Scene": "#347ac4", "Advanced": "#596779", "Types": "#7d5ab5"}
ROOT_ONLY = {"function", "include", "global", "prototype", "struct", "class_def", "object_def",
             "enum_def", "constant", "alias", "method_impl", "include_script"} | HATS

class Editor(ProjectPanels, VisualWorkspace, tk.Tk):
    block_specs = SPECS
    block_colors = COLORS
    block_roots = ROOT_ONLY
    hat_kinds = HATS
    object_context_values = ("All object types", *OBJECT_CATEGORIES)
    block_label = staticmethod(label)
    def new_block(self, kind):
        block = make_block(kind)
        if kind in BLOCK_DIMENSIONS or kind in ("scene_position", "scene_visible"):
            choices = targets_for(kind, self.active_workspace, self.scene_objects, self.workspaces)
            if choices: block["fields"]["target" if kind in BLOCK_DIMENSIONS else "name"] = choices[0][1]
        return block

    def __init__(self, project_path=None, on_home=None):
        super().__init__()
        apply_theme(self)
        self.on_home = on_home
        self.project_type = "terminal"
        self.project_name = Path(project_path).stem if project_path else "Untitled"
        self.resolution = [960, 720]
        self.scene_objects = []
        self.desktop_ui = []
        if project_path:
            try:
                metadata = json.loads(Path(project_path).read_text(encoding="utf-8-sig"))
                self.project_type = metadata.get("project_type", "terminal")
                if self.project_type not in PROJECT_TYPES: self.project_type = "terminal"
                size = metadata.get("resolution", [960, 720])
                if len(size) == 2 and all(isinstance(n, int) and 64 <= n <= 4096 for n in size):
                    self.resolution = size
            except (OSError, ValueError, TypeError): pass
        self.title("CScratch")
        try:
            original = tk.PhotoImage(file=str(Path(__file__).with_name("CScratch.png")))
            scale = max(1, (max(original.width(), original.height()) + 35) // 36)
            self.app_icon = original.subsample(scale, scale)
            self.iconphoto(True, self.app_icon)
        except tk.TclError:
            self.app_icon = None
        self.geometry("1200x790")
        self.minsize(860, 580)
        self.nodes = visual_sample()
        self.active_workspace = "main.cpp"
        self.workspaces = {"main.cpp": {"type": "main", "blocks": self.nodes, "dependencies": []}}
        self.workspace_pages = {}
        self.workspace_canvases = {}
        self.selected = None
        self.path = None
        self.compiler = "Auto"
        self.wobbly_blocks = False
        self.files = {}
        self.assets = {}
        self.vulkan = False
        self.cmake_extra = ""
        self.main_signature = "int main()"
        self.zoom = 1.0
        self.snap_zones = []
        self.block_boxes = []
        self.ghost = None
        self.temp = tempfile.TemporaryDirectory(prefix="blockcpp-")
        self.frame_path = Path(self.temp.name) / "frame.json"
        self.events = queue.Queue()
        self.input_lock = threading.Lock()
        self.input_proc = None
        self.proc = None
        self.cancel = threading.Event()
        self.busy = False
        self.rows = []
        self.dropzones = []
        self.drag = None
        self.dirty = False
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.build_ui()
        self.build_project_panels()
        if project_path: self.load_project(project_path)
        self.refresh()
        self.after(100, self.poll)

    def build_ui(self):
        bar = tk.Frame(self, bg="#147bc1", padx=9, pady=6)
        bar.pack(fill="x")
        if self.app_icon:
            tk.Label(bar, image=self.app_icon, bg="#147bc1").pack(side="left", padx=(0, 5))
        tk.Label(bar, text="CScratch", bg="#147bc1", fg="white",
                 font=(FONT_FAMILY, 18, "bold")).pack(side="left", padx=(0, 16))
        def header_menu(title):
            button = tk.Menubutton(bar, text=title + " ▾", bg="#147bc1", fg="white",
                                   activebackground="#1067a5", activeforeground="white",
                                   relief="flat", font=(FONT_FAMILY, 12, "bold"), padx=8, pady=5)
            menu = tk.Menu(button, tearoff=False)
            button.configure(menu=menu)
            button.pack(side="left")
            return menu
        file_menu = header_menu("File")
        if self.on_home:
            file_menu.add_command(label="Project home", command=self.go_home)
        for title, action in [("New", self.new), ("Open", self.open), ("Save", self.save),
                              ("Export C++", self.export), ("Export project", self.export_project),
                              ("Export Scratch 3 (.sb3)", self.export_scratch)]:
            file_menu.add_command(label=title, command=action)
        project_menu = header_menu("Project")
        project_menu.add_command(label="Project settings", command=self.project_settings)
        project_menu.add_command(label="Project files and assets", command=self.project_dialog)
        project_menu.add_command(label="Vector editor", command=lambda: VectorEditor(self))
        menu = header_menu("Templates")
        menu.add_command(label="Console", command=lambda: self.load_template(visual_sample()))
        menu.add_command(label="Vulkan GPU probe", command=lambda: self.template(True))
        menu.add_command(label="Timers and signals", command=lambda: self.load_template(event_sample()))
        menu.add_command(label="Task scheduler simulation", command=lambda: self.load_template(scheduler_sample()))
        menu.add_command(label="Graphics and UI (raylib)", command=lambda: self.load_template(graphics_sample()))
        menu.add_command(label="Text editor (raylib)", command=lambda: self.load_template(text_editor_sample()))
        menu.add_command(label="3D scene (Vulkan preview)",
                         command=lambda: self.load_template(scene_sample(), project_type="3d"))
        menu.add_command(label="Tone keyboard (raylib)", command=lambda: self.load_template(audio_sample()))
        tk.Button(bar, text="Settings", command=self.settings, bg="#147bc1", fg="white",
                  activebackground="#1067a5", activeforeground="white", relief="flat",
                  font=(FONT_FAMILY, 12, "bold")).pack(side="left", padx=5)
        tk.Button(bar, text="■ Stop", command=self.stop, bg="#a83e4a", fg="white",
                  activebackground="#89313b", activeforeground="white", padx=9, pady=5,
                  relief="flat", font=(FONT_FAMILY, 11, "bold")).pack(side="right")
        self.runbtn = tk.Button(bar, text="▶ Build & Run", command=self.run, bg="#38a169",
                                fg="white", relief="flat", padx=10, pady=5,
                                font=(FONT_FAMILY, 12, "bold"))
        self.runbtn.pack(side="right", padx=4)
        self.buildbtn = tk.Button(bar, text="Build", command=lambda: self.run(False), bg="#147bc1",
                                  fg="white", relief="flat", font=(FONT_FAMILY, 11, "bold"))
        self.buildbtn.pack(side="right", padx=4)
        tabs_bar = tk.Frame(self, bg="#e9eaf0", padx=8, pady=4)
        tabs_bar.pack(fill="x")
        tk.Label(tabs_bar, text="  ▣ Code  ", bg="white", fg="#146eae",
                 font=(FONT_FAMILY, 12, "bold"), padx=8, pady=5).pack(side="left")
        ttk.Button(tabs_bar, text="Project files & assets", command=self.project_dialog).pack(side="left", padx=5)
        ttk.Button(tabs_bar, text="Project settings", command=self.project_settings).pack(side="left", padx=3)
        self.designer_button = ttk.Button(tabs_bar, text="UI designer", command=lambda: DesktopDesigner(self),
                                          state="normal" if self.project_type == "desktop" else "disabled")
        self.designer_button.pack(side="left", padx=3)
        self.show_source = tk.BooleanVar(value=True)
        ttk.Checkbutton(tabs_bar, text="Show C++ source", variable=self.show_source,
                        command=self.toggle_source).pack(side="right", padx=6)
        self.show_output = tk.BooleanVar(value=False)
        ttk.Checkbutton(tabs_bar, text="Console", variable=self.show_output,
                        command=self.toggle_output).pack(side="right", padx=6)
        self.layout_panes = ttk.Panedwindow(self, orient="vertical")
        self.layout_panes.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        self.panes = panes = ttk.Panedwindow(self.layout_panes, orient="horizontal")
        self.layout_panes.add(panes, weight=4)
        self.console_height = 240
        self.build_palette(panes)
        middle = ttk.Frame(panes, padding=6)
        panes.add(middle, weight=3)
        ttk.Label(middle, text="Workspace", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(middle, text="Drag blocks onto the canvas · Double-click inputs to edit",
                  style="Muted.TLabel").pack(anchor="w")
        tools = ttk.Frame(middle)
        tools.pack(fill="x", pady=5)
        for title, fn in [("Copy", self.copy), ("Delete", self.delete), ("Properties", self.toggle_properties)]:
            ttk.Button(tools, text=title, command=fn).pack(side="left", padx=2)
        ttk.Separator(tools, orient="vertical").pack(side="left", fill="y", padx=5)
        for title, fn in [("−", lambda: self.set_zoom(self.zoom / 1.2)),
                          ("100%", lambda: self.set_zoom(1.0)),
                          ("+", lambda: self.set_zoom(self.zoom * 1.2))]:
            ttk.Button(tools, text=title, command=fn, width=4).pack(side="left", padx=1)
        files_button = ttk.Menubutton(tools, text="Scripts ▾")
        files_menu = tk.Menu(files_button, tearoff=False)
        for title, fn in (("New file", self.add_workspace), ("Rename file", self.rename_workspace),
                          ("Delete file", self.delete_workspace)):
            files_menu.add_command(label=title, command=fn)
        files_button.configure(menu=files_menu)
        files_button.pack(side="right", padx=2)
        self.workspace_tabs = ttk.Notebook(middle)
        self.workspace_tabs.pack(fill="both", expand=True)
        self.workspace_tabs.bind("<<NotebookTabChanged>>", self.on_workspace_tab_changed)
        self.add_workspace_page("main.cpp")
        self.canvas = self.workspace_canvases["main.cpp"]
        self.inspector = ttk.LabelFrame(middle, text="Block properties", padding=8)
        self.properties_visible = False
        self.source_pane = right = ttk.Frame(panes, padding=6)
        panes.insert(1, right, weight=2)
        tabs = ttk.Notebook(right)
        tabs.pack(fill="both", expand=True)
        source = ttk.Frame(tabs)
        tabs.add(source, text="C++ source")
        self.source = tk.Text(source, wrap="none", font=("Consolas", 10), bg="#172332", fg="#e3edf8", padx=10, pady=10)
        self.source.pack(fill="both", expand=True)
        ttk.Button(right, text="Edit project files", command=self.project_dialog).pack(fill="x", pady=4)
        self.output_panel = out = ttk.Frame(self.layout_panes, padding=(6, 4))
        heading = ttk.Frame(out)
        heading.pack(fill="x")
        ttk.Label(heading, text="Console", font=(FONT_FAMILY, 12, "bold")).pack(side="left")
        ttk.Button(heading, text="Clear", command=lambda: self.output.delete("1.0", "end")).pack(side="right")
        output_area = ttk.Frame(out)
        output_area.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(output_area, orient="vertical")
        scroll.pack(side="right", fill="y")
        self.output = tk.Text(output_area, height=9, wrap="word", font=("Consolas", 10),
                              bg="#101923", fg="#e0e9f2", yscrollcommand=scroll.set)
        self.output.pack(side="left", fill="both", expand=True)
        scroll.configure(command=self.output.yview)
        console = tk.Frame(out, bg="#101923", padx=8, pady=5)
        console.pack(fill="x")
        self.console_hint = tk.Label(console, text=">", bg="#101923", fg="#72c4ff",
                                     font=("Consolas", 12, "bold"))
        self.console_hint.pack(side="left", padx=(0, 6))
        self.console_line = tk.StringVar()
        self.console_entry = tk.Entry(console, textvariable=self.console_line, state="disabled",
                                      bg="#101923", fg="#e0e9f2", disabledbackground="#101923",
                                      insertbackground="white", font=("Consolas", 10), relief="flat")
        self.console_entry.pack(side="left", fill="x", expand=True)
        self.console_entry.bind("<Return>", lambda e: (self.send_console_line(), "break")[1])
        self.console_entry.bind("<Control-d>", lambda e: (self.end_console_input(), "break")[1])
        self.send_button = ttk.Button(console, text="Send ↵", command=self.send_console_line, state="disabled")
        self.send_button.pack(side="left", padx=4)
        self.eof_button = ttk.Button(console, text="End input", command=self.end_console_input, state="disabled")
        self.eof_button.pack(side="left")
        self.status = ttk.Label(self, text="Ready", padding=(10, 4))
        self.status.pack(side="bottom", fill="x", before=self.layout_panes)
        self.show_source.set(False)
        self.toggle_source()
        self.bind("<Escape>", lambda e: self.cancel_drag())

        self.bind("<Control-s>", lambda e: self.save())

    @staticmethod
    def workspace_tab_label(name):
        if name == "main.cpp": return "main.cpp"
        kind = workspace_type(name)
        return ("H  " if kind == "header" else "C++  ") + Path(name).name

    def palette_kind_available(self, kind):
        if kind in SCENE_BLOCKS:
            if self.project_type not in ("2d", "3d"): return False
            if kind in ("scene_cube", "scene_mesh"): return self.project_type == "3d"
            if kind in ("scene_rect", "scene_ellipse", "scene_sprite"): return self.project_type == "2d"
        return block_available(kind, self.object_context_var.get())

    def add_workspace_page(self, name):
        page = ttk.Frame(self.workspace_tabs)
        self.workspace_tabs.add(page, text=self.workspace_tab_label(name))
        canvasframe = ttk.Frame(page)
        canvasframe.pack(fill="both", expand=True)
        canvasframe.rowconfigure(0, weight=1)
        canvasframe.columnconfigure(0, weight=1)
        canvas = tk.Canvas(canvasframe, bg=CANVAS, highlightthickness=0)
        scroll = ttk.Scrollbar(canvasframe, orient="vertical",
                               command=lambda *args, c=canvas: self.scroll_canvas(c, "y", *args))
        horizontal = ttk.Scrollbar(canvasframe, orient="horizontal",
                                   command=lambda *args, c=canvas: self.scroll_canvas(c, "x", *args))
        canvas.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        canvas.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        canvas.bind("<Configure>", lambda _event, c=canvas: self.draw() if c is self.canvas else None)
        canvas.bind("<ButtonPress-1>", self.canvas_down)
        canvas.bind("<Delete>", lambda _e: self.delete())
        canvas.bind("<Control-c>", lambda _e: self.copy())
        canvas.bind("<Double-Button-1>", self.canvas_double)
        canvas.bind("<B1-Motion>", self.drag_motion)
        canvas.bind("<ButtonRelease-1>", self.canvas_up)
        canvas.bind("<MouseWheel>", lambda e, c=canvas: self.scroll_canvas(c, "y", "scroll", -int(e.delta/120), "units"))
        canvas.bind("<Button-4>", lambda _e, c=canvas: self.scroll_canvas(c, "y", "scroll", -1, "units"))
        canvas.bind("<Button-5>", lambda _e, c=canvas: self.scroll_canvas(c, "y", "scroll", 1, "units"))
        canvas.bind("<ButtonPress-2>", lambda e, c=canvas: c.scan_mark(e.x, e.y))
        canvas.bind("<B2-Motion>", lambda e, c=canvas: self.pan_canvas(e, c))
        self.workspace_pages[name] = page
        self.workspace_canvases[name] = canvas

    def on_workspace_tab_changed(self, _event=None):
        selected = self.workspace_tabs.select()
        if not selected:
            return
        page = self.workspace_tabs.nametowidget(selected)
        name = next((name for name, candidate in self.workspace_pages.items() if candidate is page), None)
        if name is None or name == self.active_workspace:
            return
        self.activate_workspace(name)

    def activate_workspace(self, name):
        self.active_workspace = name
        self.nodes = self.workspaces[name]["blocks"]
        self.canvas = self.workspace_canvases[name]
        self.selected = None
        self.refresh()

    def rebuild_workspace_tabs(self):
        for page in self.workspace_tabs.tabs():
            widget = self.workspace_tabs.nametowidget(page)
            self.workspace_tabs.forget(widget)
            widget.destroy()
        self.workspace_pages.clear()
        self.workspace_canvases.clear()
        for name in self.workspaces:
            self.add_workspace_page(name)
        self.workspace_tabs.select(self.workspace_pages[self.active_workspace])
        self.canvas = self.workspace_canvases[self.active_workspace]

    def add_workspace(self):
        name = simpledialog.askstring("New workspace", "Filename (.cpp, .hpp, or .h)",
                                      initialvalue="include/new_type.hpp", parent=self)
        if not name:
            return
        try:
            workspace_name(name)
            if any(existing.lower() == name.lower() for existing in self.workspaces) \
                    or any(existing.lower() == name.lower() for existing in self.files):
                raise ValueError("A project file already uses that path.")
        except ValueError as error:
            messagebox.showerror("Invalid workspace", str(error), parent=self)
            return
        self.workspaces[name] = {"type": workspace_type(name), "blocks": [], "dependencies": []}
        self.add_workspace_page(name)
        self.workspace_tabs.select(self.workspace_pages[name])
        self.activate_workspace(name)
        self.dirty = True
        self.refresh()

    def rename_workspace(self):
        old = self.active_workspace
        if old == "main.cpp":
            messagebox.showinfo("Rename workspace", "main.cpp is required and cannot be renamed.", parent=self)
            return
        name = simpledialog.askstring("Rename workspace", "New filename", initialvalue=old, parent=self)
        if not name or name == old:
            return
        try:
            workspace_name(name)
            if any(existing.lower() == name.lower() for existing in self.workspaces if existing != old) \
                    or any(existing.lower() == name.lower() for existing in self.files):
                raise ValueError("A project file already uses that path.")
        except ValueError as error:
            messagebox.showerror("Invalid workspace", str(error), parent=self)
            return
        self.workspaces = {name if key == old else key: value
                           for key, value in self.workspaces.items()}
        page = self.workspace_pages.pop(old)
        canvas = self.workspace_canvases.pop(old)
        self.workspace_pages[name] = page
        self.workspace_canvases[name] = canvas
        for obj in self.scene_objects:
            if obj.get("script") == old: obj["script"] = name
        self.workspace_tabs.tab(page, text=self.workspace_tab_label(name))
        self.activate_workspace(name)
        self.dirty = True
        self.refresh()
        self.populate_scene_tree()

    def delete_workspace(self):
        name = self.active_workspace
        if name == "main.cpp":
            messagebox.showinfo("Delete workspace", "main.cpp is required and cannot be deleted.", parent=self)
            return
        dependencies = workspace_dependencies(self.workspaces)
        dependents = [source for source, includes in dependencies.items() if name in includes]
        message = "Delete " + name + "?"
        if dependents:
            message += "\n\nThese workspaces depend on it:\n" + "\n".join(dependents)
        if not messagebox.askyesno("Delete workspace", message, parent=self):
            return
        self.remove_workspace(name)

    def remove_workspace(self, name):
        if name == "main.cpp" or name not in self.workspaces: return
        page = self.workspace_pages.pop(name)
        self.workspace_canvases.pop(name)
        self.workspace_tabs.forget(page)
        page.destroy()
        self.workspaces.pop(name)
        for obj in self.scene_objects:
            if obj.get("script") == name: obj.pop("script", None)
        self.activate_workspace("main.cpp")
        self.workspace_tabs.select(self.workspace_pages["main.cpp"])
        self.dirty = True
        self.refresh()
        self.populate_scene_tree()

    def flatten(self, nodes=None, depth=0, parent=None, key=""):
        if nodes is None: nodes = self.nodes
        result = []
        for i, b in enumerate(nodes):
            result.append((b, nodes, i, depth, parent, key))
            for childkey in ("body", "otherwise"):
                if childkey in b:
                    result.extend(self.flatten(b[childkey], depth + 1, b, childkey))
        return result

    def locate(self, b):
        return next((r for r in self.flatten() if r[0] is b), None)

    def refresh(self, changed=False):
        if changed: self.dirty = True
        self.title("CScratch" + (" — " + os.path.basename(self.path) if self.path else "") + (" *" if self.dirty else ""))
        self.source.configure(state="normal")
        self.source.delete("1.0", "end")
        self.source.insert("1.0", self.current_workspace_source())
        self.source.configure(state="disabled")
        self.draw(animate=changed)
        self.inspect()
        if changed and getattr(self, "project_dock", None): self.queue_preview()

    def current_workspace_source(self):
        dependencies = workspace_dependencies(self.workspaces)
        for name, items in dependencies.items():
            self.workspaces[name]["dependencies"] = items
        blocks = resolve_blocks(self.workspaces[self.active_workspace]["blocks"], self.active_workspace, self.scene_objects)
        if self.active_workspace == "main.cpp":
            return self.configure_runtime(append_project_includes(generate(blocks, self.main_signature),
                                           dependencies[self.active_workspace], blocks))
        if workspace_type(self.active_workspace) == "header":
            return self.configure_runtime(generate_header(blocks, dependencies[self.active_workspace]))
        return self.configure_runtime(generate_translation_unit(blocks, None, dependencies[self.active_workspace]))

    def configure_runtime(self, source):
        w, h = self.resolution
        return source.replace("const float W = 960, H = 720, S = 3;",
                              f"const float W = {w}, H = {h}, S = 3;")

    def generated_project_sources(self):
        main, generated, cycles = generate_workspaces(self.workspaces, self.main_signature, self.scene_objects, self.resolution)
        return self.configure_runtime(main), {k: self.configure_runtime(v) for k,v in generated.items()}, cycles

    def project_files_with_generated(self, generated):
        files = dict(self.files)
        used = {name.lower() for name in files}
        for name, source in generated.items():
            if name.lower() in used:
                raise ValueError("A visual workspace conflicts with project file " + name)
            files[name] = source
            used.add(name.lower())
        if self.project_type == "desktop" and self.desktop_ui:
            if "ui/main.ui" in files: raise ValueError("ui/main.ui already exists.")
            files["ui/main.ui"] = qt_ui(self.desktop_ui)
        return files

    def project_uses(self, predicate):
        return any(predicate(resolve_blocks(workspace["blocks"], name, self.scene_objects))
                   for name, workspace in self.workspaces.items())

    @staticmethod
    def format_cycles(cycles):
        return "\n".join("Circular header dependency: " + " -> ".join(cycle)
                         for cycle in cycles)

    def inspect(self):
        for w in self.inspector.winfo_children(): w.destroy()
        b = self.selected
        if b is None or not self.locate(b):
            ttk.Label(self.inspector, text="Select a block to edit its fields.").pack(anchor="w")
            return
        fields = b["fields"]
        if not fields:
            ttk.Label(self.inspector, text="This block has no editable fields.").pack(anchor="w")
        for name, value in fields.items():
            row = ttk.Frame(self.inspector)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=name.capitalize(), width=10).pack(side="left")
            is_target = (name == "target" and b["kind"] in BLOCK_DIMENSIONS or
                         name == "name" and b["kind"] in ("scene_position", "scene_visible"))
            choices = targets_for(b["kind"], self.active_workspace, self.scene_objects, self.workspaces) if is_target else []
            display_to_target = dict(choices)
            target_to_display = {target: title for title, target in choices}
            var = tk.StringVar(value=target_to_display.get(value, value))
            options = field_choices(b["kind"], name, self.nodes, b, self.scene_objects, self.workspaces)
            if is_target:
                entry = ttk.Combobox(row, textvariable=var, values=list(display_to_target))
            elif options or name in VARIABLE_FIELDS.get(b["kind"], ()):
                entry = ttk.Combobox(row, textvariable=var, values=options)
            else:
                entry = ttk.Entry(row, textvariable=var)
            entry.pack(side="left", fill="x", expand=True)
            if name in ("value", "condition", "args", "a", "b") and b["kind"] not in REPORTERS:
                def edit_input(v=var, block=b):
                    edit_reporter(self, v.get(), v.set, tuple(variables_at(self.nodes, block)), self.scene_objects)
                ttk.Button(row, text="Block…", command=edit_input).pack(side="right")
            if name in ("value", "condition", "args", "a", "b") and b["kind"] not in REPORTERS:
                names = tuple(variables_at(self.nodes, b))
                if names:
                    menu = ttk.Menubutton(row, text="Variables")
                    popup = tk.Menu(menu, tearoff=False)
                    for item in names: popup.add_command(label=item, command=lambda n=item, v=var: v.set(n))
                    menu.configure(menu=popup); menu.pack(side="right")
            if name in ("code", "signature"):
                def edit_field(v=var, title=name):
                    win = tk.Toplevel(self)
                    win.title("Edit " + title)
                    win.geometry("720x450")
                    win.transient(self)
                    win.grab_set()
                    text = tk.Text(win, undo=True, wrap="none", font=("Consolas", 11))
                    text.pack(fill="both", expand=True, padx=8, pady=8)
                    text.insert("1.0", v.get())
                    def apply():
                        v.set(text.get("1.0", "end-1c"))
                        win.destroy()
                    ttk.Button(win, text="Apply", command=apply).pack(pady=5)
                    text.focus_set()
                ttk.Button(row, text="Edit…", command=edit_field).pack(side="right", padx=3)
            def update(*args, key=name, v=var, block=b, mapping=display_to_target):
                block["fields"][key] = mapping.get(v.get(), v.get())
                self.dirty = True
                self.title("CScratch" + (" — " + os.path.basename(self.path) if self.path else "") + " *")
                self.source.configure(state="normal")
                self.source.delete("1.0", "end")
                self.source.insert("1.0", self.current_workspace_source())
                self.source.configure(state="disabled")
                self.draw()
            var.trace_add("write", update)

    def toggle_properties(self):
        self.properties_visible = not self.properties_visible
        if self.properties_visible:
            self.inspector.pack(fill="x", pady=(8, 0))
            self.inspect()
        else:
            self.inspector.pack_forget()

    def move(self, delta):
        r = self.locate(self.selected)
        if r and 0 <= r[2]+delta < len(r[1]):
            r[1][r[2]], r[1][r[2]+delta] = r[1][r[2]+delta], r[1][r[2]]
            self.refresh(True)
    def indent(self):
        r = self.locate(self.selected)
        if r and r[2] > 0 and "body" in r[1][r[2]-1] and self.selected["kind"] not in ROOT_ONLY:
            parent = r[1][r[2]-1]
            parent["body"].append(r[1].pop(r[2]))
            self.refresh(True)
    def outdent(self):
        r = self.locate(self.selected)
        if r and r[4]:
            p = self.locate(r[4])
            b = r[1].pop(r[2])
            p[1].insert(p[2]+1, b)
            self.refresh(True)
    def copy(self):
        r = self.locate(self.selected)
        if r:
            b = json.loads(json.dumps(self.selected))
            if r[1] is self.nodes:
                b.pop("pos", None)
                if b["kind"] in ROOT_ONLY:
                    b["pos"] = [self.selected.get("pos", [35, 45])[0]+35,
                                self.selected.get("pos", [35, 45])[1]+65]
                    b.pop("linked", None)
                else: b["linked"] = True
            r[1].insert(r[2]+1, b)
            self.selected = b
            self.refresh(True)
    def delete(self):
        r = self.locate(self.selected)
        if r:
            if (r[1] is self.nodes and "pos" in self.selected and r[2]+1 < len(self.nodes)
                    and self.nodes[r[2]+1].get("linked")):
                self.nodes[r[2]+1]["pos"] = self.selected["pos"]
                self.nodes[r[2]+1].pop("linked", None)
            r[1].pop(r[2])
            self.selected = None
            self.refresh(True)

    def discard_ok(self):
        if not self.dirty: return True
        answer = messagebox.askyesnocancel("Unsaved project", "Save changes first?")
        if answer is None: return False
        if answer: return self.save()
        return True
    def toggle_source(self):
        if self.show_source.get():
            self.panes.insert(1, self.source_pane, weight=2)
        else:
            self.panes.forget(self.source_pane)

    def toggle_output(self):
        visible = str(self.output_panel) in self.layout_panes.panes()
        if self.show_output.get():
            if not visible:
                self.layout_panes.add(self.output_panel, weight=1)
                def size_console():
                    if str(self.output_panel) not in self.layout_panes.panes(): return
                    height = self.layout_panes.winfo_height()
                    if height > 1:
                        self.layout_panes.sashpos(0, max(80, height - min(self.console_height, height//2)))
                self.after_idle(size_console)
        elif visible:
            self.console_height = max(120, self.layout_panes.winfo_height() - self.layout_panes.sashpos(0))
            self.layout_panes.forget(self.output_panel)

    def template(self, vulkan):
        nodes = sample()
        if vulkan:
            header = configured("include", header="vulkan/vulkan.h")
            vector = configured("include", header="vector")
            probe = configured("vulkan", code=VULKAN_PROBE)
            nodes = [header, vector, probe]
        self.load_template(nodes, vulkan)

    def load_template(self, nodes, vulkan=False, project_type=None):
        if not self.discard_ok(): return
        self.nodes = nodes
        self.active_workspace = "main.cpp"
        self.workspaces = {"main.cpp": {"type": "main", "blocks": self.nodes, "dependencies": []}}
        self.rebuild_workspace_tabs()
        self.files, self.vulkan, self.cmake_extra = {}, vulkan, ""
        self.assets = {}
        if project_type is not None:
            self.project_type = project_type
            self.scene_objects, self.desktop_ui = [], []
            self.configure_project_panels()
        self.main_signature = "int main()"
        self.path, self.selected, self.dirty = None, None, True
        self.refresh()

    def project_dialog(self):
        win = tk.Toplevel(self)
        win.title("Project files")
        win.geometry("850x560")
        win.transient(self)
        win.grab_set()
        enabled = tk.BooleanVar(value=self.vulkan)
        def toggle():
            self.vulkan = enabled.get()
            self.dirty = True
            self.refresh()
        ttk.Checkbutton(win, text="Link Vulkan (requires Vulkan SDK and CMake)",
                        variable=enabled, command=toggle).pack(anchor="w", padx=10, pady=8)
        signature_row = ttk.Frame(win)
        signature_row.pack(fill="x", padx=10, pady=4)
        ttk.Label(signature_row, text="Main signature").pack(side="left", padx=(0, 8))
        signature = tk.StringVar(value=self.main_signature)
        ttk.Entry(signature_row, textvariable=signature).pack(side="left", fill="x", expand=True)
        def update_signature(*args):
            self.main_signature = signature.get().strip() or "int main()"
            self.dirty = True
        signature.trace_add("write", update_signature)
        def edit_cmake():
            dialog = tk.Toplevel(win)
            dialog.title("Additional CMake commands")
            dialog.geometry("700x380")
            dialog.transient(win)
            dialog.grab_set()
            ttk.Label(dialog, text="Add packages, libraries, or build options for blockcpp_app.").pack(anchor="w", padx=8, pady=6)
            text = tk.Text(dialog, undo=True, font=("Consolas", 11))
            text.pack(fill="both", expand=True, padx=8)
            text.insert("1.0", self.cmake_extra)
            def finish(apply=False):
                if apply:
                    self.cmake_extra = text.get("1.0", "end-1c")
                    self.dirty = True
                dialog.destroy()
                win.grab_set()
            ttk.Button(dialog, text="Apply", command=lambda: finish(True)).pack(pady=6)
            dialog.protocol("WM_DELETE_WINDOW", finish)
        ttk.Button(win, text="Additional CMake commands…", command=edit_cmake).pack(anchor="w", padx=10)
        def manage_assets():
            dialog = tk.Toplevel(win)
            dialog.title("Project assets")
            dialog.geometry("440x300")
            dialog.transient(win)
            dialog.grab_set()
            items = tk.Listbox(dialog)
            items.pack(fill="both", expand=True, padx=8, pady=8)
            def update():
                items.delete(0, "end")
                for name in self.assets: items.insert("end", name)
            def import_asset():
                path = filedialog.askopenfilename(parent=dialog, title="Import asset")
                if not path: return
                name = simpledialog.askstring("Asset path", "Path inside project", initialvalue=Path(path).name, parent=dialog)
                if not name: return
                try:
                    asset_name(name)
                    if any(n.lower() == name.lower() for n in self.assets):
                        raise ValueError("An asset with this path already exists.")
                    raw = Path(path).read_bytes()
                    size = None
                    if self.project_type == "2d" and Path(name).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"):
                        from svg_render import sprite_size
                        size = sprite_size(raw, Path(name).suffix.lower())
                    self.assets[name] = base64.b64encode(raw).decode("ascii")
                    if size: self.add_scene_entity("sprite", name, size)
                    self.dirty = True
                    update()
                except (ValueError, OSError, ImportError) as e: messagebox.showerror("Import failed", str(e), parent=dialog)
            def remove_asset():
                choice = items.curselection()
                if choice:
                    self.delete_project_asset(items.get(choice[0]), dialog)
                    update()
            def finish():
                dialog.destroy()
                win.grab_set()
            ttk.Button(dialog, text="Import", command=import_asset).pack(side="left", padx=8, pady=8)
            ttk.Button(dialog, text="Remove", command=remove_asset).pack(side="left")
            ttk.Button(dialog, text="Done", command=finish).pack(side="right", padx=8)
            dialog.protocol("WM_DELETE_WINDOW", finish)
            update()
        ttk.Button(win, text="Manage assets…", command=manage_assets).pack(anchor="w", padx=10, pady=3)
        body = ttk.Panedwindow(win, orient="horizontal")
        body.pack(fill="both", expand=True, padx=8, pady=8)
        left = ttk.Frame(body)
        right = ttk.Frame(body)
        body.add(left, weight=1)
        body.add(right, weight=4)
        listing = tk.Listbox(left, exportselection=False, width=24)
        listing.pack(fill="both", expand=True)
        editor = tk.Text(right, undo=True, wrap="none", font=("Consolas", 11))
        editor.pack(fill="both", expand=True)
        current = [None]
        def populate():
            listing.delete(0, "end")
            for name in self.files: listing.insert("end", name)
        def flush():
            if current[0] in self.files:
                content = editor.get("1.0", "end-1c")
                if content != self.files[current[0]]:
                    self.files[current[0]] = content
                    self.dirty = True
                    self.refresh()
        def select(event=None):
            choice = listing.curselection()
            if not choice: return
            name = listing.get(choice[0])
            if name == current[0]: return
            flush()
            current[0] = name
            editor.delete("1.0", "end")
            editor.insert("1.0", self.files[name])
            editor.edit_reset()
        def add():
            name = simpledialog.askstring("New file", "Relative path, e.g. src/app.cpp", parent=win)
            if not name: return
            try: project_name(name)
            except ValueError as e:
                messagebox.showerror("Invalid name", str(e), parent=win)
                return
            if any(n.lower() == name.lower() for n in self.files):
                messagebox.showerror("File exists", name, parent=win)
                return
            if any(n.lower() == name.lower() for n in self.workspaces):
                messagebox.showerror("File exists", name, parent=win)
                return
            flush()
            self.files[name] = ""
            self.dirty = True
            populate()
            listing.selection_set(list(self.files).index(name))
            select()
        def remove():
            choice = listing.curselection()
            if not choice: return
            name = listing.get(choice[0])
            if not messagebox.askyesno("Remove file", "Remove " + name + " from this project?", parent=win): return
            self.files.pop(name)
            current[0] = None
            editor.delete("1.0", "end")
            self.dirty = True
            populate()
        def close():
            flush()
            win.destroy()
        listing.bind("<<ListboxSelect>>", select)
        ttk.Button(left, text="Add file", command=add).pack(fill="x")
        ttk.Button(left, text="Remove file", command=remove).pack(fill="x")
        ttk.Button(win, text="Done", command=close).pack(pady=5)
        win.protocol("WM_DELETE_WINDOW", close)
        populate()

    def export_project(self):
        folder = filedialog.askdirectory(title="Choose an empty project folder")
        if not folder: return
        try:
            if any(Path(folder).iterdir()):
                messagebox.showerror("Export project", "Choose an empty folder to avoid overwriting files.")
                return
            main_source, generated, cycles = self.generated_project_sources()
            files = self.project_files_with_generated(generated)
            write_project(folder, main_source, files, self.vulkan, self.cmake_extra,
                          self.project_uses(uses_raylib), self.project_uses(uses_events), self.assets)
            if self.project_type in ("2d", "3d"):
                for module in ("cscratch_player.py", "vulkan_preview.py", "vulkan_pipeline.py", "spirv_shaders.py",
                               "preview_scene.py", "svg_support.py", "svg_render.py", "simple_svg.py",
                               "image_pixels.py", "input_bridge.py", "requirements.txt", "requirements-svg.txt"):
                    shutil.copy2(Path(__file__).with_name(module), Path(folder)/module)
                scene_doc = {"project_type":self.project_type, "resolution":self.resolution,
                             "scene_objects":self.scene_objects, "asset_paths":list(self.assets)}
                (Path(folder)/"cscratch_scene.json").write_text(json.dumps(scene_doc, indent=2), encoding="utf-8")
            if cycles:
                messagebox.showwarning("Circular header dependencies", self.format_cycles(cycles), parent=self)
            self.status.configure(text="Project exported to " + folder)
        except (OSError, ValueError) as e: messagebox.showerror("Export failed", str(e))

    def export_scratch(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".sb3", filetypes=[("Scratch 3 project", "*.sb3")])
        if not path:
            return
        workspaces = {name: entry["blocks"] for name, entry in self.workspaces.items()}
        try:
            write_sb3(path, workspaces, self.assets, self.scene_objects, self.project_type)
        except (OSError, ScratchExportError) as exc:
            messagebox.showerror("Scratch export failed", str(exc), parent=self)
            return
        self.status.configure(text="Scratch 3 project exported to " + path)

    def new(self):
        if self.on_home:
            return self.go_home()
        if self.discard_ok():
            self.nodes, self.selected, self.path, self.dirty = [], None, None, False
            self.active_workspace = "main.cpp"
            self.workspaces = {"main.cpp": {"type": "main", "blocks": self.nodes, "dependencies": []}}
            self.rebuild_workspace_tabs()
            self.files, self.vulkan = {}, False
            self.assets = {}
            self.cmake_extra = ""
            self.main_signature = "int main()"
            self.scene_objects, self.desktop_ui = [], []
            self.refresh()

    def go_home(self):
        if not self.on_home or not self.discard_ok(): return
        callback = self.on_home
        self.stop()
        if self.preview_renderer: self.preview_renderer.close()
        self.destroy()
        try: self.temp.cleanup()
        except OSError: pass
        callback()
    def save(self):
        path = self.path or filedialog.asksaveasfilename(defaultextension=".bcp.json", filetypes=[("BlockCpp project", "*.bcp.json"), ("JSON", "*.json")])
        if not path: return False
        try:
            main_source, generated, _ = self.generated_project_sources()
            workspace_data = {name: {"type": workspace_type(name), "blocks": entry["blocks"],
                                     "dependencies": entry.get("dependencies", [])}
                              for name, entry in self.workspaces.items()}
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": 3, "blocks": self.workspaces["main.cpp"]["blocks"],
                           "workspaces": workspace_data, "active_workspace": self.active_workspace,
                           "files": self.files, "vulkan": self.vulkan,
                           "cmake_extra": self.cmake_extra, "main_signature": self.main_signature,
                           "assets": self.assets, "name": self.project_name,
                           "project_type": self.project_type, "resolution": self.resolution,
                           "scene_objects": self.scene_objects, "desktop_ui": self.desktop_ui}, f, indent=2)
            self.path, self.dirty = path, False
            try:
                from project_hub import remember
                remember(path)
            except OSError: pass
            self.refresh()
            return True
        except OSError as e:
            messagebox.showerror("Save failed", str(e))
            return False
    def open(self):
        if not self.discard_ok(): return
        path = filedialog.askopenfilename(filetypes=[("BlockCpp project", "*.bcp.json *.json"), ("All files", "*")])
        if not path: return
        self.load_project(path)

    def load_project(self, path):
        try:
            with open(path, encoding="utf-8-sig") as f: project = json.load(f)
            files = project.get("files", {})
            if not isinstance(files, dict) or not all(isinstance(v, str) and project_name(k) for k, v in files.items()):
                raise ValueError("Invalid project files")
            assets = project.get("assets", {})
            if not isinstance(assets, dict): raise ValueError("Invalid assets")
            for name, data in assets.items():
                asset_name(name)
                base64.b64decode(data, validate=True)
            def validate(items, depth=0):
                if not isinstance(items, list) or depth > 100: raise ValueError("Invalid block list")
                for b in items:
                    k = b["kind"]
                    if k not in SPECS or not isinstance(b["fields"], dict): raise ValueError("Invalid block")
                    if set(b["fields"]) != set(SPECS[k][2]) or not all(isinstance(v, str) for v in b["fields"].values()):
                        raise ValueError("Invalid fields")
                    for key in ("body", "otherwise"):
                        if key in b: validate(b[key], depth+1)
                    if SPECS[k][3] and "body" not in b: raise ValueError("Missing block body")
                    if k == "else" and "otherwise" not in b: raise ValueError("Missing else body")
            if "workspaces" in project:
                raw_workspaces = project["workspaces"]
                if not isinstance(raw_workspaces, dict):
                    raise ValueError("Invalid workspaces")
                workspaces = {}
                for name, entry in raw_workspaces.items():
                    workspace_name(name)
                    if any(existing.lower() == name.lower() for existing in workspaces):
                        raise ValueError("Duplicate workspace filename: " + name)
                    if not isinstance(entry, dict) or not isinstance(entry.get("blocks"), list):
                        raise ValueError("Invalid workspace " + name)
                    kind = workspace_type(name)
                    if entry.get("type", kind) != kind:
                        raise ValueError("Workspace type does not match its filename: " + name)
                    dependencies = entry.get("dependencies", [])
                    if not isinstance(dependencies, list) or not all(isinstance(dep, str) for dep in dependencies):
                        raise ValueError("Invalid workspace dependencies: " + name)
                    for dependency in dependencies:
                        workspace_name(dependency)
                    validate(entry["blocks"])
                    workspaces[name] = {"type": kind, "blocks": entry["blocks"],
                                        "dependencies": dependencies}
                if "main.cpp" not in workspaces:
                    raise ValueError("Project is missing the required main.cpp workspace.")
            else:
                nodes = project["blocks"]
                validate(nodes)
                workspaces = {"main.cpp": {"type": "main", "blocks": nodes, "dependencies": []}}
            if any(name.lower() in {file.lower() for file in files} for name in workspaces):
                raise ValueError("A visual workspace conflicts with a project source file.")
            active = "main.cpp"
            self.workspaces, self.active_workspace = workspaces, active
            self.nodes = workspaces[active]["blocks"]
            self.path, self.selected, self.dirty = path, None, False
            self.files, self.vulkan = files, bool(project.get("vulkan", False))
            self.assets = assets
            kind = project.get("project_type", "terminal")
            self.project_type = kind if kind in PROJECT_TYPES else "terminal"
            size = project.get("resolution", [960, 720])
            self.resolution = size if (isinstance(size, list) and len(size) == 2
                and all(isinstance(n, int) and 64 <= n <= 4096 for n in size)) else [960, 720]
            self.project_name = str(project.get("name", Path(path).stem))
            self.scene_objects = project.get("scene_objects", [])
            self.desktop_ui = project.get("desktop_ui", [])
            self.scene_selection = None
            self.cmake_extra = str(project.get("cmake_extra", ""))
            self.main_signature = str(project.get("main_signature", "int main()"))
            self.rebuild_workspace_tabs()
            self.configure_project_panels()
            self.refresh()
        except (OSError, ValueError, KeyError, TypeError) as e: messagebox.showerror("Open failed", str(e))
    def export(self):
        extension = Path(self.active_workspace).suffix
        path = filedialog.asksaveasfilename(
            defaultextension=extension,
            initialfile=Path(self.active_workspace).name,
            filetypes=[("C++ source and headers", "*.cpp *.h *.hpp")])
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f: f.write(self.current_workspace_source())
            except OSError as e: messagebox.showerror("Export failed", str(e))
    def settings(self):
        win = tk.Toplevel(self)
        win.title("Settings")
        win.transient(self)
        ttk.Label(win, text="Compiler name or full path (Auto detects one)").pack(padx=16, pady=10)
        v = tk.StringVar(value=self.compiler)
        ttk.Entry(win, textvariable=v, width=52).pack(padx=16)
        wobbly = tk.BooleanVar(value=self.wobbly_blocks)
        ttk.Checkbutton(win, text="Wobbly blocks (springy motion while dragging)",
                        variable=wobbly).pack(anchor="w", padx=16, pady=10)
        def accept():
            self.compiler = v.get().strip() or "Auto"
            self.wobbly_blocks = wobbly.get()
            win.destroy()
        ttk.Button(win, text="Save", command=accept).pack(pady=12)
    def detect(self):
        if self.compiler != "Auto": return shutil.which(self.compiler) or (self.compiler if os.path.isfile(self.compiler) else None)
        return next((p for name in ("g++", "clang++", "cl") if (p := shutil.which(name))), None)
    def log(self, text):
        self.output.insert("end", text)
        self.output.see("end")
    def run(self, run_after=True):
        if self.busy: return
        self.console_wants_input = run_after and self.project_uses(uses_console_input)
        self.console_line.set("")
        try: self.frame_path.unlink(missing_ok=True)
        except OSError: pass
        self.runtime_scene, self.frame_stamp = None, None
        self.show_output.set(True)
        self.toggle_output()
        if (len(self.workspaces) > 1 or self.vulkan or self.files or self.assets
                or self.cmake_extra.strip() or self.project_uses(uses_raylib)):
            return self.run_project(run_after)
        compiler = self.detect()
        self.output.delete("1.0", "end")
        if not compiler:
            self.log("No C++ compiler found.\nBuild failed helper:\n"
                     "- Install GCC or Clang, or select an installed compiler in Settings.\n")
            return
        src = os.path.join(self.temp.name, "main.cpp")
        exe = os.path.join(self.temp.name, "program.exe" if os.name == "nt" else "program")
        try:
            with open(src, "w", encoding="utf-8") as f:
                f.write(self.current_workspace_source())
        except OSError as e:
            self.log(str(e))
            return
        if os.path.basename(compiler).lower() in ("cl", "cl.exe"):
            cmd = [compiler, "/nologo", "/EHsc", "/std:c++17", src, "/Fe:" + exe]
        else:
            cmd = [compiler, "-std=c++17", "-Wall", "-Wextra", src, "-o", exe]
            if self.project_uses(uses_events) and os.name != "nt": cmd.append("-pthread")
        data = None
        workdir = str(Path(self.path).resolve().parent) if self.path else os.getcwd()
        self.busy = True
        self.cancel.clear()
        self.runbtn.configure(state="disabled")
        self.buildbtn.configure(state="disabled")
        self.status.configure(text="Building…")
        self.log("Building with " + compiler + "\n")
        run_env = os.environ.copy()
        run_env["CSCRATCH_FRAME_PATH"] = str(self.frame_path)
        run_env["CSCRATCH_INPUT_PATH"] = str(Path(self.temp.name)/"input.txt")
        def worker():
            try:
                if not self.execute_command(cmd, self.temp.name, env=run_env, diagnose=True): return
                self.events.put(("log", "Build succeeded." + (" Running…" if run_after else "") + "\n"))
                if run_after and not self.cancel.is_set():
                    if self.execute_command([exe], workdir, data, run_env, interactive=True):
                        self.events.put(("log", "\nProgram exited successfully.\n"))
            except OSError as e: self.events.put(("log", str(e) + "\n"))
            finally:
                if self.cancel.is_set(): self.events.put(("log", "Stopped.\n"))
                self.events.put(("done", ""))
        threading.Thread(target=worker, daemon=True).start()
    def run_project(self, run_after=True):
        cmake = shutil.which("cmake")
        if not cmake:
            self.output.delete("1.0", "end")
            self.log("CMake is required for multi-file and Vulkan projects.\n"
                     "Build failed helper:\n- Install CMake and ensure it is available on PATH.\n")
            return
        self.output.delete("1.0", "end")
        try:
            root = Path(tempfile.mkdtemp(prefix="project-", dir=self.temp.name))
            src, build = root / "src", root / "build"
            main_source, generated, cycles = self.generated_project_sources()
            files = self.project_files_with_generated(generated)
            if cycles:
                self.log(self.format_cycles(cycles) + "\n")
            write_project(src, main_source, files, self.vulkan, self.cmake_extra,
                          self.project_uses(uses_raylib), self.project_uses(uses_events), self.assets)
        except (OSError, ValueError) as e:
            self.log(str(e) + "\n")
            return
        run_env = os.environ.copy()
        runtime_paths = cmake_runtime_paths(run_env.get("CMAKE_PREFIX_PATH", ""))
        if runtime_paths:
            run_env["PATH"] = os.pathsep.join(runtime_paths + [run_env.get("PATH", "")])
        commands = [
            line_buffered_command(cmake_configure_command(
                cmake, src, build, "Debug", run_env.get("CMAKE_PREFIX_PATH", ""))),
            line_buffered_command([cmake, "--build", str(build), "--config", "Debug"]),
        ]
        workdir = str(Path(self.path).resolve().parent) if self.path else os.getcwd()
        run_env["BLOCKCPP_ASSET_DIR"] = str(src)
        run_env["BLOCKCPP_SHADER_DIR"] = str(build / "shaders")
        run_env["CSCRATCH_FRAME_PATH"] = str(self.frame_path)
        run_env["CSCRATCH_INPUT_PATH"] = str(Path(self.temp.name)/"input.txt")
        self.busy = True
        self.cancel.clear()
        self.runbtn.configure(state="disabled")
        self.buildbtn.configure(state="disabled")
        self.status.configure(text="Building project…")
        def worker():
            try:
                for index, command in enumerate(commands):
                    if self.cancel.is_set(): return
                    stage = "Configuring with CMake…" if index == 0 else "Compiling project…"
                    self.events.put(("status", stage))
                    self.events.put(("log", " ".join(command) + "\n"))
                    if not self.execute_command(command, root, env=run_env, diagnose=True): return
                if not run_after:
                    self.events.put(("log", "Build succeeded.\n"))
                    return
                suffix = ".exe" if os.name == "nt" else ""
                candidates = [build / "bin" / ("blockcpp_app" + suffix),
                              build / "bin" / "Debug" / ("blockcpp_app" + suffix)]
                exe = next((p for p in candidates if p.is_file()), None)
                if not exe:
                    self.events.put(("log", "Built executable was not found.\n"))
                    return
                if self.cancel.is_set(): return
                self.events.put(("log", "Build succeeded. Running…\n"))
                if self.execute_command([str(exe)], workdir, env=run_env, interactive=True):
                    self.events.put(("log", "\nProgram exited successfully.\n"))
            except OSError as e: self.events.put(("log", str(e) + "\n"))
            finally:
                if self.cancel.is_set(): self.events.put(("log", "Stopped.\n"))
                self.events.put(("done", ""))
        threading.Thread(target=worker, daemon=True).start()

    def execute_command(self, command, cwd, data=None, env=None, interactive=False, diagnose=False):
        proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", env=env,
                                start_new_session=os.name != "nt")
        self.proc = proc
        if self.cancel.is_set(): proc.terminate()
        with self.input_lock:
            try:
                if data:
                    proc.stdin.write(data if data.endswith("\n") else data + "\n")
                    proc.stdin.flush()
                if interactive:
                    self.input_proc = proc
                    self.events.put(("input_ready", ""))
                else:
                    proc.stdin.close()
            except (BrokenPipeError, OSError, ValueError): pass
        # Read available output without waiting for a newline, so prompts appear immediately.
        decoder = codecs.getincrementaldecoder(locale.getpreferredencoding(False))(errors="replace")
        captured = []
        try:
            while True:
                chunk = proc.stdout.buffer.read1(4096)
                if not chunk: break
                text = decoder.decode(chunk)
                if text:
                    captured.append(text)
                    self.events.put(("log", text))
            tail = decoder.decode(b"", final=True)
            if tail:
                captured.append(tail)
                self.events.put(("log", tail))
        finally:
            proc.stdout.close()
            with self.input_lock:
                if self.input_proc is proc: self.input_proc = None
                try: proc.stdin.close()
                except (BrokenPipeError, OSError): pass
            if interactive: self.events.put(("input_closed", ""))
        code = proc.wait()
        self.proc = None
        if code:
            self.events.put(("log", "\nExited with code " + str(code) + "\n"))
            if diagnose and not self.cancel.is_set():
                self.events.put(("log", explain_build_failure("".join(captured)) + "\n"))
        return code == 0 and not self.cancel.is_set()

    def send_console_line(self):
        line = self.console_line.get()
        with self.input_lock:
            proc = self.input_proc
            if not proc or proc.poll() is not None: return
            try:
                proc.stdin.write(line + "\n")
                proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                self.status.configure(text="Program input closed")
                return
        self.console_line.set("")
        self.log("> " + line + "\n")
        self.console_entry.focus_set()

    def end_console_input(self):
        with self.input_lock:
            if self.input_proc:
                try: self.input_proc.stdin.close()
                except (BrokenPipeError, OSError, ValueError): pass
                self.input_proc = None
        self.console_input_state(False)

    def console_input_state(self, ready):
        self.console_entry.configure(state="normal" if ready else "disabled")
        self.send_button.configure(state="normal" if ready else "disabled")
        self.eof_button.configure(state="normal" if ready else "disabled")
    def stop(self):
        self.cancel.set()
        p = self.proc
        if p and p.poll() is None:
            try: p.terminate()
            except OSError: pass
    def poll(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == "log": self.log(data)
                elif kind == "input_ready":
                    self.console_input_state(True)
                    self.status.configure(text="Running · enter input at >" if self.console_wants_input else "Running")
                    if self.console_wants_input:
                        self.console_entry.focus_set()
                elif kind == "input_closed":
                    self.console_input_state(False)
                elif kind == "status":
                    self.status.configure(text=data)
                elif kind == "done":
                    self.console_input_state(False)
                    self.busy = False
                    self.runbtn.configure(state="normal")
                    self.buildbtn.configure(state="normal")
                    self.status.configure(text="Ready")
        except queue.Empty: pass
        self.after(100, self.poll)
    def close(self):
        if not self.discard_ok(): return
        self.stop()
        if self.preview_renderer: self.preview_renderer.close()
        self.destroy()
        try: self.temp.cleanup()
        except OSError: pass

if __name__ == "__main__":
    Editor().mainloop()
