"""Decode and resize sprite images, with a standard-library PNG fallback."""
from functools import lru_cache
import io
from pathlib import Path
import struct
import sys
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def install_hint(package):
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe" and executable.with_name("python.exe").exists():
        executable = executable.with_name("python.exe")
    return f'Install {package} for the Python running CScratch with:\n"{executable}" -m pip install {package}'


def png_encode(width, height, rgba):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data) & 0xffffffff)
    rows = b"".join(b"\0" + rgba[y*width*4:(y+1)*width*4] for y in range(height))
    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def png_decode(data):
    if not data.startswith(PNG_SIGNATURE): raise ValueError("Invalid PNG image.")
    pos, compressed, palette, transparency = 8, [], b"", b""
    width = height = depth = kind = interlace = 0
    while pos + 12 <= len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        tag, payload = data[pos+4:pos+8], data[pos+8:pos+8+length]
        if len(payload) != length: raise ValueError("Truncated PNG image.")
        pos += length + 12
        if tag == b"IHDR":
            if len(payload) != 13: raise ValueError("Invalid PNG header.")
            width,height,depth,kind,_,_,interlace = struct.unpack(">IIBBBBB", payload)
        elif tag == b"IDAT": compressed.append(payload)
        elif tag == b"PLTE": palette = payload
        elif tag == b"tRNS": transparency = payload
        elif tag == b"IEND": break
    channels = {0:1, 2:3, 3:1, 4:2, 6:4}.get(kind)
    if not width or not height or width*height > 16_777_216 or not channels:
        raise ValueError("Unsupported PNG dimensions or color format.")
    if interlace or depth not in ((1,2,4,8) if kind in (0,3) else (8,16)):
        raise ValueError("This PNG format requires Pillow. Save it as a non-interlaced PNG or install Pillow.")
    stride = (width*channels*depth+7)//8
    bpp = max(1, (channels*depth+7)//8)
    expected = (stride+1)*height
    decoder = zlib.decompressobj()
    try: raw = decoder.decompress(b"".join(compressed), expected+1)
    except zlib.error as error: raise ValueError("Invalid PNG compression.") from error
    if len(raw) != expected or not decoder.eof: raise ValueError("Invalid PNG pixel data.")
    result, previous = bytearray(width*height*4), bytearray(stride)
    for y in range(height):
        start = y*(stride+1)
        filt = raw[start]
        row = bytearray(raw[start+1:start+1+stride])
        if filt > 4: raise ValueError("Invalid PNG filter.")
        for i in range(stride):
            a = row[i-bpp] if i >= bpp else 0
            b = previous[i]
            c = previous[i-bpp] if i >= bpp else 0
            if filt == 1: value = a
            elif filt == 2: value = b
            elif filt == 3: value = (a+b)//2
            elif filt == 4:
                p = a+b-c
                pa,pb,pc = abs(p-a),abs(p-b),abs(p-c)
                value = a if pa <= pb and pa <= pc else b if pb <= pc else c
            else: value = 0
            row[i] = (row[i]+value) & 255
        for x in range(width):
            if depth < 8:
                samples = [(row[x*depth//8] >> (8-depth-(x*depth)%8)) & ((1<<depth)-1)]
            elif depth == 16:
                samples = [int.from_bytes(row[(x*channels+j)*2:(x*channels+j)*2+2], "big") for j in range(channels)]
            else: samples = list(row[x*channels:(x+1)*channels])
            scale = lambda v: v >> 8 if depth == 16 else round(v*255/((1<<depth)-1))
            if kind == 3:
                idx = samples[0]
                if idx*3+3 > len(palette): raise ValueError("Invalid PNG palette.")
                pixel = (*palette[idx*3:idx*3+3], transparency[idx] if idx < len(transparency) else 255)
            elif kind in (0,4):
                gray = scale(samples[0])
                alpha = scale(samples[1]) if kind == 4 else (
                    0 if len(transparency)==2 and samples[0]==int.from_bytes(transparency,"big") else 255)
                pixel = (gray,gray,gray,alpha)
            else:
                alpha = scale(samples[3]) if kind == 6 else 255
                if kind == 2 and len(transparency)==6 and samples == list(struct.unpack(">HHH",transparency)): alpha = 0
                pixel = (*map(scale,samples[:3]), alpha)
            offset = (y*width+x)*4
            result[offset:offset+4] = bytes(pixel)
        previous = row
    return width, height, bytes(result)


@lru_cache(maxsize=32)
def decode_image(data, ext):
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        with Image.open(io.BytesIO(data)) as image:
            image = image.convert("RGBA")
            return image.width, image.height, image.tobytes()
    if ext == ".png": return png_decode(data)
    raise ValueError("This image format needs Pillow.\n" + install_hint("Pillow"))


@lru_cache(maxsize=48)
def resized_image(data, ext, width, height):
    width, height = max(1,int(width)), max(1,int(height))
    sw,sh,pixels = decode_image(data, ext)
    if (sw,sh) == (width,height): return pixels
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        return Image.frombytes("RGBA",(sw,sh),pixels).resize((width,height), Image.Resampling.LANCZOS).tobytes()
    # Bilinear interpolation in premultiplied alpha avoids dark transparent edges.
    out = bytearray(width*height*4)
    for y in range(height):
        sy = max(0, min(sh-1, (y+.5)*sh/height-.5)); y0=int(sy); y1=min(sh-1,y0+1); fy=sy-y0
        for x in range(width):
            sx=max(0,min(sw-1,(x+.5)*sw/width-.5)); x0=int(sx); x1=min(sw-1,x0+1); fx=sx-x0
            positions=((y0*sw+x0)*4,(y0*sw+x1)*4,(y1*sw+x0)*4,(y1*sw+x1)*4)
            weights=((1-fx)*(1-fy),fx*(1-fy),(1-fx)*fy,fx*fy)
            alpha=sum(pixels[p+3]*w for p,w in zip(positions,weights))
            target=(y*width+x)*4
            if alpha:
                for c in range(3):
                    out[target+c]=min(255,round(sum(pixels[p+c]*pixels[p+3]*w for p,w in zip(positions,weights))/alpha))
            out[target+3]=min(255,round(alpha))
    return bytes(out)
