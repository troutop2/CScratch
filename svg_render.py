"""Rasterize imported SVG artwork for the sprite preview."""
from functools import lru_cache
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def inkscape_path():
    for name in ("inkscape.com", "inkscape"):
        found = shutil.which(name)
        if found: return found
    if os.name == "nt":
        for name in ("inkscape.com", "inkscape.exe"):
            path = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Inkscape" / "bin" / name
            if path.is_file(): return str(path)
    return None


@lru_cache(maxsize=48)
def render_svg_png(data, width=256, height=None):
    width = max(1, min(4096, int(width)))
    height = max(1, min(4096, int(height))) if height is not None else None
    try:
        import resvg_py
    except ImportError:
        resvg_py = None
    if resvg_py is not None:
        try:
            return bytes(resvg_py.svg_to_bytes(svg_string=data.decode("utf-8-sig"), width=width, height=height))
        except (ValueError, RuntimeError, UnicodeError) as error:
            raise ValueError("Could not render SVG: " + str(error)) from error
    executable = inkscape_path()
    if executable:
        with tempfile.TemporaryDirectory(prefix="cscratch-svg-") as tmp:
            source, target = Path(tmp)/"image.svg", Path(tmp)/"image.png"
            source.write_bytes(data)
            cmd = [executable, str(source), "--export-type=png", "--export-filename="+str(target),
                   "--export-width="+str(width)]
            if height: cmd.append("--export-height="+str(height))
            try:
                result = subprocess.run(cmd, capture_output=True, timeout=30,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired as error:
                raise ValueError("SVG rendering timed out.") from error
            if result.returncode == 0 and target.is_file(): return target.read_bytes()
            raise ValueError("Inkscape could not render this SVG.")
    from simple_svg import render_basic
    return render_basic(data, width, height or width)


def svg_dimensions(data):
    try:
        root = ET.fromstring(data)
        if root.tag.rsplit("}", 1)[-1] != "svg": raise ValueError("Expected an SVG document.")
        def length(value):
            match = re.fullmatch(r"\s*([\d.]+)(?:px)?\s*", value or "")
            return float(match.group(1)) if match else None
        w, h = length(root.get("width")), length(root.get("height"))
        box = re.split(r"[\s,]+", (root.get("viewBox") or "").strip())
        if len(box) == 4:
            bw, bh = float(box[2]), float(box[3])
            if bw > 0 and bh > 0:
                if w and not h: h = w * bh / bw
                elif h and not w: w = h * bw / bh
                else: w, h = w or bw, h or bh
        if w and h and w > 0 and h > 0: return w, h
        return 512, 512
    except (ET.ParseError, ValueError) as error:
        raise ValueError("Invalid SVG: " + str(error)) from error


@lru_cache(maxsize=32)
def svg_sprite_png(data):
    w, h = svg_dimensions(data)
    scale = min(1024/w, 1024/h)
    return render_svg_png(data, max(1, round(w*scale)), max(1, round(h*scale)))


def sprite_size(data, ext, max_size=240):
    if ext == ".svg":
        w, h = svg_dimensions(data)
        svg_sprite_png(data)  # Validate before adding the sprite to the project.
    else:
        from image_pixels import decode_image
        w, h, _ = decode_image(data, ext)
    if not w or not h: raise ValueError("Image dimensions must be positive.")
    scale = min(max_size/w, max_size/h, 1)
    return max(1, round(w*scale)), max(1, round(h*scale))
