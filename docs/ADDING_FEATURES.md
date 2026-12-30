# Maintaining and extending CScratch

This guide is for someone learning the project. Make a small change, run the
focused test, and then run the full suite before committing.

## Set up and run

1. Install Python 3.10 or newer with Tkinter.
2. From the repository root, create an environment and install Python
   dependencies:

   ```text
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

   On Linux, activate `.venv` and use `python3`; your distribution may package
   Tkinter separately. `requirements-svg.txt` is optional and only needed for
   the advanced SVG renderer.
3. Start the IDE with `.venv\Scripts\python.exe cscratch.py` on Windows, or
   `python3 cscratch.py` on Linux.
4. For native builds, install CMake and a C++17 compiler. Install raylib for
   raylib projects and the Vulkan SDK/loader for Vulkan projects. The launcher
   can offer to install missing dependencies, but system package installation
   is optional.
5. Run tests with `.venv\Scripts\python.exe -m unittest` on Windows or
   `python -m unittest` inside the environment on Linux. Tests that require
   optional compilers, CMake, Vulkan, or image packages may skip or vary by
   machine.

Never run a project or add-on you do not trust: generated programs execute
native C++ with the current user's permissions.

## Add a normal C++ block

1. Add its default name, category, fields, and whether it has a nested body to
   `SPECS` in `blockcpp.py`.
2. Add the emitted statement in `emit`. For a nested block, follow the
   existing `if`, `while`, or `scope` pattern and emit its body at `depth + 1`.
3. If the block needs a library or runtime, update the relevant detection
   helper (`uses_raylib`, `uses_events`, `uses_scene`, or `uses_sensing`) so
   generated includes and link settings are correct.
4. Add a focused regression test in `test_blockcpp.py`. If the result affects
   project files or a rendered scene, add coverage to
   `test_project_preview.py` or `test_project_lifecycle.py`.

## Add a Scratch-style block

`cscratch.py` calls `scratch_features.install(blockcpp)` after importing the
base editor. That installer adds block specs and wraps selected generator
functions.

1. Add simple Scratch statements to `BLOCKS` in `scratch_features.py`.
   Expressions that are nested in inputs are described in `sensing_blocks.py`.
2. Add nested control blocks to `LOOPS` and their generation behavior to the
   installed `emit` wrapper.
3. If a block needs native behavior, implement or extend the C++ `RUNTIME`
   string in `scratch_features.py`. Keep it inline-safe because the runtime can
   be emitted from more than one C++ source file.
4. Update runtime-detection logic so a project that uses the new block gets
   the required runtime, headers, and libraries.
5. Test both direct `main.cpp` generation and a separate object workspace.
   Object code is generated as a translation unit, then startup registration
   is added to it; bugs can appear only in this multi-file path.

## Add an object script or startup behavior

- Each visual source workspace is a separate C++ translation unit. It does not
  have its own `main()`; the single program entry point belongs in generated
  `main.cpp`.
- Event-enabled source workspaces get a stable startup registrar. `main()`
  calls the selected registrars before entering `blockcpp::run()`.
- Put **Include script** blocks in `main.cpp` to choose which source
  workspaces start. If none are present, existing behavior auto-starts every
  event-enabled source workspace.
- A `Forever` body is a 60 Hz timer callback, not a blocking `while (true)`
  loop. Keep each tick short. Timer callbacks run on one shared dispatcher
  thread, not on separate threads.
- `scene_targets.resolve_blocks` rewrites object-specific blocks after reading
  the owning object. Update that module if a new object reporter needs owner
  context.
- Add a regression test that checks generated `main()` invokes the registrar,
  the forever body is scheduled, and the callback can stop the event loop.

## Add project settings, UI, or a dependency

- Add project fields to the save/load path and update `project_hub.py` or
  `project_panels.py` where users edit them.
- Put field dropdowns and contextual choices in `editor_choices.py`.
- Put dependency detection and launcher/environment setup in
  `dependency_resolver.py`; do not hard-code machine-specific paths in the
  generator.
- CMake text and project file validation belong in `project_support.py`.
  Update `cmake_text` and its tests when adding a link dependency.
- Keep preview-only drawing in the `preview_scene.py`/Vulkan path. Do not
  assume that the IDE preview and a generated raylib executable are the same
  window or use the same rendering backend.

For palette-only C++ blocks, prefer a declarative JSON add-on. Read
[`../addons/README.md`](../addons/README.md) for its manifest format and
limitations.

## Changes that should stay in sync

When adding or changing a block, check all of these as applicable:

- `SPECS` and generated C++ output
- C++ includes, runtime helpers, and CMake link requirements
- `ROOT_ONLY`, `HATS`, `EVENTS`, or capability detection
- Editor choices, palette/category appearance, and labels
- Project serialization, export, and standalone player behavior
- User-facing README/guide text
- A focused test that fails before the change

Run the narrow tests while iterating, then run the full suite:

```text
python -m unittest
```

For a native project change, also configure/build a small generated CMake
project when the needed toolchain and libraries are installed. Inspect
`git diff --check` and the final diff before committing.
