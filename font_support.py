"""Register the bundled UI font privately for the current process."""
import ctypes
import ctypes.util
import sys
from pathlib import Path


FONT_PATH = Path(__file__).with_name("assets") / "PixelPurl.ttf"
FONT_FAMILY = "PixelPurl"


def register_bundled_font():
    if not FONT_PATH.is_file():
        return False
    try:
        if sys.platform == "win32":
            gdi = ctypes.WinDLL("gdi32", use_last_error=True)
            add_font = gdi.AddFontResourceExW
            add_font.argtypes = (ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p)
            add_font.restype = ctypes.c_int
            return bool(add_font(str(FONT_PATH), 0x10, None))
        if sys.platform.startswith("linux"):
            library = ctypes.util.find_library("fontconfig")
            if not library:
                return False
            fontconfig = ctypes.CDLL(library)
            fontconfig.FcConfigGetCurrent.restype = ctypes.c_void_p
            config = fontconfig.FcConfigGetCurrent()
            if not config:
                return False
            add_font = fontconfig.FcConfigAppFontAddFile
            add_font.argtypes = (ctypes.c_void_p, ctypes.c_char_p)
            add_font.restype = ctypes.c_int
            if not add_font(config, str(FONT_PATH).encode()):
                return False
            build_fonts = fontconfig.FcConfigBuildFonts
            build_fonts.argtypes = (ctypes.c_void_p,)
            build_fonts.restype = ctypes.c_int
            return bool(build_fonts(config))
    except (AttributeError, OSError):
        return False
    return False
