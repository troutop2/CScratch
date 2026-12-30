"""Check, offer to install, and launch CScratch's dependencies."""
import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
REQUIREMENTS = ROOT / "requirements.txt"
DESCRIPTIONS = {
    "venv": "isolated Python environment",
    "tkinter": "Tkinter (required to open the desktop app)",
    "pillow": "Pillow (image import and decoding)",
    "cmake": "CMake (project builds)",
    "compiler": "C++ compiler (project builds)",
    "vulkan": "Vulkan development files (Vulkan-linked project builds)",
}


def module_available(python, name):
    try:
        result = subprocess.run(
            [str(python), "-c", f"import {name}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return result.returncode == 0
    except OSError:
        return False


def has_vulkan_development_files(platform=None, environ=None):
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    sdk = Path(environ.get("VULKAN_SDK", ""))
    if platform == "win32":
        return (sdk / "Include" / "vulkan" / "vulkan.h").is_file() and (
            sdk / "Lib" / "vulkan-1.lib").is_file()
    if platform.startswith("linux"):
        headers = (sdk / "include" / "vulkan" / "vulkan.h",
                   Path("/usr/include/vulkan/vulkan.h"),
                   Path("/usr/local/include/vulkan/vulkan.h"))
        libraries = [sdk / "lib" / "libvulkan.so", sdk / "lib64" / "libvulkan.so"]
        for directory in (Path("/usr/lib"), Path("/usr/local/lib"),
                          Path("/lib"), Path("/usr/lib64")):
            libraries.extend(directory.glob("*/libvulkan.so"))
            libraries.append(directory / "libvulkan.so")
        return (any(path.is_file() for path in headers)
                and any(path.is_file() for path in libraries))
    return True


def missing_dependencies(python, root=ROOT, platform=None, environ=None, path=None):
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    path = environ.get("PATH") if path is None else path
    missing = []
    venv_python = Path(root) / ".venv" / ("Scripts/python.exe" if platform == "win32"
                                          else "bin/python")
    if not venv_python.is_file():
        missing.append("venv")
    if not module_available(python, "tkinter"):
        missing.append("tkinter")
    if not module_available(python, "PIL"):
        missing.append("pillow")
    if not shutil.which("cmake", path=path):
        missing.append("cmake")
    compilers = ("cl", "g++", "clang++", "c++") if platform == "win32" else (
        "g++", "clang++", "c++")
    if not any(shutil.which(name, path=path) for name in compilers):
        missing.append("compiler")
    if not has_vulkan_development_files(platform, environ):
        missing.append("vulkan")
    return missing


def linux_packages(manager, missing):
    package_names = {
        "apt-get": {
            "tkinter": "python3-tk", "venv": "python3-venv",
            "cmake": "cmake", "compiler": "build-essential",
            "vulkan": "libvulkan-dev",
        },
        "dnf": {
            "tkinter": "python3-tkinter", "venv": "python3",
            "cmake": "cmake", "compiler": "gcc-c++",
            "vulkan": "vulkan-headers vulkan-loader-devel",
        },
        "zypper": {
            "tkinter": "python3-tk", "venv": "python3",
            "cmake": "cmake", "compiler": "gcc-c++",
            "vulkan": "vulkan-devel",
        },
        "pacman": {
            "tkinter": "tk", "venv": "python",
            "cmake": "cmake", "compiler": "base-devel",
            "vulkan": "vulkan-headers",
        },
    }
    return [package for item in missing for package in
            package_names.get(manager, {}).get(item, "").split()]


def windows_packages(missing):
    package_ids = {
        "cmake": "Kitware.CMake",
        "compiler": "LLVM.LLVM",
        "vulkan": "LunarG.VulkanSDK",
    }
    return [package_ids[item] for item in missing if item in package_ids]


def ask(prompt, default=False):
    suffix = " [Y/n] " if default else " [y/N] "
    try:
        answer = input(prompt + suffix).strip().lower()
    except EOFError:
        return default
    return answer in ("y", "yes") if answer else default


def run_install(command):
    print("Running:", " ".join(map(str, command)))
    return subprocess.run(command, check=False).returncode == 0


def install_system_dependencies(missing, platform=None):
    platform = platform or sys.platform
    if platform == "win32":
        winget = shutil.which("winget")
        packages = windows_packages(missing)
        if not packages:
            return True
        if not winget:
            print("winget is unavailable; install these Windows packages manually:")
            print("  " + ", ".join(packages))
            return False
        installed = True
        for package in packages:
            if not run_install([winget, "install", "--id", package, "--exact"]):
                installed = False
        refresh_windows_environment()
        return installed

    managers = ("apt-get", "dnf", "zypper", "pacman")
    manager = next((name for name in managers if shutil.which(name)), None)
    if not manager:
        print("No supported Linux package manager found; install the missing system packages manually.")
        return False
    packages = linux_packages(manager, missing)
    if not packages:
        return True
    command = [manager, "install"]
    if manager == "pacman":
        command += ["--needed", "--noconfirm"]
    else:
        command += ["-y"]
    command += packages
    if os.geteuid() != 0:
        sudo = shutil.which("sudo")
        if not sudo:
            print("sudo is required to install system packages.")
            return False
        command.insert(0, sudo)
    return run_install(command)


def refresh_windows_environment():
    if sys.platform != "win32":
        return
    import winreg

    for hive, key in (
        (winreg.HKEY_CURRENT_USER, "Environment"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    ):
        try:
            with winreg.OpenKey(hive, key) as environment:
                try:
                    value, kind = winreg.QueryValueEx(environment, "Path")
                    if kind == winreg.REG_EXPAND_SZ:
                        value = os.path.expandvars(value)
                    os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + value
                except FileNotFoundError:
                    pass
                for name in ("VULKAN_SDK", "CMAKE_PREFIX_PATH"):
                    try:
                        value, kind = winreg.QueryValueEx(environment, name)
                        if kind == winreg.REG_EXPAND_SZ:
                            value = os.path.expandvars(value)
                        os.environ[name] = value
                    except FileNotFoundError:
                        pass
        except OSError:
            continue

    for directory in (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "CMake" / "bin",
                      Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "LLVM" / "bin"):
        if directory.is_dir():
            os.environ["PATH"] = str(directory) + os.pathsep + os.environ.get("PATH", "")
    sdk_root = Path(os.environ.get("ProgramFiles", r"C:\Program Files")).parent / "VulkanSDK"
    if not os.environ.get("VULKAN_SDK") and sdk_root.is_dir():
        versions = sorted(path for path in sdk_root.iterdir() if path.is_dir())
        if versions:
            os.environ["VULKAN_SDK"] = str(versions[-1])


def create_python_environment(base_python, root=ROOT):
    environment = Path(root) / ".venv"
    executable = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if executable.is_file():
        return True
    if environment.exists():
        print(f"{environment} exists but is incomplete; fix or rename it before retrying setup.")
        return False
    return run_install([str(base_python), "-m", "venv", str(environment)])


def ensure_python_requirements(python, root=ROOT):
    return run_install([
        str(python), "-m", "pip", "install", "-r", str(Path(root) / REQUIREMENTS.name)
    ])


def selected_python(root=ROOT, platform=None):
    platform = platform or sys.platform
    environment = Path(root) / ".venv"
    executable = environment / ("Scripts/python.exe" if platform == "win32" else "bin/python")
    return executable if executable.is_file() else Path(sys.executable)


def base_python():
    return Path(getattr(sys, "_base_executable", sys.executable))


def launch():
    python = selected_python()
    if not module_available(python, "tkinter"):
        print("Tkinter is unavailable. Install Python with Tk support, then run this launcher again.")
        return 1
    return subprocess.call([str(python), str(ROOT / "cscratch.py")], cwd=ROOT)


def main():
    if sys.version_info < (3, 10):
        print("CScratch requires Python 3.10 or newer. Install a supported Python version and retry.")
        return 1
    if sys.platform == "win32":
        refresh_windows_environment()
    python = selected_python()
    missing = missing_dependencies(python)
    if missing:
        print("Missing dependencies:")
        for item in missing:
            print("  - " + DESCRIPTIONS[item])
        if not ask("Proceed with dependency installation and then launch CScratch?"):
            print("Cancelled; CScratch was not launched.")
            return 0

        system_items = [item for item in missing if item != "pillow"]
        system_ok = install_system_dependencies(system_items) if system_items else True
        base = base_python()
        env_ok = create_python_environment(base)
        python = selected_python()
        python_ok = env_ok and ensure_python_requirements(python)
        missing = missing_dependencies(python)
        if not system_ok or not python_ok:
            print("Dependency installation did not complete successfully.")
        if missing:
            print("Still missing:")
            for item in missing:
                print("  - " + DESCRIPTIONS[item])
            if not ask("Launch anyway? Build or image features may be unavailable."):
                return 1
    return launch()


if __name__ == "__main__":
    raise SystemExit(main())
