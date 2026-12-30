import os
import shutil
import subprocess
import tempfile
import unittest

from blockcpp import (make_block, generate, sample, configured, event_sample, graphics_sample,
                      uses_raylib, scheduler_sample, audio_sample)
from project_support import project_name, asset_name, cmake_text, write_project, VULKAN_PROBE
import base64


class GeneratorTests(unittest.TestCase):
    def test_graphics_blocks(self):
        nodes = graphics_sample()
        self.assertTrue(uses_raylib(nodes))
        source = generate(nodes)
        self.assertIn("#include <raylib.h>", source)
        self.assertIn("blockcppButton(", source)
        self.assertIn("CloseWindow();", source)
        self.assertIn("find_package(raylib REQUIRED)", cmake_text({}, raylib=True))
        self.assertIn("blockcppTone", generate(audio_sample()))

    def test_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            write_project(folder, generate([]), {}, False,
                          assets={"audio/click.wav": base64.b64encode(b"sample").decode("ascii")})
            with open(os.path.join(folder, "audio", "click.wav"), "rb") as f:
                self.assertEqual(f.read(), b"sample")
        with self.assertRaises(ValueError): asset_name("../bad.wav")

    @unittest.skipUnless(shutil.which("g++") or shutil.which("clang++"), "Compiler unavailable")
    def test_event_runtime(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        start = make_block("started")
        start["body"] = [configured("send", name="list", value="std::vector<int>{3, 7}")]
        receive = configured("receiver", name="list", payload="payload")
        receive["body"] = [configured("unpack", type="std::vector<int>", name="values"),
                           configured("print", value="values[1]"), make_block("stop_events")]
        scheduler = scheduler_sample()
        next(b for b in scheduler if b["kind"] == "timer")["fields"]["rate"] = "1000"
        for nodes, expected in (([start, receive], ["7"]),
                                (event_sample(), ["Event demo started"] + [str(i) for i in range(1, 11)]),
                                (scheduler, ["Completed task " + str(i) for i in range(1, 4)])):
            with tempfile.TemporaryDirectory() as folder:
                src = os.path.join(folder, "main.cpp")
                exe = os.path.join(folder, "program.exe" if os.name == "nt" else "program")
                with open(src, "w", encoding="utf-8") as f: f.write(generate(nodes))
                cmd = [compiler, "-std=c++17", src, "-o", exe]
                if os.name != "nt": cmd.append("-pthread")
                subprocess.run(cmd, check=True, capture_output=True)
                result = subprocess.run([exe], check=True, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.stdout.splitlines(), expected)

    def test_project_files(self):
        with tempfile.TemporaryDirectory() as folder:
            write_project(folder, generate(sample()), {"src/app.cpp": "int f() { return 1; }"}, True)
            with open(os.path.join(folder, "CMakeLists.txt"), encoding="utf-8") as f:
                cmake = f.read()
            self.assertIn("Vulkan::Vulkan", cmake)
            self.assertIn("src/app.cpp", cmake)
            self.assertTrue(os.path.isfile(os.path.join(folder, "src", "app.cpp")))
        for name in ("../bad.cpp", "/bad.cpp", "main.cpp", "a;bad.cpp"):
            with self.assertRaises(ValueError): project_name(name)

    def test_vulkan_shader_configuration(self):
        self.assertIn("glslc", cmake_text({"shaders/basic.vert": ""}, True))
        self.assertIn("vkCreateInstance", VULKAN_PROBE)
        self.assertIn('instance.\\n"', VULKAN_PROBE)

    @unittest.skipUnless(shutil.which("cmake") and (shutil.which("g++") or shutil.which("clang++")),
                         "CMake and compiler required")
    def test_multifile_build(self):
        with tempfile.TemporaryDirectory() as folder:
            src, build = os.path.join(folder, "src"), os.path.join(folder, "build")
            write_project(src, '#include "app.hpp"\nint main() { return answer() == 42 ? 0 : 1; }\n',
                          {"app.hpp": "int answer();", "app.cpp": '#include "app.hpp"\nint answer() { return 42; }'}, False)
            compiler = shutil.which("g++") or shutil.which("clang++")
            args = ["cmake", "-S", src, "-B", build, "-DCMAKE_BUILD_TYPE=Debug"]
            if os.name != "nt": args.append("-DCMAKE_CXX_COMPILER=" + compiler)
            subprocess.run(args, check=True, capture_output=True)
            subprocess.run(["cmake", "--build", build, "--config", "Debug"], check=True, capture_output=True)
            exe = "blockcpp_app.exe" if os.name == "nt" else "blockcpp_app"
            candidates = [os.path.join(build, "bin", exe), os.path.join(build, "bin", "Debug", exe)]
            subprocess.run([next(p for p in candidates if os.path.isfile(p))], check=True)

    def test_sample(self):
        code = generate(sample())
        self.assertIn("int main()", code)
        self.assertIn("for (int i = 0; i < 5; ++i)", code)
        self.assertIn('std::cout << "Count: " << i', code)

    def test_nested_and_function(self):
        fn = make_block("function")
        fn["body"] = [make_block("print")]
        branch = make_block("else")
        branch["body"] = [make_block("call")]
        branch["otherwise"] = [make_block("print")]
        code = generate([fn, branch])
        self.assertIn("void work()", code)
        self.assertIn("} else {", code)
        self.assertIn("work();", code)

    @unittest.skipUnless(shutil.which("g++") or shutil.which("clang++"), "Compiler unavailable")
    def test_compile_and_run(self):
        compiler = shutil.which("g++") or shutil.which("clang++")
        with tempfile.TemporaryDirectory(dir=os.getcwd()) as folder:
            src = os.path.join(folder, "main.cpp")
            exe = os.path.join(folder, "program.exe" if os.name == "nt" else "program")
            with open(src, "w", encoding="utf-8") as f:
                f.write(generate(sample()))
            subprocess.run([compiler, "-std=c++17", src, "-o", exe], check=True, capture_output=True)
            result = subprocess.run([exe], check=True, capture_output=True, text=True)
            self.assertEqual(result.stdout.splitlines(), ["Hello, world!"] + ["Count: " + str(i) for i in range(5)])


if __name__ == "__main__":
    unittest.main()
