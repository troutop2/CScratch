"""Scene data, simple geometry and Vulkan preview input for CScratch."""
import base64
import json
import math
import struct
from pathlib import PurePosixPath

PROJECT_TYPES = {"terminal": "Terminal app", "2d": "2D game", "3d": "3D game", "desktop": "Desktop app"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".bmp"}
MODEL_EXT = {".obj", ".gltf", ".glb"}
LIB_EXT = {".h", ".hpp", ".cpp", ".cc", ".cxx"}


def make_entity(kind, name, asset=""):
    return {"kind": kind, "name": name, "asset": asset, "x": 0, "y": 0, "z": 0,
            "scale": 1, "rotation": 0, "visible": True, "color": "#56a5f5"}


def frame_objects(scene, frame):
    """Apply runtime changes without modifying the editable scene."""
    overrides = frame.get("overrides", {})
    result = []
    for obj in scene:
        updated = dict(obj, **overrides.get(obj.get("name"), {}))
        if updated.get("texture") and updated.get("kind") == "sprite":
            updated["asset"] = updated["texture"]
        if updated.get("mesh") and updated.get("kind") == "mesh":
            updated["asset"] = updated["mesh"]
        result.append(updated)
    return result + frame.get("objects", [])


def color(value, default=(255, 255, 255)):
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return tuple(max(0, min(255, int(v))) for v in value[:3])
    try:
        s = str(value).lstrip("#")
        if len(s) == 3: s = "".join(c*2 for c in s)
        if len(s) != 6: return default
        return tuple(int(s[i:i+2], 16) for i in (0, 2, 4))
    except (ValueError, TypeError): return default


def cube_mesh():
    v = [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
         (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]
    f = [(0,1,2,3),(4,7,6,5),(0,4,5,1),(3,2,6,7),(1,5,6,2),(0,3,7,4)]
    return v, f


def load_obj(data):
    vertices, faces = [], []
    for line in data.decode("utf-8", errors="replace").splitlines():
        parts = line.split()
        if not parts: continue
        if parts[0] == "v" and len(parts) >= 4:
            vertices.append(tuple(float(v) for v in parts[1:4]))
        elif parts[0] == "f":
            face = []
            for item in parts[1:]:
                n = int(item.split("/")[0])
                face.append(n-1 if n > 0 else len(vertices)+n)
            if len(face) >= 3 and all(0 <= i < len(vertices) for i in face): faces.append(face)
    return vertices, faces


def load_gltf(data, binary=False, assets=None, name=""):
    blob = None
    if binary:
        magic, version, total = struct.unpack_from("<4sII", data)
        if magic != b"glTF" or version != 2 or total > len(data): raise ValueError("Invalid GLB")
        pos, doc = 12, None
        while pos + 8 <= total:
            size, kind = struct.unpack_from("<II", data, pos); pos += 8
            chunk = data[pos:pos+size]; pos += size
            if kind == 0x4e4f534a: doc = json.loads(chunk.decode("utf-8").rstrip("\x00 "))
            if kind == 0x004e4942: blob = chunk
        if doc is None: raise ValueError("Missing GLB JSON")
    else: doc = json.loads(data)
    buffers = []
    for item in doc.get("buffers", []):
        uri = item.get("uri")
        if uri and uri.startswith("data:"): buffers.append(base64.b64decode(uri.split(",", 1)[1]))
        elif uri:
            path = str(PurePosixPath(name).parent / uri)
            buffers.append(base64.b64decode((assets or {})[path]))
        else: buffers.append(blob or b"")
    types = {5121: ("B",1), 5123: ("H",2), 5125: ("I",4), 5126: ("f",4), 5120: ("b",1), 5122: ("h",2)}
    counts = {"SCALAR":1, "VEC2":2, "VEC3":3, "VEC4":4}
    def accessor(i):
        a = doc["accessors"][i]; view = doc["bufferViews"][a["bufferView"]]
        fmt, size = types[a["componentType"]]; count = counts[a["type"]]
        stride = view.get("byteStride", size*count)
        offset = view.get("byteOffset",0)+a.get("byteOffset",0)
        buf = buffers[view["buffer"]]
        return [struct.unpack_from("<"+fmt*count, buf, offset+j*stride) for j in range(a["count"])]
    vertices, faces = [], []
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if prim.get("mode", 4) != 4: continue
            pos = accessor(prim["attributes"]["POSITION"])
            offset = len(vertices); vertices.extend(pos)
            indices = [v[0] for v in accessor(prim["indices"])] if "indices" in prim else list(range(len(pos)))
            faces.extend(tuple(offset+i for i in indices[j:j+3]) for j in range(0,len(indices)-2,3))
    return vertices, faces


class Raster:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.pixels = bytearray(bytes(bg) * (w*h))

    def span(self, y, x1, x2, rgb):
        if y < 0 or y >= self.h: return
        a, b = max(0, int(x1)), min(self.w, int(x2))
        if b <= a: return
        start = (y*self.w+a)*3
        self.pixels[start:start+(b-a)*3] = bytes(rgb)*(b-a)

    def polygon(self, points, rgb):
        if len(points) < 3: return
        lo = max(0, int(min(p[1] for p in points)))
        hi = min(self.h, int(max(p[1] for p in points))+1)
        for y in range(lo, hi):
            cuts = []
            for (x1,y1),(x2,y2) in zip(points, points[1:]+points[:1]):
                if (y1 <= y+.5 < y2) or (y2 <= y+.5 < y1):
                    cuts.append(x1+(y+.5-y1)*(x2-x1)/(y2-y1))
            cuts.sort()
            for i in range(0,len(cuts)-1,2): self.span(y, cuts[i], cuts[i+1]+.5, rgb)

    def image(self, data, ext, x, y, w, h, assets):
        try:
            from image_pixels import resized_image
            if ext == ".svg":
                from svg_render import svg_sprite_png
                data, ext = svg_sprite_png(data), ".png"
            w, h = max(1,int(w)), max(1,int(h))
            pixels = resized_image(data, ext, w, h)
            for iy in range(h):
                yy = y+iy
                if not 0 <= yy < self.h: continue
                for ix in range(w):
                    xx = x+ix
                    if not 0 <= xx < self.w: continue
                    src = (iy*w+ix)*4
                    r,g,b,a = pixels[src:src+4]
                    if not a: continue
                    offset = (yy*self.w+xx)*3
                    if a < 255:
                        r,g,b = [int((v*a+self.pixels[offset+i]*(255-a))/255) for i,v in enumerate((r,g,b))]
                    self.pixels[offset:offset+3] = bytes((r,g,b))
            return True
        except (ImportError, ValueError, OSError, KeyError) as error:
            raise ValueError("Image preview failed: " + str(error)) from error

    def rectangles(self):
        # Disjoint horizontal runs can be grouped by color without changing the image.
        groups = {}
        for y in range(self.h):
            start = 0
            last = bytes(self.pixels[(y*self.w)*3:(y*self.w)*3+3])
            for x in range(1,self.w+1):
                cur = bytes(self.pixels[(y*self.w+x)*3:(y*self.w+x)*3+3]) if x < self.w else None
                if cur != last:
                    groups.setdefault(last, []).append((start,y,x-start,1,tuple(last)))
                    start, last = x, cur
        return [r for group in groups.values() for r in group]


def scene_triangles(scene, width, height, assets=None):
    """Project 3D mesh faces and order them back-to-front for the GPU pipeline."""
    assets = assets or {}
    faces = []
    for obj in scene:
        if not obj.get("visible", True) or obj.get("kind") not in ("mesh", "cube"): continue
        x,y,z = (float(obj.get(k,0)) for k in ("x","y","z"))
        scale = max(.01, min(100, float(obj.get("scale",1))))
        angle = math.radians(float(obj.get("rotation",0)))
        rgb = color(obj.get("color"))
        asset = obj.get("asset", "")
        vertices, polygons = cube_mesh()
        if asset in assets:
            try:
                raw = base64.b64decode(assets[asset])
                ext = PurePosixPath(asset).suffix.lower()
                vertices, polygons = (load_obj(raw) if ext == ".obj" else load_gltf(raw, ext == ".glb", assets, asset))
            except (ValueError, KeyError, struct.error, TypeError): continue
        transformed = []
        for vx,vy,vz in vertices:
            vx,vy,vz = (vx*scale*float(obj.get("scale_x",1)), vy*scale*float(obj.get("scale_y",1)),
                        vz*scale*float(obj.get("scale_z",1)))
            ax = math.radians(float(obj.get("rotation_x",0)))
            ay = math.radians(float(obj.get("rotation_y",0)))
            az = math.radians(float(obj.get("rotation_z",0)))
            vy,vz = vy*math.cos(ax)-vz*math.sin(ax), vy*math.sin(ax)+vz*math.cos(ax)
            vx,vz = vx*math.cos(ay)-vz*math.sin(ay), vx*math.sin(ay)+vz*math.cos(ay)
            vx,vy = vx*math.cos(az)-vy*math.sin(az), vx*math.sin(az)+vy*math.cos(az)
            vx,vz = vx*math.cos(angle)-vz*math.sin(angle), vx*math.sin(angle)+vz*math.cos(angle)
            transformed.append((vx+x,vy*scale+y,vz+z+8))
        for face in polygons:
            if len(face) < 3 or not all(0 <= i < len(transformed) for i in face): continue
            p = [transformed[i] for i in face]
            if any(v[2] <= .1 for v in p): continue
            points = [(width/2+v[0]*height*.85/v[2], height/2-v[1]*height*.85/v[2]) for v in p]
            a,b,c = p[:3]
            u = [b[i]-a[i] for i in range(3)]; v = [c[i]-a[i] for i in range(3)]
            n = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
            length = math.sqrt(sum(q*q for q in n)) or 1
            shade = .35 + .65*abs((n[0]*.3+n[1]*.7-n[2]*.6)/length)
            shaded = tuple(min(255,int(c*shade)) for c in rgb)
            for i in range(1,len(points)-1):
                faces.append((sum(v[2] for v in p)/len(p), [points[0],points[i],points[i+1]], shaded))
    return [(points, rgb) for _,points,rgb in sorted(faces, key=lambda f:f[0], reverse=True)]


def scene_2d_triangles(scene, width, height, logical_size):
    """Return None when textured sprites need the image-compositing path."""
    if any(o.get("visible", True) and o.get("kind") == "sprite" for o in scene): return None
    sx, sy = width/logical_size[0], height/logical_size[1]
    triangles = []
    for obj in scene:
        if not obj.get("visible", True) or obj.get("kind") not in ("rectangle","ellipse"): continue
        x, y = width/2+float(obj.get("x",0))*sx, height/2-float(obj.get("y",0))*sy
        scale = float(obj.get("scale",1))
        w = float(obj.get("width",80))*scale*float(obj.get("scale_x",1))*sx/2
        h = float(obj.get("height",80))*scale*float(obj.get("scale_y",1))*sy/2
        angle = math.radians(float(obj.get("rotation",0)))
        if obj["kind"] == "ellipse":
            local = [(w*math.cos(i*math.tau/48),h*math.sin(i*math.tau/48)) for i in range(48)]
        else: local = [(-w,-h),(w,-h),(w,h),(-w,h)]
        points = [(x+a*math.cos(angle)-b*math.sin(angle), y+a*math.sin(angle)+b*math.cos(angle))
                  for a,b in local]
        for i in range(1,len(points)-1): triangles.append(([points[0],points[i],points[i+1]],color(obj.get("color"))))
    return triangles


def render_scene(renderer, scene, kind, width, height, assets, background, logical_size):
    bg = color(background, (32,43,64))
    if kind == "3d":
        return renderer.render_triangles(width, height, bg, scene_triangles(scene, width, height, assets))
    triangles = scene_2d_triangles(scene, width, height, logical_size)
    if triangles is not None:
        return renderer.render_triangles(width, height, bg, triangles)
    bg, spans = scene_rectangles(scene, kind, width, height, assets, background, logical_size)
    return renderer.render(width, height, bg, spans)


def scene_rectangles(scene, project_type, width, height, assets=None, background="#202b40", logical_size=None):
    assets = assets or {}
    bg = color(background, (32,43,64))
    raster = Raster(width, height, bg)
    logical_w, logical_h = logical_size or (width, height)
    sx, sy = width / logical_w, height / logical_h
    faces = []
    for obj in scene:
        if not obj.get("visible", True): continue
        kind = obj.get("kind")
        x,y,z = (float(obj.get(k,0)) for k in ("x","y","z"))
        scale = max(.01, min(100, float(obj.get("scale",1))))
        angle = math.radians(float(obj.get("rotation",0)))
        rgb = color(obj.get("color"))
        asset = obj.get("asset", "")
        if project_type == "3d" and kind in ("mesh","cube"):
            vertices, polygons = cube_mesh()
            if asset in assets:
                try:
                    raw = base64.b64decode(assets[asset])
                    ext = PurePosixPath(asset).suffix.lower()
                    vertices, polygons = (load_obj(raw) if ext == ".obj" else load_gltf(raw, ext == ".glb", assets, asset))
                except (ValueError, KeyError, struct.error, TypeError): continue
            transformed = []
            for vx,vy,vz in vertices:
                vx,vy,vz = vx*scale,vy*scale,vz*scale
                vx,vz = vx*math.cos(angle)-vz*math.sin(angle), vx*math.sin(angle)+vz*math.cos(angle)
                transformed.append((vx+x,vy+y,vz+z+8))
            for face in polygons:
                if not all(0 <= i < len(transformed) for i in face): continue
                p = [transformed[i] for i in face]
                if any(v[2] <= .1 for v in p): continue
                projected = [(width/2+v[0]*height*.85/v[2], height/2-v[1]*height*.85/v[2]) for v in p]
                if len(p) >= 3:
                    a,b,c = p[:3]
                    u = [b[i]-a[i] for i in range(3)]; v = [c[i]-a[i] for i in range(3)]
                    n = (u[1]*v[2]-u[2]*v[1], u[2]*v[0]-u[0]*v[2], u[0]*v[1]-u[1]*v[0])
                    length = math.sqrt(sum(q*q for q in n)) or 1
                    shade = .35 + .65*abs((n[0]*.3+n[1]*.7-n[2]*.6)/length)
                    faces.append((sum(v[2] for v in p)/len(p), projected, tuple(min(255,int(c*shade)) for c in rgb)))
        elif project_type == "2d" and kind in ("sprite","rectangle","ellipse"):
            cx,cy = width/2+x*sx, height/2-y*sy
            w = max(1, min(width*3, int(float(obj.get("width",80))*scale*float(obj.get("scale_x",1))*sx)))
            h = max(1, min(height*3, int(float(obj.get("height",80))*scale*float(obj.get("scale_y",1))*sy)))
            if kind == "sprite" and asset in assets:
                raster.image(base64.b64decode(assets[asset]), PurePosixPath(asset).suffix.lower(),
                             int(cx-w/2), int(cy-h/2), w, h, assets)
            elif kind == "ellipse":
                points = [(cx+w/2*math.cos(t*math.tau/48),cy+h/2*math.sin(t*math.tau/48)) for t in range(48)]
                raster.polygon(points, rgb)
            else:
                points = []
                for dx,dy in [(-1,-1),(1,-1),(1,1),(-1,1)]:
                    dx,dy = dx*w/2,dy*h/2
                    points.append((cx+dx*math.cos(angle)-dy*math.sin(angle), cy+dx*math.sin(angle)+dy*math.cos(angle)))
                raster.polygon(points, rgb)
    for _, points, rgb in sorted(faces, key=lambda f: f[0], reverse=True): raster.polygon(points, rgb)
    return bg, [r for r in raster.rectangles() if r[4] != bg]
