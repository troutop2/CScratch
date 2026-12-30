import base64
import io
import json
import unittest
from unittest.mock import patch

from project_lifecycle import remove_entity
from svg_render import inkscape_path, sprite_size, svg_sprite_png


class LifecycleTests(unittest.TestCase):
    def test_delete_sprite_and_owned_script_asset(self):
        objects = [{"name":"Cat", "script":"objects/Cat.cpp", "asset":"assets/cat.svg"}]
        workspaces = {"main.cpp":{"blocks":[]}, "objects/Cat.cpp":{"blocks":[]}}
        assets = {"assets/cat.svg":base64.b64encode(b"<svg/>").decode()}
        scripts, removed = remove_entity(objects, workspaces, {}, assets, 0)
        self.assertEqual(scripts, ["objects/Cat.cpp"])
        self.assertEqual(removed, ["assets/cat.svg"])
        saved = json.loads(json.dumps({"objects":objects, "workspaces":workspaces, "assets":assets}))
        self.assertFalse(saved["objects"])
        self.assertNotIn("objects/Cat.cpp", saved["workspaces"])
        self.assertFalse(saved["assets"])

    def test_shared_asset_and_script_survive(self):
        objects = [{"name":n, "script":"objects/shared.cpp", "asset":"assets/cat.png"} for n in ("A","B")]
        workspaces = {"objects/shared.cpp":{"blocks":[]}}
        assets = {"assets/cat.png":"AA=="}
        self.assertEqual(remove_entity(objects, workspaces, {}, assets, 0), ([], []))
        self.assertIn("objects/shared.cpp", workspaces)
        self.assertIn("assets/cat.png", assets)

    def test_code_referenced_asset_survives(self):
        objects = [{"name":"Cat", "script":"objects/Cat.cpp", "asset":"assets/cat.png"}]
        workspaces = {"main.cpp":{"blocks":[{"fields":{"asset":'"assets/cat.png"'}}]},
                      "objects/Cat.cpp":{"blocks":[]}}
        assets = {"assets/cat.png":"AA=="}
        remove_entity(objects, workspaces, {}, assets, 0)
        self.assertIn("assets/cat.png", assets)

    def test_svg_paths_and_gradient(self):
        try: import resvg_py
        except ImportError:
            if not inkscape_path(): self.skipTest("No SVG renderer installed")
        from image_pixels import png_decode
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="60"><defs><linearGradient id="g"><stop stop-color="red"/><stop offset="1" stop-color="blue"/></linearGradient></defs><g transform="translate(10 5)"><path d="M0 0 H90 V45 H0 Z" fill="url(#g)"/></g></svg>'
        self.assertEqual(sprite_size(svg, ".svg"), (120, 60))
        width, height, pixels = png_decode(svg_sprite_png(svg))
        def pixel(x,y):
            i=(y*width+x)*4
            return pixels[i:i+4]
        left, right = pixel(170, 170), pixel(750, 170)
        self.assertGreater(left[0], right[0])
        self.assertLess(left[2], right[2])
        self.assertEqual(pixel(0, 0)[3], 0)

    def test_png_and_basic_svg_without_pillow(self):
        from image_pixels import png_encode, png_decode, resized_image
        from svg_render import render_svg_png
        png = png_encode(2, 1, bytes((255,0,0,255, 0,0,255,128)))
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="10"><rect width="20" height="10" fill="red"/></svg>'
        with patch.dict("sys.modules", {"PIL":None, "resvg_py":None}), patch("svg_render.inkscape_path", return_value=None):
            self.assertEqual(sprite_size(png, ".png"), (2,1))
            self.assertEqual(sprite_size(svg, ".svg"), (20,10))
            self.assertEqual(len(resized_image(png, ".png", 4, 2)), 32)
            width,height,pixels=png_decode(render_svg_png(svg,20,10))
            self.assertEqual((width,height), (20,10))
            self.assertEqual(pixels[:4], bytes((255,0,0,255)))
            from preview_scene import Raster
            raster = Raster(20,10,(0,0,0))
            self.assertTrue(raster.image(svg, ".svg", 0,0,20,10,{}))
            self.assertEqual(raster.pixels[:3], bytes((255,0,0)))

    def test_svg_missing_renderer_error(self):
        with patch.dict("sys.modules", {"resvg_py":None}), patch("svg_render.inkscape_path", return_value=None):
            with self.assertRaisesRegex(ValueError, "Install resvg-py or Inkscape"):
                svg_sprite_png(b'<svg xmlns="http://www.w3.org/2000/svg" width="7" height="7"><path d="M0 0L7 7"/></svg>')


if __name__ == "__main__":
    unittest.main()
