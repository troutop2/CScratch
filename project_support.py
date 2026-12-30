"""Project files and CMake generation for BlockCpp."""
from pathlib import Path, PurePosixPath
import re
import base64


def project_name(name):
    p = PurePosixPath(name)
    if (not name or not re.fullmatch(r"[A-Za-z0-9_./ -]+", name) or "\\" in name or ":" in name or p.is_absolute()
            or any(part in (".", "..") for part in name.split("/"))
            or any(not part for part in name.split("/"))
            or name.lower() in ("main.cpp", "cmakelists.txt")):
        raise ValueError("Use a relative file path such as src/app.cpp or app.hpp.")
    if p.suffix.lower() not in (".cpp", ".cc", ".cxx", ".h", ".hpp", ".hh", ".glsl", ".vert", ".frag", ".comp"):
        raise ValueError("Use a C++ source, header, or shader file extension.")
    return name

def asset_name(name):
    p = PurePosixPath(name)
    allowed = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".wav", ".ogg", ".mp3",
               ".flac", ".ttf", ".otf", ".obj", ".gltf", ".glb", ".svg", ".json", ".txt", ".csv", ".dat"}
    if (not name or not re.fullmatch(r"[A-Za-z0-9_./ -]+", name) or p.is_absolute()
            or any(part in ("", ".", "..") for part in name.split("/"))
            or p.suffix.lower() not in allowed):
        raise ValueError("Use a relative asset path with a supported image, vector, audio, font, model, or data extension.")
    return name


def cmake_text(files, vulkan=False, extra="", raylib=False, events=False):
    sources = ["main.cpp"] + [project_name(n) for n in files if Path(n).suffix.lower() in (".cpp", ".cc", ".cxx")]
    quoted = " ".join('"' + n.replace('"', '\\"').replace('$', '\\$').replace(';', '\\;') + '"' for n in sources)
    lines = ["cmake_minimum_required(VERSION 3.16)", "project(BlockCppApp LANGUAGES CXX)",
             "add_executable(blockcpp_app " + quoted + ")",
             "target_compile_features(blockcpp_app PRIVATE cxx_std_17)",
             'target_include_directories(blockcpp_app PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")',
             'set_target_properties(blockcpp_app PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin")']
    if vulkan:
        lines += ["find_package(Vulkan REQUIRED)", "target_link_libraries(blockcpp_app PRIVATE Vulkan::Vulkan)"]
        shaders = [n for n in files if Path(n).suffix.lower() in (".vert", ".frag", ".comp")]
        if shaders:
            lines += ['find_program(BLOCKCPP_GLSLC glslc HINTS "$ENV{VULKAN_SDK}" PATH_SUFFIXES bin Bin)',
                      'if(NOT BLOCKCPP_GLSLC)', '  message(FATAL_ERROR "glslc is required to compile shaders")',
                      'endif()']
            outputs = []
            for n in shaders:
                project_name(n)
                out = "${CMAKE_BINARY_DIR}/shaders/" + n + ".spv"
                parent = str(PurePosixPath(n).parent)
                lines += ['add_custom_command(OUTPUT "' + out + '"',
                          '  COMMAND "${CMAKE_COMMAND}" -E make_directory "${CMAKE_BINARY_DIR}/shaders/' + parent + '"',
                          '  COMMAND "${BLOCKCPP_GLSLC}" "${CMAKE_CURRENT_SOURCE_DIR}/' + n + '" -o "' + out + '"',
                          '  DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/' + n + '" VERBATIM)']
                outputs.append('"' + out + '"')
            lines += ["add_custom_target(blockcpp_shaders ALL DEPENDS " + " ".join(outputs) + ")",
                      "add_dependencies(blockcpp_app blockcpp_shaders)"]
    if raylib:
        lines += ["find_package(raylib REQUIRED)", "target_link_libraries(blockcpp_app PRIVATE raylib)"]
    if events:
        lines += ["find_package(Threads REQUIRED)", "target_link_libraries(blockcpp_app PRIVATE Threads::Threads)"]
    if extra.strip():
        lines += ["", "# Project CMake additions", extra]
    return "\n".join(lines) + "\n"


def write_project(folder, source, files, vulkan, extra="", raylib=False, events=False, assets=None):
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    (root / "main.cpp").write_text(source, encoding="utf-8")
    (root / "CMakeLists.txt").write_text(cmake_text(files, vulkan, extra, raylib, events), encoding="utf-8")
    for name, content in files.items():
        target = root / project_name(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    for name, content in (assets or {}).items():
        target = root / asset_name(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(content, validate=True))


VULKAN_PROBE = """VkApplicationInfo app{};
app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
app.pApplicationName = "BlockCpp Vulkan";
app.apiVersion = VK_API_VERSION_1_0;
VkInstanceCreateInfo info{};
info.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
info.pApplicationInfo = &app;
VkInstance instance = VK_NULL_HANDLE;
if (vkCreateInstance(&info, nullptr, &instance) != VK_SUCCESS) {
    std::cerr << "Could not create Vulkan instance.\\n";
    return 1;
}
uint32_t count = 0;
VkResult result = vkEnumeratePhysicalDevices(instance, &count, nullptr);
if (result != VK_SUCCESS || count == 0) {
    std::cerr << "No Vulkan devices found.\\n";
    vkDestroyInstance(instance, nullptr);
    return 1;
}
std::vector<VkPhysicalDevice> devices(count);
result = vkEnumeratePhysicalDevices(instance, &count, devices.data());
if (result != VK_SUCCESS && result != VK_INCOMPLETE) {
    vkDestroyInstance(instance, nullptr);
    return 1;
}
for (uint32_t i = 0; i < count; ++i) {
    VkPhysicalDeviceProperties properties{};
    vkGetPhysicalDeviceProperties(devices[i], &properties);
    std::cout << properties.deviceName << std::endl;
}
vkDestroyInstance(instance, nullptr);"""
