"""Export the Scratch-compatible subset of CScratch projects as Scratch 3 archives."""
import ast
import base64
import hashlib
import json
import re
import uuid
import zipfile
from pathlib import Path

from sensing_blocks import decode


_NUMBER = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?\Z")
_BINOPS = {
    ast.Add: "operator_add", ast.Sub: "operator_subtract",
    ast.Mult: "operator_multiply", ast.Div: "operator_divide",
    ast.Mod: "operator_mod",
}
_COMPARISONS = {
    ast.Eq: "operator_equals", ast.Gt: "operator_gt", ast.Lt: "operator_lt",
}
_SIMPLE = {
    "sc_move": ("motion_movesteps", {"STEPS": ("steps", "number")}),
    "sc_right": ("motion_turnright", {"DEGREES": ("degrees", "number")}),
    "sc_left": ("motion_turnleft", {"DEGREES": ("degrees", "number")}),
    "sc_goto": ("motion_gotoxy", {"X": ("x", "number"), "Y": ("y", "number")}),
    "sc_glide": ("motion_glidesecstoxy", {
        "SECS": ("secs", "number"), "X": ("x", "number"), "Y": ("y", "number")}),
    "sc_point": ("motion_pointindirection", {"DIRECTION": ("direction", "number")}),
    "sc_changex": ("motion_changexby", {"DX": ("dx", "number")}),
    "sc_changey": ("motion_changeyby", {"DY": ("dy", "number")}),
    "sc_setx": ("motion_setx", {"X": ("x", "number")}),
    "sc_sety": ("motion_sety", {"Y": ("y", "number")}),
    "sc_bounce": ("motion_ifonedgebounce", {}),
    "sc_say": ("looks_say", {"MESSAGE": ("text", "text")}),
    "sc_sayfor": ("looks_sayforsecs", {
        "MESSAGE": ("text", "text"), "SECS": ("secs", "number")}),
    "sc_think": ("looks_think", {"MESSAGE": ("text", "text")}),
    "sc_show": ("looks_show", {}),
    "sc_hide": ("looks_hide", {}),
    "sc_size": ("looks_setsizeto", {"SIZE": ("size", "number")}),
    "sc_changesize": ("looks_changesizeby", {"CHANGE": ("amount", "number")}),
    "sc_nextcostume": ("looks_nextcostume", {}),
    "sc_setcostume": ("looks_costume", {"COSTUME": ("number", "number")}),
    "sc_wait": ("control_wait", {"DURATION": ("secs", "number")}),
}


class ScratchExportError(ValueError):
    pass


def _id():
    return uuid.uuid4().hex[:20]


class _TargetEncoder:
    def __init__(self):
        self.blocks = {}
        self.variables = {}
        self.variable_ids = {}
        self._declare_variables = []

    def variable(self, name, initial="0"):
        name = str(name).strip()
        if not name:
            raise ScratchExportError("A variable block has an empty name.")
        if name not in self.variable_ids:
            variable_id = _id()
            self.variable_ids[name] = variable_id
            self.variables[variable_id] = [name, initial]
        return self.variable_ids[name]

    def block(self, opcode, parent, top_level=False, pos=None, fields=None):
        block_id = _id()
        x, y = pos or (30, 30)
        self.blocks[block_id] = {
            "opcode": opcode, "next": None, "parent": parent,
            "inputs": {}, "fields": fields or {}, "shadow": False,
            "topLevel": top_level,
        }
        if top_level:
            self.blocks[block_id]["x"] = int(x)
            self.blocks[block_id]["y"] = int(y)
        return block_id

    def _reporter(self, opcode, parent, inputs=None, fields=None):
        block_id = self.block(opcode, parent, fields=fields)
        for name, value in (inputs or {}).items():
            self._attach(block_id, name, value)
        return block_id

    def _variable_reporter(self, name, parent):
        return self._reporter(
            "data_variable", parent,
            fields={"VARIABLE": [name, self.variable(name)]})

    def _operator(self, opcode, inputs, parent):
        return self._reporter(opcode, parent, inputs=inputs)

    def _set_parent(self, block_id, parent):
        block = self.blocks[block_id]
        block["parent"] = parent
        for value in block["inputs"].values():
            if isinstance(value, list) and len(value) > 1 and value[0] == 2 and value[1]:
                self._set_parent(value[1], block_id)

    def _attach(self, block_id, name, value):
        self.blocks[block_id]["inputs"][name] = value
        if isinstance(value, list) and len(value) > 1 and value[0] == 2 and value[1]:
            self._set_parent(value[1], block_id)

    def _expression(self, value, parent):
        node = decode(value)
        if node:
            kind, fields = node["kind"], node["fields"]
            if kind in ("sense_key",):
                return self._reporter("sensing_keypressed", parent, {
                    "KEY_OPTION": [1, [10, str(fields.get("key", "space"))]]})
            if kind == "sense_mouse":
                return self._reporter("sensing_mousedown", parent)
            if kind in ("sense_x", "sense_y", "sense_timer"):
                return self._reporter({
                    "sense_x": "sensing_mousex", "sense_y": "sensing_mousey",
                    "sense_timer": "sensing_timer"}[kind], parent)
            if kind in ("sense_touch", "sense_distance"):
                opcode, input_name, field_name = (
                    ("sensing_touchingobject", "TOUCHINGOBJECTMENU", "target")
                    if kind == "sense_touch" else
                    ("sensing_distanceto", "DISTANCETOMENU", "target"))
                target = str(fields.get(field_name, "mouse-pointer"))
                target = {"mouse-pointer": "_mouse_", "edge": "_edge_"}.get(target, target)
                return self._reporter(opcode, parent, {
                    input_name: [1, [10, target]]})
            if kind == "op_math":
                opcode = {"+": "operator_add", "-": "operator_subtract",
                          "*": "operator_multiply", "/": "operator_divide",
                          "%": "operator_mod"}.get(fields.get("operator"))
                if not opcode:
                    raise ScratchExportError("Unsupported arithmetic reporter operator.")
                return self._operator(opcode, {
                    "NUM1": self._input(fields.get("a", "0"), parent, "number"),
                    "NUM2": self._input(fields.get("b", "0"), parent, "number")}, parent)
            if kind == "op_compare":
                return self._compare(
                    fields.get("operator", "=="), fields.get("a", "0"),
                    fields.get("b", "0"), parent)
            if kind in ("op_and", "op_or"):
                opcode = "operator_and" if kind == "op_and" else "operator_or"
                return self._operator(opcode, {
                    "OPERAND1": self._input(fields.get("a", "true"), parent, "boolean"),
                    "OPERAND2": self._input(fields.get("b", "false"), parent, "boolean")}, parent)
            if kind == "op_not":
                return self._operator("operator_not", {
                    "OPERAND": self._input(fields.get("a", "true"), parent, "boolean")}, parent)
            if kind == "op_random":
                return self._operator("operator_random", {
                    "FROM": self._input(fields.get("from", "1"), parent, "number"),
                    "TO": self._input(fields.get("to", "10"), parent, "number")}, parent)
            if kind == "op_join":
                return self._operator("operator_join", {
                    "STRING1": self._input(fields.get("a", ""), parent, "text"),
                    "STRING2": self._input(fields.get("b", ""), parent, "text")}, parent)
            raise ScratchExportError(f"Reporter '{kind}' has no Scratch 3 mapping.")

        text = str(value).strip()
        if text in self.variable_ids:
            return self._variable_reporter(text, parent)
        try:
            expression = ast.parse(text, mode="eval").body
        except SyntaxError:
            return None
        if isinstance(expression, ast.Name):
            if expression.id.lower() in ("true", "false"):
                return self._operator("operator_equals", {
                    "OPERAND1": [1, [4, "1"]],
                    "OPERAND2": [1, [4, "1" if expression.id.lower() == "true" else "0"]]}, parent)
            return self._variable_reporter(expression.id, parent)
        if isinstance(expression, ast.BinOp) and type(expression.op) in _BINOPS:
            opcode = _BINOPS[type(expression.op)]
            return self._operator(opcode, {
                "NUM1": self._input(ast.unparse(expression.left), parent, "number"),
                "NUM2": self._input(ast.unparse(expression.right), parent, "number")}, parent)
        if isinstance(expression, ast.Compare) and len(expression.ops) == 1:
            return self._compare(type(expression.ops[0]), ast.unparse(expression.left),
                                 ast.unparse(expression.comparators[0]), parent)
        if isinstance(expression, ast.BoolOp) and len(expression.values) >= 2:
            opcode = "operator_and" if isinstance(expression.op, ast.And) else "operator_or"
            result = self._input(ast.unparse(expression.values[0]), parent, "boolean")
            for child in expression.values[1:]:
                result = self._operator(opcode, {
                    "OPERAND1": result,
                    "OPERAND2": self._input(ast.unparse(child), parent, "boolean")}, parent)
            return result if isinstance(result, str) else result[1]
        if isinstance(expression, ast.UnaryOp):
            if isinstance(expression.op, ast.Not):
                return self._operator("operator_not", {
                    "OPERAND": self._input(ast.unparse(expression.operand), parent, "boolean")}, parent)
            if isinstance(expression.op, ast.USub):
                return self._operator("operator_subtract", {
                    "NUM1": [1, [4, "0"]],
                    "NUM2": self._input(ast.unparse(expression.operand), parent, "number")}, parent)
        return None

    def _compare(self, operator_kind, left, right, parent):
        if isinstance(operator_kind, str):
            opcode = {"==": "operator_equals", "=": "operator_equals",
                      ">": "operator_gt", "<": "operator_lt"}.get(operator_kind)
            negate = operator_kind in ("!=", ">=", "<=")
            inner = {"!=": "operator_equals", ">=": "operator_lt",
                     "<=": "operator_gt"}.get(operator_kind)
        else:
            opcode = _COMPARISONS.get(operator_kind)
            negate = operator_kind in (ast.NotEq, ast.GtE, ast.LtE)
            inner = ({ast.NotEq: "operator_equals", ast.GtE: "operator_lt",
                      ast.LtE: "operator_gt"}.get(operator_kind))
        opcode = inner if negate else opcode
        if not opcode:
            raise ScratchExportError("Unsupported comparison operator.")
        compared = self._operator(opcode, {
            "OPERAND1": self._input(left, parent, "text"),
            "OPERAND2": self._input(right, parent, "text")}, parent)
        if negate:
            return self._operator("operator_not", {"OPERAND": [2, compared]}, parent)
        return compared

    def _input(self, value, parent, expected):
        reporter = self._expression(value, parent)
        if reporter:
            return [2, reporter]
        text = str(value).strip()
        if text.lower() in ("true", "false") and expected == "boolean":
            reporter = self._expression(text, parent)
            return [2, reporter]
        try:
            literal = ast.literal_eval(text)
        except (ValueError, SyntaxError):
            literal = text
        if isinstance(literal, str) and text[:1] in ("'", '"'):
            text = literal
            expected = "text"
        elif text in self.variable_ids:
            return [2, self._variable_reporter(text, parent)]
        if expected == "number":
            if not _NUMBER.fullmatch(text):
                raise ScratchExportError(f"'{text}' is not a supported Scratch number input.")
            return [1, [4, text]]
        if expected == "boolean":
            raise ScratchExportError(f"'{text}' is not a supported Scratch boolean input.")
        return [1, [10, text]]

    def _statement(self, node, parent, top_level=False, pos=None):
        kind, fields = node["kind"], node["fields"]
        if kind == "declare":
            name = fields.get("name", "")
            try:
                initial = ast.literal_eval(fields.get("value", "0"))
            except (ValueError, SyntaxError):
                initial = "0"
            self.variable(name, initial)
            return None
        if kind == "started":
            return self.block("event_whenflagclicked", parent, top_level, pos)
        if kind in ("sc_forever", "forever"):
            opcode, input_specs = "control_forever", {}
        elif kind in ("sc_repeat", "repeat"):
            opcode, input_specs = "control_repeat", {
                "TIMES": (fields.get("times", "10"), "number")}
        elif kind in ("sc_until", "sc_waituntil", "wait_until"):
            opcode, input_specs = ("control_repeat_until" if kind == "sc_until"
                                   else "control_wait_until"), {
                "CONDITION": (fields.get("condition", "false"), "boolean")}
        elif kind in ("if", "else"):
            opcode = "control_if_else" if kind == "else" or "otherwise" in node else "control_if"
            input_specs = {"CONDITION": (fields.get("condition", "false"), "boolean")}
        elif kind == "sc_ifkey":
            opcode = "control_if"
            input_specs = {}
        elif kind == "sc_ifclick":
            opcode = "control_if"
            input_specs = {}
        elif kind in ("assign",):
            name = fields.get("name", "")
            opcode = "data_setvariableto"
            block_id = self.block(opcode, parent, top_level, pos,
                                  {"VARIABLE": [name, self.variable(name)]})
            self._attach(block_id, "VALUE", self._input(fields.get("value", "0"), block_id, "text"))
            return block_id
        elif kind in ("increment", "changeby"):
            name = fields.get("name", "")
            block_id = self.block("data_changevariableby", parent, top_level, pos,
                                  {"VARIABLE": [name, self.variable(name)]})
            value = fields.get("amount", "1")
            self._attach(block_id, "VALUE", self._input(value, block_id, "number"))
            return block_id
        elif kind in _SIMPLE:
            opcode, input_map = _SIMPLE[kind]
            input_specs = {input_name: (fields.get(field_name, ""), expected)
                           for input_name, (field_name, expected) in input_map.items()}
        else:
            raise ScratchExportError(f"Block '{kind}' is not supported by Scratch 3 export.")

        block_id = self.block(opcode, parent, top_level, pos)
        for name, (value, expected) in input_specs.items():
            self._attach(block_id, name, self._input(value, block_id, expected))
        if kind == "sc_ifkey":
            condition = self._reporter("sensing_keypressed", block_id, {
                "KEY_OPTION": [1, [10, fields.get("key", "space")]]})
            self._attach(block_id, "CONDITION", [2, condition])
        elif kind == "sc_ifclick":
            condition = self._reporter("sensing_mousedown", block_id)
            touching = self._reporter("sensing_touchingobject", block_id, {
                "TOUCHINGOBJECTMENU": [1, [10, "_mouse_"]]})
            condition = self._operator("operator_and", {
                "OPERAND1": [2, condition], "OPERAND2": [2, touching]}, block_id)
            self._attach(block_id, "CONDITION", [2, condition])
        if kind in ("sc_forever", "forever", "sc_repeat", "repeat", "sc_until",
                    "if", "else", "sc_ifkey", "sc_ifclick"):
            child = self._sequence(node.get("body", []), block_id)
            self.blocks[block_id]["inputs"]["SUBSTACK"] = [2, child[0] if child else None]
        if kind in ("else",) or (kind == "if" and "otherwise" in node):
            child = self._sequence(node.get("otherwise", []), block_id)
            self.blocks[block_id]["inputs"]["SUBSTACK2"] = [2, child[0] if child else None]
        return block_id

    def _sequence(self, nodes, parent=None, top_level=False, pos=None):
        first = previous = None
        for node in nodes:
            starts_script = top_level and first is None
            node_pos = pos if starts_script else node.get("pos")
            block_id = self._statement(node, previous or parent,
                                       starts_script, node_pos)
            if block_id is None:
                continue
            if first is None:
                first = block_id
            if previous:
                self.blocks[previous]["next"] = block_id
                self.blocks[block_id]["parent"] = previous
            previous = block_id
            if node["kind"] == "started" and node.get("body"):
                body = self._sequence(node["body"], block_id)
                if body:
                    self.blocks[block_id]["next"] = body[0]
                    self.blocks[body[0]]["parent"] = block_id
                    previous = body[1]
        return (first, previous) if first else None

    def encode(self, nodes):
        def find_declarations(items):
            for node in items:
                if node["kind"] == "declare":
                    try:
                        initial = ast.literal_eval(node["fields"].get("value", "0"))
                    except (ValueError, SyntaxError):
                        initial = "0"
                    self.variable(node["fields"].get("name", ""), initial)
                for key in ("body", "otherwise"):
                    find_declarations(node.get(key, []))
        find_declarations(nodes)
        scripts = []
        from visual_workspace import segments
        for _, stack in segments(nodes):
            pos = stack[0].get("pos", (30, 30))
            scripts.append(self._sequence(stack, top_level=True, pos=pos))
        scripts = [script for script in scripts if script]
        return self.blocks, self.variables, scripts


def _asset_entry(filename, raw, rotation=(240, 180)):
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension == "jpeg":
        extension = "jpg"
    if extension not in ("png", "jpg", "svg"):
        raise ScratchExportError(f"Scratch export does not support costume format '.{extension}'.")
    digest = hashlib.md5(raw).hexdigest()
    name = Path(filename).stem or "costume"
    return {
        "metadata": {
            "assetId": digest, "name": name, "bitmapResolution": 1,
            "md5ext": f"{digest}.{extension}", "dataFormat": extension,
            "rotationCenterX": int(rotation[0]), "rotationCenterY": int(rotation[1]),
        },
        "archive_name": f"{digest}.{extension}", "raw": raw,
    }


_STAGE_SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" width="480" height="360">'
              b'<rect width="480" height="360" fill="#ffffff"/></svg>')
_SPRITE_SVG = (b'<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96">'
               b'<circle cx="48" cy="48" r="44" fill="#f5a623"/>'
               b'<circle cx="36" cy="40" r="4" fill="#172332"/>'
               b'<circle cx="60" cy="40" r="4" fill="#172332"/></svg>')


def _target_base(name, is_stage, costumes, layer):
    target = {
        "isStage": is_stage, "name": name, "variables": {}, "lists": {},
        "broadcasts": {}, "blocks": {}, "comments": {}, "currentCostume": 0,
        "costumes": costumes, "sounds": [], "volume": 100, "layerOrder": layer,
    }
    if is_stage:
        target.update(tempo=60, videoTransparency=50, videoState="on",
                      textToSpeechLanguage=None)
    else:
        target.update(visible=True, x=0, y=0, size=100, direction=90,
                      draggable=False, rotationStyle="all around")
    return target


def write_sb3(path, workspaces, assets=None, scene_objects=None, project_type="2d"):
    """Write a valid Scratch 3 archive for supported 2D Scratch blocks."""
    if project_type not in ("terminal", "2d"):
        raise ScratchExportError("Scratch 3 export currently supports 2D projects only.")
    assets = assets or {}
    scene_objects = scene_objects or []
    unsupported_objects = [obj.get("name", "object") for obj in scene_objects
                           if obj.get("kind") != "sprite"]
    if unsupported_objects:
        raise ScratchExportError("Scratch 3 sprites cannot represent these project objects: "
                                 + ", ".join(unsupported_objects))

    def workspace_blocks(entry):
        if isinstance(entry, list):
            return entry
        if isinstance(entry, dict) and isinstance(entry.get("blocks", []), list):
            return entry.get("blocks", [])
        raise ScratchExportError("Invalid visual workspace data for Scratch export.")

    archive_assets = {}
    stage_asset = _asset_entry("backdrop1.svg", _STAGE_SVG, (240, 180))
    archive_assets[stage_asset["archive_name"]] = stage_asset["raw"]
    stage = _target_base("Stage", True, [stage_asset["metadata"]], 0)
    targets = [stage]
    script_owners = {"main.cpp": stage}
    for layer, obj in enumerate(scene_objects, 1):
        name = str(obj.get("name", f"Sprite{layer}"))
        asset_path = obj.get("asset")
        if asset_path:
            if asset_path not in assets:
                raise ScratchExportError(f"Sprite '{name}' is missing asset '{asset_path}'.")
            try:
                raw = base64.b64decode(assets[asset_path], validate=True)
            except (ValueError, TypeError) as exc:
                raise ScratchExportError(f"Sprite '{name}' has invalid image data.") from exc
            source_name = asset_path
        else:
            raw, source_name = _SPRITE_SVG, "costume.svg"
        costume = _asset_entry(source_name, raw, (
            float(obj.get("width", 96))/2, float(obj.get("height", 96))/2))
        archive_assets[costume["archive_name"]] = costume["raw"]
        target = _target_base(name, False, [costume["metadata"]], layer)
        target.update(x=float(obj.get("x", 0)), y=float(obj.get("y", 0)),
                      size=float(obj.get("scale", 1))*100,
                      direction=float(obj.get("rotation", 0)))
        targets.append(target)
        if obj.get("script"):
            script_owners[obj["script"]] = target
    if not scene_objects:
        costume = _asset_entry("costume.svg", _SPRITE_SVG, (48, 48))
        archive_assets[costume["archive_name"]] = costume["raw"]
        targets.append(_target_base("Sprite1", False, [costume["metadata"]], 1))

    unmatched = [name for name, entry in workspaces.items()
                 if workspace_blocks(entry) and name not in script_owners]
    if unmatched:
        raise ScratchExportError("Scratch 3 export cannot assign these workspaces to the Stage or a sprite: "
                                 + ", ".join(unmatched))
    for name, entry in workspaces.items():
        target = script_owners.get(name)
        if target is None:
            continue
        encoder = _TargetEncoder()
        blocks, variables, _ = encoder.encode(workspace_blocks(entry))
        target["blocks"].update(blocks)
        target["variables"].update(variables)

    document = {
        "targets": targets, "monitors": [], "extensions": [],
        "meta": {"semver": "3.0.0", "vm": "0.2.0", "agent": "CScratch"},
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project.json", json.dumps(document, separators=(",", ":"), ensure_ascii=False))
        for name, raw in archive_assets.items():
            archive.writestr(name, raw)
