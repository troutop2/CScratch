"""Contextual choices for block fields and variable references."""
from sensing_blocks import choices as reporter_choices

VARIABLE_FIELDS = {
    "input": {"name"}, "assign": {"name"}, "increment": {"name"},
    "text_append": {"name"}, "getline": {"name", "stream"}, "push": {"list"},
    "erase": {"list"}, "file_write": {"stream"}, "unpack": {"payload"},
    "if_payload": {"payload"},
}
TYPES = ("int", "double", "float", "bool", "std::string", "char", "std::size_t",
         "std::vector<int>", "std::vector<std::string>")
BOOLS = ("true", "false")


def variables_at(nodes, selected):
    """Collect declarations visible before a block in its lexical scope."""
    def add(env, block):
        if block["kind"] == "declare":
            f = block["fields"]
            env[f["name"]] = f["type"]
        elif block["kind"] == "unpack":
            f = block["fields"]; env[f["name"]] = f["type"]
    root = {}
    for b in nodes: add(root, b)
    def visit(items, env, top=False):
        local = dict(env)
        for b in items:
            if b is selected: return dict(local)
            for key in ("body", "otherwise"):
                if key in b:
                    child = dict(local)
                    if b["kind"] == "receiver": child[b["fields"]["payload"]] = "std::any"
                    if b["kind"] == "if_payload": child[b["fields"]["name"]] = b["fields"]["type"] + "*"
                    if b["kind"] in ("function", "method_impl"):
                        for param in b["fields"].get("params", "").split(","):
                            words = param.strip().replace("&", " ").replace("*", " ").split()
                            if len(words) >= 2: child[words[-1]] = " ".join(words[:-1])
                    found = visit(b[key], child)
                    if found is not None: return found
            add(local, b)
        return None
    return visit(nodes, root, True) or {}


def field_choices(kind, field, nodes, block, objects=(), workspaces=None):
    if kind == "include_script" and field == "script":
        return tuple(name for name, workspace in (workspaces or {}).items()
                     if name != "main.cpp" and not name.lower().endswith((".h", ".hpp"))
                     and workspace.get("type", "source") == "source")
    if kind in ("declare", "constant", "member", "unpack", "function", "method_decl", "method_impl") and field == "type":
        return TYPES
    if field in VARIABLE_FIELDS.get(kind, ()):
        return tuple(variables_at(nodes, block))
    if kind.startswith(("sense_", "op_")):
        return reporter_choices(kind, field)
    if field in ("enabled", "scoped", "looping", "visible", "loop") or (field == "value" and kind == "object_visibility"):
        return BOOLS
    if kind == "object_def" and field == "category":
        from object_model import OBJECT_CATEGORIES
        return OBJECT_CATEGORIES
    if kind == "object_def" and field == "dimension": return ("2D", "3D", "Non-spatial")
    if kind == "access" and field == "level": return ("public", "protected", "private")
    if kind in ("send", "receiver") and field == "name" or kind in ("timer", "timer_enable") and field == "name":
        names = []
        def walk(items):
            for b in items:
                if b["kind"] in (("send","receiver") if kind in ("send","receiver") else ("timer",)):
                    name = b["fields"].get("name")
                    if name and name not in names: names.append(name)
                for key in ("body","otherwise"): walk(b.get(key, []))
        walk(nodes)
        if kind == "timer_enable" and "tick60" not in names: names.append("tick60")
        return tuple(names)
    return ()
