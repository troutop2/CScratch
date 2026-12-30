"""Render the vector editor's basic SVG shapes without optional packages."""
import math
import re
from image_pixels import png_encode, install_hint
from svg_support import parse_svg

COLORS = {"black":"000000", "white":"ffffff", "red":"ff0000", "green":"008000",
          "blue":"0000ff", "yellow":"ffff00", "orange":"ffa500", "purple":"800080",
          "gray":"808080", "grey":"808080", "cyan":"00ffff", "magenta":"ff00ff"}


def rgba(value):
    if not value or value == "none": return None
    value = COLORS.get(value.lower(), value.lstrip("#"))
    if len(value) == 3: value = "".join(c*2 for c in value)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
        raise ValueError("Install resvg-py or Inkscape for advanced SVG colors.")
    return bytes.fromhex(value) + b"\xff"


def render_basic(data, width, height):
    try: shapes = parse_svg(data.decode("utf-8-sig"), width, height)
    except (ValueError, UnicodeError) as error:
        raise ValueError("Install resvg-py or Inkscape for SVG paths, transforms and gradients.\n"
                         + install_hint("resvg-py")) from error
    pixels = bytearray(width*height*4)
    def span(y, left, right, color):
        if not 0 <= y < height: return
        a,b=max(0,math.ceil(left)),min(width,math.ceil(right))
        if b > a:
            start=(y*width+a)*4; pixels[start:start+(b-a)*4] = color*(b-a)
    def polygon(points, color):
        if not color or len(points)<3: return
        for y in range(max(0,int(min(p[1] for p in points))), min(height, int(max(p[1] for p in points))+1)):
            cuts=[]
            for (x1,y1),(x2,y2) in zip(points,points[1:]+points[:1]):
                if (y1 <= y+.5 < y2) or (y2 <= y+.5 < y1):
                    cuts.append(x1+(y+.5-y1)*(x2-x1)/(y2-y1))
            cuts.sort()
            for i in range(0,len(cuts)-1,2): span(y,cuts[i],cuts[i+1],color)
    def stroke(points, color, thickness):
        if not color: return
        radius=max(.5,thickness/2)
        for (x1,y1),(x2,y2) in zip(points,points[1:]):
            steps=max(1,math.ceil(max(abs(x2-x1),abs(y2-y1))))
            for i in range(steps+1):
                x=x1+(x2-x1)*i/steps; y=y1+(y2-y1)*i/steps
                for yy in range(max(0,math.floor(y-radius)), min(height,math.ceil(y+radius))):
                    dx=math.sqrt(max(0,radius*radius-(yy+.5-y)**2))
                    span(yy,x-dx,x+dx,color)
    for shape in shapes:
        fill, line = rgba(shape.get("fill")), rgba(shape.get("stroke"))
        if shape["kind"] in ("rect","ellipse"):
            x1,y1,x2,y2=(shape[k] for k in ("x1","y1","x2","y2"))
            if shape["kind"] == "rect": points=[(x1,y1),(x2,y1),(x2,y2),(x1,y2)]
            else:
                points=[((x1+x2)/2+(x2-x1)/2*math.cos(i*math.tau/96),
                         (y1+y2)/2+(y2-y1)/2*math.sin(i*math.tau/96)) for i in range(96)]
        else: points=shape.get("points", [])
        polygon(points, fill)
        if shape["kind"] in ("rect","ellipse","polygon") and points: points=points+[points[0]]
        stroke(points, line, shape.get("stroke_width",1))
    return png_encode(width,height,bytes(pixels))
