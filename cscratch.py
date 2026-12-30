"""CScratch desktop entry point."""
import os
from pathlib import Path
import sys

# Direct launches also use the project's environment when it exists.
if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    environment = root / ".venv"
    if Path(sys.prefix).resolve() != environment.resolve():
        candidates = (environment/"Scripts"/"python.exe", environment/"bin"/"python.exe",
                      environment/"bin"/"python")
        local_python = next((p for p in candidates if p.is_file()), None)
        if local_python:
            os.execv(str(local_python), [str(local_python), str(root/"cscratch.py"), *sys.argv[1:]])
    if os.name == "nt" and not os.environ.get("CMAKE_PREFIX_PATH"):
        from dependency_resolver import refresh_windows_environment
        refresh_windows_environment()

from project_hub import launch_home
import blockcpp
import scratch_features
import addon_manager

scratch_features.install(blockcpp)
addon_manager.install(blockcpp)

if __name__ == "__main__":
    launch_home()
