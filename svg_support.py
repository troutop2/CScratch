"""Import and export the SVG subset used by the vector editor."""
import math
import re
import xml.etree.ElementTree as ET


_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?(?:px)?$")
_DRAWABLE = {"rect", "circle", "ellipse", "line", "polyline", "polygon"}
_IGNORED = {"defs", "desc", "metadata", "title"}


def _number(value, label):
    value = str(value).strip()
    if not _NUMBER.fullmatch(value):
        raise ValueError(f"Unsupported SVG {label}: {value}")
    return float(value.removesuffix("px"))


def _local_name(tag):
    return tag.rsplit("}", 1)[-1]


def _points(value):
    parts = re.split(r"[\s,]+", value.strip())
    if not value.strip() or len(parts) % 2:
        raise ValueError("SVG point lists must contain x/y pairs.")
    return [(float(parts[i]), float(parts[i + 1])) for i in range(0, len(parts), 2)]


def parse_svg(source, target_width=640, target_height=480):
    try:
        root = ET.fromstring(source)
    except ET.ParseError as error:
        raise ValueError(f"Invalid SVG: {error}") from error
    if _local_name(root.tag) != "svg":
        raise ValueError("The document root must be an SVG element.")

    view_box = root.get("viewBox") or root.get("viewbox")
    if view_box:
        values = _points(view_box)
        if len(values) != 2:
            raise ValueError("SVG viewBox must contain four numbers.")
        view_x, view_y = values[0]
        view_width, view_height = values[1][0], values[1][1]
    else:
        view_x = view_y = 0.0
        view_width = _number(root.get("width", str(target_width)), "width")
        view_height = _number(root.get("height", str(target_height)), "height")
    if view_width <= 0 or view_height <= 0:
        raise ValueError("SVG viewBox dimensions must be positive.")
    scale = min(target_width / view_width, target_height / view_height)
    offset_x = (target_width - view_width * scale) / 2
    offset_y = (target_height - view_height * scale) / 2

    def point(x, y):
        return (offset_x + (x - view_x) * scale, offset_y + (y - view_y) * scale)

    elements = []

    def visit(node, inherited):
        name = _local_name(node.tag)
        if name in _IGNORED:
            return
        if node.get("transform"):
            raise ValueError("SVG transforms are not supported yet.")
        if name not in ("svg", "g") and name not in _DRAWABLE:
            raise ValueError(f"Unsupported SVG element: {name}")
        style = dict(inherited)
        inline = {}
        for item in node.get("style", "").split(";"):
            if ":" in item:
                key, value = item.split(":", 1)
                inline[key.strip()] = value.strip()
        for key in ("fill", "stroke", "stroke-width"):
            if node.get(key) is not None:
                style[key] = node.get(key)
            if key in inline:
                style[key] = inline[key]
        if name in _DRAWABLE:
            fill = style["fill"]
            stroke = style["stroke"]
            width = _number(style["stroke-width"], "stroke-width") * scale
            element = {"fill": None if fill == "none" else fill,
                       "stroke": None if stroke == "none" else stroke,
                       "stroke_width": width}
            if name in ("rect", "circle", "ellipse"):
                if name == "rect":
                    x = _number(node.get("x", "0"), "x")
                    y = _number(node.get("y", "0"), "y")
                    w = _number(node.get("width", "0"), "width")
                    h = _number(node.get("height", "0"), "height")
                    left, top = point(x, y)
                    right, bottom = point(x + w, y + h)
                else:
                    cx = _number(node.get("cx", "0"), "cx")
                    cy = _number(node.get("cy", "0"), "cy")
                    if name == "circle":
                        rx = ry = _number(node.get("r", "0"), "r")
                    else:
                        rx = _number(node.get("rx", "0"), "rx")
                        ry = _number(node.get("ry", "0"), "ry")
                    left, top = point(cx - rx, cy - ry)
                    right, bottom = point(cx + rx, cy + ry)
                element.update(kind="ellipse" if name != "rect" else "rect",
                               x1=left, y1=top, x2=right, y2=bottom)
            else:
                if name == "line":
                    raw = [(_number(node.get("x1", "0"), "x1"),
                            _number(node.get("y1", "0"), "y1")),
                           (_number(node.get("x2", "0"), "x2"),
                            _number(node.get("y2", "0"), "y2"))]
                else:
                    raw = _points(node.get("points", ""))
                element.update(kind={"line": "line", "polyline": "freehand",
                                     "polygon": "polygon"}[name],
                               points=[point(x, y) for x, y in raw])
                if name != "polygon":
                    element["fill"] = None
            elements.append(element)
        for child in node:
            visit(child, style)

    visit(root, {"fill": "black", "stroke": "none", "stroke-width": "1"})
    return elements


def svg_document(elements, width=640, height=480):
    root = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg",
                              "width": str(width), "height": str(height),
                              "viewBox": f"0 0 {width} {height}"})

    def formatted(value):
        if not math.isfinite(value):
            raise ValueError("SVG coordinates must be finite.")
        return f"{value:.6g}"

    for element in elements:
        kind = element["kind"]
        attributes = {"fill": element.get("fill") or "none",
                      "stroke": element.get("stroke") or "none",
                      "stroke-width": formatted(float(element.get("stroke_width", 1)))}
        if kind in ("rect", "ellipse"):
            x1, x2 = sorted((float(element["x1"]), float(element["x2"])))
            y1, y2 = sorted((float(element["y1"]), float(element["y2"])))
            attributes.update(x=formatted(x1), y=formatted(y1),
                              width=formatted(x2 - x1), height=formatted(y2 - y1))
            if kind == "ellipse":
                attributes.update(cx=formatted((x1 + x2) / 2),
                                  cy=formatted((y1 + y2) / 2),
                                  rx=formatted((x2 - x1) / 2),
                                  ry=formatted((y2 - y1) / 2))
                for key in ("x", "y", "width", "height"):
                    attributes.pop(key)
            ET.SubElement(root, kind, attributes)
        elif kind == "line":
            (x1, y1), (x2, y2) = element["points"]
            attributes.update(x1=formatted(float(x1)), y1=formatted(float(y1)),
                              x2=formatted(float(x2)), y2=formatted(float(y2)))
            ET.SubElement(root, "line", attributes)
        elif kind in ("freehand", "polygon"):
            points = " ".join(f"{formatted(float(x))},{formatted(float(y))}"
                              for x, y in element["points"])
            tag = "polygon" if kind == "polygon" else "polyline"
            ET.SubElement(root, tag, {"points": points, **attributes})
        else:
            raise ValueError(f"Unsupported vector shape: {kind}")
    return ET.tostring(root, encoding="unicode")
