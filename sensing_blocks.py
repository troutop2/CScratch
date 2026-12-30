"""Composable sensing and operator reporters for C++ expressions."""
import json

REPORTERS = {
    "sense_key": ("Key pressed?", {"key":"space"}, "bool", 'csinput::key({key})'),
    "sense_mouse": ("Mouse down?", {"button":"left"}, "bool", 'csinput::button({button})'),
    "sense_x": ("Mouse X", {}, "number", "csinput::mouse_x()"),
    "sense_y": ("Mouse Y", {}, "number", "csinput::mouse_y()"),
    "sense_touch": ("Touching?", {"target":"mouse-pointer"}, "bool", "csinput::touch({target}, {owner})"),
    "sense_distance": ("Distance to", {"target":"mouse-pointer"}, "number", "csinput::distance({target}, {owner})"),
    "sense_timer": ("Timer seconds", {}, "number", "csinput::seconds()"),
    "op_compare": ("Compare", {"a":"0", "operator":">", "b":"0"}, "bool", "({a} {operator} {b})"),
    "op_and": ("And", {"a":"true", "b":"true"}, "bool", "({a} && {b})"),
    "op_or": ("Or", {"a":"true", "b":"false"}, "bool", "({a} || {b})"),
    "op_not": ("Not", {"a":"true"}, "bool", "(!({a}))"),
    "op_math": ("Arithmetic", {"a":"0", "operator":"+", "b":"1"}, "number", "({a} {operator} {b})"),
    "op_random": ("Pick random", {"from":"1", "to":"10"}, "number", "sc::random({from}, {to})"),
    "op_join": ("Join text", {"a":'"hello "', "b":'"world"'}, "text", "sc::join({a}, {b})"),
}
KEYS = tuple("abcdefghijklmnopqrstuvwxyz0123456789") + ("space","up","down","left","right","enter","escape","shift","control","tab","backspace")
OPTIONS = {"key": KEYS, "button": ("left","middle","right"),
           "operator_compare": ("==","!=","<","<=",">",">="), "operator_math": ("+","-","*","/","%")}
EXPR = "@expr:"


def reporter(kind):
    _, fields, _, _ = REPORTERS[kind]
    return {"kind":kind, "fields":dict(fields)}


def encode(node):
    return EXPR + json.dumps(node, separators=(",", ":"), ensure_ascii=False)


def decode(value):
    return json.loads(value[len(EXPR):]) if isinstance(value,str) and value.startswith(EXPR) else None


def describe(node):
    title, _, typ, _ = REPORTERS[node["kind"]]
    return title + (" " + " ".join(describe(v) if isinstance(v,dict) else str(v)
                                    for v in node["fields"].values()) if node["fields"] else "")


def choices(kind, field):
    if field == "operator": return OPTIONS["operator_compare" if kind == "op_compare" else "operator_math"]
    if field == "target" and kind in ("sense_touch","sense_distance"): return ("mouse-pointer", "edge")
    return OPTIONS.get(field, ())


def cpp_expression(node, owner=None):
    kind, fields = node["kind"], node["fields"]
    _, _, _, template = REPORTERS[kind]
    values = {}
    for key, value in fields.items():
        if isinstance(value, dict): values[key] = cpp_expression(value, owner)
        elif key in ("key","button","target"):
            values[key] = json.dumps(value, ensure_ascii=False)
        else: values[key] = str(value)
    values["owner"] = json.dumps(owner or "", ensure_ascii=False)
    return template.format_map(values)


SENSING_RUNTIME = r"""
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
namespace csinput {
struct Snapshot { double x=0,y=0; int buttons=0; std::string keys; };
inline Snapshot read() {
    Snapshot s;
    if (const char* path=std::getenv("CSCRATCH_INPUT_PATH")) {
        std::ifstream in(path); in >> s.x >> s.y >> s.buttons >> s.keys;
    }
    return s;
}
inline bool key(const std::string& name) { return read().keys.find("|"+name+"|") != std::string::npos; }
inline bool button(const std::string& name) { return (read().buttons & (name=="left"?1:name=="middle"?2:4)) != 0; }
inline double mouse_x() { return read().x; }
inline double mouse_y() { return read().y; }
inline double seconds() {
    static const auto start=std::chrono::steady_clock::now();
    return std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();
}
inline double coordinate(const std::string& name,const std::string& key,double fallback=0) {
    auto obj=csframe::objects.find(name);
    if (obj==csframe::objects.end()) return fallback;
    auto value=obj->second.numbers.find(key);
    return value==obj->second.numbers.end()?fallback:value->second;
}
inline double stage_width=960, stage_height=720;
inline double distance(const std::string& target,const std::string& owner) {
    double x=coordinate(owner,"x"), y=coordinate(owner,"y");
    if (target=="edge") return std::max(0.0,std::min(stage_width/2-std::abs(x),stage_height/2-std::abs(y)));
    double tx=target=="mouse-pointer"?mouse_x():coordinate(target,"x");
    double ty=target=="mouse-pointer"?mouse_y():coordinate(target,"y");
    return std::hypot(tx-x,ty-y);
}
inline bool touch(const std::string& target,const std::string& owner) {
    double x=coordinate(owner,"x"), y=coordinate(owner,"y");
    double hw=coordinate(owner,"width",80)*coordinate(owner,"scale_x",1)/2;
    double hh=coordinate(owner,"height",80)*coordinate(owner,"scale_y",1)/2;
    if (target=="edge") return std::abs(x)+hw>=stage_width/2 || std::abs(y)+hh>=stage_height/2;
    double tx=target=="mouse-pointer"?mouse_x():coordinate(target,"x");
    double ty=target=="mouse-pointer"?mouse_y():coordinate(target,"y");
    double tw=target=="mouse-pointer"?0:coordinate(target,"width",80)*coordinate(target,"scale_x",1)/2;
    double th=target=="mouse-pointer"?0:coordinate(target,"height",80)*coordinate(target,"scale_y",1)/2;
    return std::abs(tx-x)<=hw+tw && std::abs(ty-y)<=hh+th;
}
} // namespace csinput
"""
