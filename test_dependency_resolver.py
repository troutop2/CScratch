import tempfile
import unittest
from pathlib import Path
import sys

from dependency_resolver import (create_python_environment, has_vulkan_development_files,
                                 linux_packages, windows_packages)


class DependencyResolverTests(unittest.TestCase):
    def test_vulkan_sdk_detection_uses_header_and_link_library(self):
        with tempfile.TemporaryDirectory() as folder:
            sdk = Path(folder)
            header = sdk / "include" / "vulkan" / "vulkan.h"
            library = sdk / "lib" / "libvulkan.so"
            header.parent.mkdir(parents=True)
            library.parent.mkdir(parents=True)
            header.touch()
            self.assertFalse(has_vulkan_development_files("linux", {"VULKAN_SDK": folder}))
            library.touch()
            self.assertTrue(has_vulkan_development_files("linux", {"VULKAN_SDK": folder}))

    def test_linux_package_mapping(self):
        self.assertEqual(
            linux_packages("apt-get", ["venv", "cmake", "compiler", "vulkan"]),
            ["python3-venv", "cmake", "build-essential", "libvulkan-dev"])
        self.assertEqual(
            linux_packages("dnf", ["vulkan"]),
            ["vulkan-headers", "vulkan-loader-devel"])

    def test_windows_package_mapping(self):
        self.assertEqual(windows_packages(["cmake", "compiler", "vulkan"]),
                         ["Kitware.CMake", "LLVM.LLVM", "LunarG.VulkanSDK"])

    def test_incomplete_venv_is_not_overwritten_or_used_for_global_pip(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / ".venv").mkdir()
            self.assertFalse(create_python_environment(sys.executable, folder))


if __name__ == "__main__":
    unittest.main()
