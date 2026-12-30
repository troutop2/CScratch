"""Resolve visual object targets to named scene properties."""
from object_model import BLOCK_DIMENSIONS, BLOCK_CATEGORIES, CATEGORY_DIMENSIONS
from sensing_blocks import decode, cpp_expression
import copy
import json
import re

SELF = "@self"
PREFIX = "@scene:"


def scene_dimension(obj):
    return "3D" if obj.get("kind") in ("cube", "mesh") else "2D"


def compatible(kind, obj):
    if kind in ("scene_position", "scene_visible"): return True
    return kind not in BLOCK_CATEGORIES and scene_dimension(obj) in BLOCK_DIMENSIONS.get(kind, set())


def owner_for(workspace, objects):
    return next((o for o in objects if o.get("script") == workspace), None)


def targets_for(kind, workspace, objects, workspaces=None):
    owner = owner_for(workspace, objects)
    choices = []
    if owner and compatible(kind, owner):
        choices.append(("This object (" + owner["name"] + ")", SELF))
    choices.extend((o["name"], PREFIX + o["name"]) for o in objects if compatible(kind, o))
    if workspaces:
        definitions = {}
        for page in workspaces.values():
            for block in page["blocks"]:
                if block["kind"] == "object_def":
                    fields = block["fields"]
                    category = fields["category"]
                    dimension = fields["dimension"] if category == "Custom" else CATEGORY_DIMENSIONS.get(category)
                    definitions[fields["name"]] = (category, dimension)
        seen = set()
        for page in workspaces.values():
            for block in page["blocks"]:
                if block["kind"] != "declare": continue
                fields = block["fields"]
                info = definitions.get(fields["type"])
                if not info: continue
                category, dimension = info
                if dimension not in BLOCK_DIMENSIONS.get(kind, set()): continue
                if kind in BLOCK_CATEGORIES and category not in BLOCK_CATEGORIES[kind]: continue
                if fields["name"] not in seen:
                    choices.append((fields["name"] + " (C++)", fields["name"]))
                    seen.add(fields["name"])
    return choices


def resolve_blocks(blocks, workspace, objects):
    result = copy.deepcopy(blocks)
    owner = owner_for(workspace, objects)
    by_name = {o["name"]: o for o in objects}
    quote = lambda s: json.dumps(s, ensure_ascii=False)

    def visit(nodes):
        for block in nodes:
            kind, fields = block["kind"], block["fields"]
            for key, value in list(fields.items()):
                node = decode(value)
                if node: fields[key] = cpp_expression(node, owner["name"] if owner else None)
                elif owner and isinstance(value, str):
                    fields[key] = value.replace("sc::mouseDown()", 'csinput::button("left")').replace(
                        "sc::mouseX()", "csinput::mouse_x()").replace("sc::mouseY()", "csinput::mouse_y()")
            if owner:
                name = quote(owner["name"])
                if kind == "sc_forever":
                    block["kind"] = "scene_loop"
                elif kind == "sc_waituntil":
                    block["kind"] = "scene_wait_until"
                elif kind == "sc_move":
                    code = f'csframe::move({name}, {fields["steps"]}, {float(owner.get("x",0))}, {float(owner.get("y",0))});'
                    block.update(kind="scene_property", fields={"code":code})
                elif kind in ("sc_right", "sc_left"):
                    sign = "" if kind == "sc_right" else "-"
                    code = f'csframe::turn({name}, {sign}({fields["degrees"]}));'
                    block.update(kind="scene_property", fields={"code":code})
                elif kind == "sc_goto":
                    code = f'csframe::set_number({name}, "x", {fields["x"]}); csframe::set_number({name}, "y", {fields["y"]});'
                    block.update(kind="scene_property", fields={"code":code})
                elif kind in ("sc_setx", "sc_sety"):
                    axis = "x" if kind == "sc_setx" else "y"
                    block.update(kind="scene_property", fields={"code":f'csframe::set_number({name}, "{axis}", {fields[axis]});'})
            if kind in ("scene_position", "scene_visible"):
                target = fields.get("name", "")
                if target == SELF or target.startswith(PREFIX):
                    obj = owner if target == SELF else by_name.get(target[len(PREFIX):])
                    if obj: fields["name"] = quote(obj["name"])
                    else:
                        block.update(kind="scene_property", fields={"code":
                            "static_assert(false, " + quote("Missing object target: " + target) + ");"})
                        continue
            target = fields.get("target", "")
            if kind in BLOCK_DIMENSIONS and (target == SELF or target.startswith(PREFIX)):
                obj = owner if target == SELF else by_name.get(target[len(PREFIX):])
                if not obj or not compatible(kind, obj):
                    block.update(kind="scene_property", fields={"code":
                        "static_assert(false, " + quote("Missing or incompatible object target: " + target) + ");"})
                    continue
                name = quote(obj["name"])
                def number(key, value, change=False):
                    if change:
                        initial = obj.get(key, obj.get("scale", 1) if key.startswith("scale_") else 0)
                        return f'csframe::change_number({name}, {quote(key)}, {value}, {float(initial)});'
                    return f'csframe::set_number({name}, {quote(key)}, {value});'
                def string(key, value):
                    return f'csframe::set_text({name}, {quote(key)}, {value});'
                if kind == "object_set_x2d": code = number("x", fields["value"])
                elif kind == "object_change_y2d": code = number("y", fields["value"], True)
                elif kind == "object_rotate2d": code = number("rotation", fields["degrees"], True)
                elif kind == "object_scale2d": code = number("scale_x", fields["x"]) + " " + number("scale_y", fields["y"])
                elif kind == "object_opacity2d": code = number("opacity", fields["value"])
                elif kind == "object_animation2d": code = string("animation", fields["value"])
                elif kind == "object_layer2d": code = number("layer", fields["value"])
                elif kind == "object_position3d":
                    code = " ".join(number(k, fields[k]) for k in ("x", "y", "z"))
                elif kind == "object_rotate3d":
                    code = " ".join(number("rotation_" + k, fields[k], True) for k in ("x", "y", "z"))
                elif kind == "object_scale3d":
                    code = " ".join(number("scale_" + k, fields[k]) for k in ("x", "y", "z"))
                elif kind in ("object_visibility", "object_collision"):
                    key = "visible" if kind == "object_visibility" else "collision"
                    code = f'csframe::set_bool({name}, {quote(key)}, {fields["value"]});'
                elif kind in ("object_material3d", "object_mesh3d", "object_lighting3d", "object_texture", "object_ui_text"):
                    key = {"object_material3d":"material", "object_mesh3d":"mesh", "object_lighting3d":"lighting",
                           "object_texture":"texture", "object_ui_text":"text"}[kind]
                    code = string(key, fields["value"])
                else:
                    raise ValueError("This object property requires a typed C++ object: " + kind)
                block.update(kind="scene_property", fields={"code": code})
            for key in ("body", "otherwise"):
                visit(block.get(key, []))
    visit(result)
    return result


def rename_targets(workspaces, old, new):
    def visit(blocks):
        for block in blocks:
            fields = block["fields"]
            if fields.get("target") == PREFIX + old:
                fields["target"] = PREFIX + new
            if block["kind"] in ("scene_position", "scene_visible") and fields.get("name") == PREFIX + old:
                fields["name"] = PREFIX + new
            if block["kind"] in ("scene_position", "scene_visible") and fields.get("name") == json.dumps(old, ensure_ascii=False):
                fields["name"] = json.dumps(new, ensure_ascii=False)
            for key in ("body", "otherwise"): visit(block.get(key, []))
    for workspace in workspaces.values(): visit(workspace["blocks"])
