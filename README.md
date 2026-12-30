# CScratch

## Variables and sensing

**Build & Run** opens the unified console. Type at the **>** prompt at the bottom and press Enter to send input to the running program. **End input** sends end-of-file. The prompt is enabled once the program starts.

Use **Declare variable** to create a variable before reading or printing it. The type picker accepts `std::string`, and `str` and `string` are accepted as aliases. For example, declare `name` as `std::string`, use **Read input** with `name`, then print `"Hello " + name + "!"`.

Variable fields offer a dropdown of declarations visible at that block. Expression fields also offer a **Variables** menu and a **Block…** editor. Drag sensing and operator reporters into a value or condition field, or use **Block…** to nest them.

In game projects, click the preview to give it keyboard focus. Sensing blocks read keys, mouse buttons and coordinates, object touching, distance and elapsed time. Touching currently uses axis-aligned bounds. Object sensing uses the script's owning object. The standalone player supports the same preview input.

**Wait seconds**, **Wait until**, and ordinary C++ loops execute synchronously and can block the event dispatcher. Scratch **Forever** runs its body as a 60 Hz timer callback. Prefer tick or timer hats for other responsive event handlers.

A Scratch-style, block-based C++ desktop IDE for Windows and Linux.

Maintainers: see the [architecture overview](docs/ARCHITECTURE.md) and
[beginner's guide to maintaining and extending CScratch](docs/ADDING_FEATURES.md).

## Start

Install Python 3.10+ with Tkinter, then run `python cscratch.py` on Windows or `python3 cscratch.py` on Linux. Windows also has `CScratch.bat`. On Debian/Ubuntu, Tkinter is available as `python3-tk`.

For automatic setup, use `CScratch.bat` on Windows or `launch.sh` on Linux. Before starting CScratch, the launcher checks for Python/Tkinter, Pillow, CMake, a C++ compiler, and Vulkan development files. If anything is missing, it asks before attempting installation. Declining cancels launch; if installation is incomplete, it offers to start without the missing optional build dependencies. Linux may require `python3-venv` to create the project-local Python environment.

CScratch uses Comic Sans MS for interface and block text. C++ source and build output remain in a
monospaced font for readability.

Install GCC or Clang for simple programs. MSVC works from a Developer Command Prompt. Select a compiler in Settings if automatic detection fails. Multi-file and Vulkan projects require CMake and a configured C++ toolchain. CMake selects its toolchain from the environment.
Vulkan projects also require the Vulkan SDK or system development files (on Debian/Ubuntu, `libvulkan-dev`). CMake checks for these before compiling. When a native build fails, the output panel adds a short helper for common syntax, include, linker, Vulkan, and raylib errors.

The home page lists recently opened projects. Choose **New project** to create a Terminal app, 2D game, 3D game, or Desktop app. Projects are saved as `.bcp.json` files. Install the optional image dependency with `python -m pip install -r requirements.txt`.

## Game projects and preview

2D and 3D projects show a Vulkan preview and an object list. Use **Build** to compile, **Build & Run** to compile and start the program, **Stop** to terminate it, and **Fullscreen** to expand the preview. Project settings control the output resolution. The bottom-right **Import** menu adds images, static models, or C++ files. Select an object to open its script workspace and edit its properties. The preview also supports dragging selected objects.

The Vulkan preview requires a compatible graphics driver and Vulkan loader (`vulkan-1.dll` on Windows or `libvulkan.so.1` on Linux). The editor uses an offscreen Vulkan renderer and displays the resulting image in its preview. The Vulkan Scene blocks generate C++ frame commands. Use the tick or timer events to present frames. Object position and visibility blocks address objects by name.

Pillow handles PNG, JPEG, WebP and BMP sprites. PNG and basic SVG shapes also have a built-in fallback. SVG paths, transforms and gradients use resvg-py or Inkscape. To use resvg-py instead of Inkscape, install `requirements-svg.txt` with the project environment's Python. The built-in vector editor still supports a smaller set of editable shapes. OBJ, glTF and GLB support is limited to static geometry. The current 3D path projects and sorts faces on the CPU and draws colored triangles through Vulkan. Textured sprites are composited on the CPU. Materials, animation, full glTF scene transforms, and a GPU depth buffer are not implemented yet.

Importing an image into a 2D project creates a sprite and an attached script. Deleting a sprite removes its exclusive script and unused imported asset from the project. Shared assets and scripts are retained. Save the project to persist deletions. The original image on disk is untouched.

Exported scene projects include `cscratch_player.py` and the renderer modules. After building, run `python cscratch_player.py path/to/executable` from the export folder to display the project. The player requires Python, Tkinter and Vulkan.

Terminal projects use the console output panel and support C++ headers through project files. Desktop projects also include a separate UI layout designer. It exports a Qt `.ui` file; connect that file to your C++ Qt application to run the interface.

## Editing

- Choose a category on the left and drag blocks onto the dotted canvas. Scripts can be positioned freely. Blocks snap into stacks and control cavities, with a blue insertion guide. Event hats have a top cap and output connector; stop, return, break, and continue blocks have a flat bottom and cannot accept a following block. Drag a block to move the blocks connected below it.
- The workspace tabs keep independent block layouts for `main.cpp` and each `.cpp`, `.h`, or `.hpp` visual file. New file, Rename, and Delete manage workspaces; `main.cpp` cannot be renamed or deleted. Header workspaces include class, struct, enum, access-section, member, method-declaration, constant, alias, and function-declaration blocks. Implementation workspaces provide class-qualified method definitions.
- Define object blocks generate engine-neutral C++ classes for 2D sprites and backgrounds, 3D models and environments, cameras, lights, audio sources, UI elements, tables, and custom objects. Custom objects can be 2D, 3D, or non-spatial. The object-type selector filters the property blocks; 2D and 3D properties include transforms, visibility, collision, textures, and their respective animation/layer or material/mesh/lighting settings. Generated state types expose an `ObjectBackend` interface for future graphics adapters without embedding engine calls in visual blocks.
- Drop in the middle of a control block to nest it. Use the else row to add blocks to the else branch. Select a block to edit its properties.
- Double-click an input bubble to edit it. Use Fields for all properties, and Copy or Delete for the selected block. Drag a block back onto the block palette to delete it and the connected blocks shown in the drag preview. Scroll or middle-drag to pan, and use the zoom buttons to zoom. Show C++ source toggles the generated source pane.
- Use Advanced blocks for global declarations, structs, and multiline C++. Function declarations allow functions to call each other.
- Project opens a file editor for additional C++ sources, headers, and shader files. Add files using relative paths such as `src/app.cpp` and `app.hpp`. The project dialog also sets the main signature and accepts additional CMake commands.
- Save as `.bcp.json`. Export C++ writes the generated main file. Export project writes all files and CMakeLists.txt into an empty folder.
- Settings can enable **Wobbly blocks** for springy motion while dragging; it is off by default to keep the canvas light.
- **Export Scratch 3 (.sb3)** writes a Scratch project archive for compatible 2D blocks and sprites. Unsupported C++-specific blocks and non-sprite objects are reported before export.
- Build & Run opens the collapsible build output panel below. Enter standard input in the Input tab before running. Stop terminates the active process.

## Vulkan

Choose Templates → Vulkan GPU probe to start a program that creates a Vulkan instance and lists available GPUs. The template enables Vulkan linking in Project. Vulkan blocks accept multiline API calls. Install the Vulkan SDK and ensure CMake can find it. A compatible graphics driver is required.

With Vulkan enabled, project files ending in `.vert`, `.frag`, or `.comp` are compiled with `glslc` during the CMake build. SPIR-V files are placed under the build directory's `shaders` folder. The starter probes the GPU and does not create a rendering window or pipeline. Add those through C++ blocks or project files.

For other libraries, use Additional CMake commands in Project. For example, a project can call `find_package(glfw3 REQUIRED)` and `target_link_libraries(blockcpp_app PRIVATE glfw)` when GLFW is installed.

## Tests

Run `python -m unittest -v`. Compiler and CMake tests run when their tools are available. Vulkan runtime testing requires an installed SDK and compatible driver.

Running a project executes it with your user privileges. Run code you trust.

## Events and application blocks

The Events palette provides multiple start and end hats, a default 60 Hz tick, named timers, signal receivers, sending signals, timer enable/disable, stopping the loop, and **Include script**. Add Include script blocks to `main.cpp` to choose source workspaces to start alongside main; without them, all event-enabled source workspaces start by default. Included scripts register their handlers before the event loop begins. Callbacks run on the same event-loop thread, not separate OS threads.

Ordinary top-level statements initialize state first. The generated program then registers all timer and signal handlers, runs start hats in workspace order, and enters the event loop. End hats run after the loop exits. Put shared state in top-level declarations or globals so handlers can access it. Timer callbacks and signal handlers run on the event-loop thread. Signals are queued in order and can also be sent from C++ worker threads with `blockcpp::send`. A loop with no enabled timers or pending messages exits. Use an enabled timer to keep it alive while waiting for external producers.

The timer rate is an expression in Hz from 0.001 to 10000. Missed ticks are skipped rather than replayed. The default timer is named `tick60`. Disable or enable a timer by name with Set timer enabled. Stop event loop ends dispatch and runs end hats.

Send signal accepts a C++ expression, such as `42`, `std::string("hello")`, `std::vector<int>{1, 2}`, or a copyable struct. The receiver names its `std::any` payload. Read signal value performs an exact typed cast and throws on a mismatch. If payload has type safely checks the type and exposes a pointer in its body. String literals have pointer type, so use `std::string` for an owned string.

Text & Data blocks cover line input, text append, list operations and file output. Control includes state switches and cases. Use structs, functions, globals, additional project files and CMake packages for larger applications. The raylib palettes provide window, button, keyboard text editing, 2D/3D drawing, camera and audio blocks. Audio blocks load, play, pause, resume, stop, and unload sounds or music; sound and music volume, pitch, and pan are adjustable, and music looping can be enabled or disabled. Install raylib with its CMake package available to build these projects. The graphics templates use raylib, while Vulkan remains available through the Vulkan blocks and SDK configuration.

Scratch operator reporters include arithmetic, comparisons, boolean logic, random values, and text joining. Declarative JSON add-ons can contribute C++ blocks; see [`addons/README.md`](addons/README.md) for the manifest format. The graphics templates use raylib, while Vulkan remains available through the Vulkan blocks and SDK configuration.

## Templates and assets

Templates includes a timer/signal demo, a raylib graphics UI, a basic text editor, a 3D scene, and the Vulkan GPU probe. The text editor demonstrates append/backspace input and saving to `notes.txt`. It is a starting point and does not yet implement cursor navigation, selection, or undo.

Project → Manage assets imports images, audio, fonts, models, SVGs, and data into the project. Project → Vector editor opens a basic Tk canvas for drawing and moving rectangles, ellipses, lines, and freehand strokes, then opening or saving SVG files. SVG import supports those primitive shapes and groups; path elements and transforms are reported as unsupported. This preview and editor are not Vulkan rendering yet. Visual C++ workspace generation writes separate translation units, adds `#pragma once` to generated headers, and builds only `.cpp` files. Header includes are inferred from referenced declared types and same-name implementation/header pairs; circular header dependencies are warned about during export and build. Existing hand-written project files remain supported. Raylib audio load blocks resolve imported asset paths automatically when run in the IDE. Other C++ code can use the `BLOCKCPP_ASSET_DIR` environment variable. The IDE also sets `BLOCKCPP_SHADER_DIR` for compiled Vulkan shaders. When running an exported project, set these variables as needed. Programs run with the saved project folder as their working directory, or the workspace folder for an unsaved project. Files written by programs persist there.

Additional templates include a tone keyboard and a task scheduler simulation. The scheduler demonstrates state transitions, timed dispatch and typed messages. The tone keyboard generates short sounds directly in memory and plays them with the C, D, E and F keys.

## Branding

The supplied `CScratch.png` is used as the desktop window and header icon. Keep it alongside `cscratch.py` and `blockcpp.py` when distributing the editor. Existing BlockCpp project files remain compatible.
