"""Short, actionable explanations for common native build failures."""
import re
import sys


_LOCATION = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+)(?::(?P<column>\d+))?:\s*(?:fatal )?error:\s*(?P<message>.+)$")
_MSVC_LOCATION = re.compile(
    r"^(?P<file>.+?)\((?P<line>\d+)(?:,(?P<column>\d+))?\):\s*error\s+\w+:\s*(?P<message>.+)$")
_MISSING_FILE = re.compile(r"fatal error:\s*['\"]?(?P<file>[^:'\"]+)['\"]?:\s*no such file or directory", re.I)


def explain_build_failure(output):
    lines = output.splitlines()
    errors = []
    for line in lines:
        message = None
        location = None
        match = _LOCATION.match(line) or _MSVC_LOCATION.match(line)
        if match:
            location = f'{match["file"]}:{match["line"]}'
            message = match["message"]

        lower = line.lower()
        if "could not find" in lower and "vulkan" in lower:
            message = "Vulkan development files are missing. Install the Vulkan SDK, or on Debian/Ubuntu run " \
                      "'sudo apt install libvulkan-dev'; then rerun the build."
            if sys.platform == "win32":
                message = "Vulkan development files are missing. Install the Vulkan SDK, ensure VULKAN_SDK is " \
                          "set, then restart CScratch and rerun the build."
        elif "could not find" in lower and "raylib" in lower:
            message = "raylib's CMake package is missing; install raylib development files and make its CMake config visible."
        elif "glslc is required" in lower:
            message = "The project has shader files but glslc is missing; install the Vulkan SDK or shader compiler."
        elif missing_file := _MISSING_FILE.search(line):
            filename = missing_file["file"]
            if filename.lower().endswith((".h", ".hh", ".hpp", ".hxx")):
                message = f"Header '{filename}' is missing; install its development package or add its include directory."
            else:
                message = f"File '{filename}' is missing; check its path and the project file list."
        elif "undefined reference" in lower or "unresolved external" in lower:
            message = "Linking failed; add the library that defines this symbol in Project → Additional CMake commands."
        elif "not declared in this scope" in lower or "undeclared identifier" in lower:
            message = "This name is not visible here; check its spelling, declaration order, scope, and required includes."
        elif "expected " in lower and ("before" in lower or " at end" in lower or " after" in lower):
            message = "The compiler found invalid C++ syntax near this location; check the indicated block and its neighboring fields."
        elif "cmake error" in lower and message is None:
            message = "CMake could not configure the project; review the missing-package or configuration detail above."

        if message:
            if location:
                message = f"{location}: {message}"
            if message not in errors:
                errors.append(message)

    if not errors:
        errors.append("No common cause was recognized. Review the first compiler or CMake error above.")
    return "Build failed helper:\n" + "\n".join(f"- {message}" for message in errors[:4])
