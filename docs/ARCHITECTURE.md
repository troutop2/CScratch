# CScratch architecture

CScratch is a Python desktop editor that turns visual workspaces into ordinary
C++17 projects. The IDE itself uses Python's standard-library Tkinter. It does
not require a web service or a separate runtime server.

## Technology stack

| Area | Technology | Purpose |
|---|---|---|
| Desktop UI | Python 3.10+, Tkinter, ttk | Home screen, block editor, project settings, console |
| Image handling | Pillow (optional) | Decode and resize imported images |
| Vector handling | Built-in SVG helpers; optional resvg-py or Inkscape | Import, edit, and render supported SVG content |
| Generated applications | C++17 | Code emitted from blocks and project files |
| Build system | CMake | Configure, link, and build multi-file projects |
| C++ toolchain | MSVC, GCC, or Clang | Compile generated projects |
| 2D/audio blocks | raylib (optional) | Native window, drawing, keyboard, and audio APIs |
| IDE game preview | Vulkan through Python bindings/ctypes | Render the editor's offscreen scene preview |
| Project storage | JSON `.bcp.json` files | Save workspaces, scene objects, and embedded assets |

The editor and game preview are separate: Vulkan draws the IDE's preview, while
raylib is used by generated native programs that use those blocks.

## How a project runs

```mermaid
flowchart TD
    A[cscratch.py] --> B[project_hub.py]
    B --> C[blockcpp.Editor]
    C --> D[VisualWorkspace + ProjectPanels]
    C --> E[scene_targets resolves object blocks]
    E --> F[blockcpp generates main.cpp and source files]
    F --> G[CMake configures and builds C++17]
    G --> H[Generated executable]
    H --> I[event_runtime dispatches timers and messages]
    C --> J[preview_scene + VulkanPreview]
```

1. `cscratch.py` installs the Scratch and add-on extensions, then opens the
   project hub.
2. The hub opens or creates a `.bcp.json` project. A project stores named
   workspaces (`main.cpp`, object `.cpp` files, and optional headers), scene
   objects, imported assets, and build settings.
3. Before code generation, `scene_targets.resolve_blocks` turns object-aware
   blocks into C++ statements tied to the owning object. The generator emits
   `main.cpp` and separate files for each source/header workspace.
4. `project_support.write_project` writes those generated files and a
   `CMakeLists.txt` into a temporary build directory. CMake configures the
   selected toolchain; the IDE streams configure/build output to its console.
5. Generated `main()` calls each selected source workspace's startup registrar
   and then enters the event loop. `Include script` blocks in `main.cpp` select
   which event-enabled workspaces register. If there are no `Include script`
   blocks, event-enabled source workspaces keep the existing auto-start
   behavior.
6. Event callbacks share one dispatcher thread. A 60 Hz timer is cooperative
   concurrency: each callback runs to completion on the event-loop thread.
   Scratch `Forever` blocks schedule their bodies at 60 Hz; a blocking C++
   loop or wait inside another callback still stalls that dispatcher.
7. The IDE preview is a separate path. The Python preview renderer combines
   saved scene objects with frame data and uses Vulkan; it does not display the
   generated raylib window inside the editor.

## Module map

| Module | Responsibility |
|---|---|
| `cscratch.py` | Application entry point and extension installation |
| `project_hub.py` | Recent projects, new projects, and opening saved projects |
| `blockcpp.py` | Block definitions, C++ emission, workspace generation, editor, build/run |
| `visual_workspace.py` | Canvas drawing, block dragging/snapping, and workspace interactions |
| `project_panels.py` | Project tabs, object list, preview UI, build output, and input |
| `scratch_features.py` | Scratch-style blocks, runtime, stage, and Scratch editor integration |
| `scene_blocks.py` / `scene_targets.py` | Scene API and owner/target resolution |
| `sensing_blocks.py` / `sensing_ui.py` / `editor_choices.py` | Reporter expressions and contextual field choices |
| `event_runtime.py` | C++ timer, signal, and event-dispatch runtime emitted into projects |
| `project_support.py` | Safe project paths, inferred workspace dependencies, CMake, file writing |
| `preview_scene.py` / `vulkan_preview.py` / `vulkan_pipeline.py` | IDE scene preparation and Vulkan rendering |
| `ray_blocks.py` | raylib block definitions and supporting generated helpers |
| `dependency_resolver.py` | Dependency checks, optional installation, and environment setup |
| `scratch_export.py` / `cscratch_player.py` | Scratch 3 export and standalone preview player |
| `addon_manager.py` / `addons/` | Declarative JSON block add-ons |
| `test_*.py` | Generator, dependency, lifecycle, preview, and console tests |

`blockcpp.py` is the large integration module. Keep small helpers near the
subsystem they serve; put shared project/path logic in `project_support.py`
instead of adding another generator-specific copy.
