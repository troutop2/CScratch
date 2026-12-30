"""Scratch-style stage, pen and blocks for CScratch. Call install(main_module)."""
from sensing_blocks import decode

RUNTIME = r'''
#include <rlgl.h>
#include <cmath>
#include <cctype>
#include <cstdlib>
#include <map>
#include <vector>
#include <sstream>
#include <type_traits>
namespace sc {
const float W = 960, H = 720, S = 3;   // window size; pen pixels per stage unit
inline double x = 0, y = 0, dir = 90, size = 100, ghost = 0;
inline double hue = 200.0 / 3, sat = 100, bri = 100, alpha = 0, width = 1;
inline bool down = false, visible = true, turbo = false, ready = false, thinking = false;
inline int style = 0;
inline double start = 0, drawn = 0;
inline std::string bubble, answer, prompt, typed;
inline std::map<std::string, std::string> monitors;
inline RenderTexture2D pen, stroke;
inline Texture2D costume;
inline Color backdrop = WHITE;
inline Texture2D backdropImage{};
inline std::vector<Texture2D> costumes;
inline int costumeNumber = 1;
inline double volume = 100;
inline std::map<std::string, Sound> sounds;

template <class T> std::string str(const T& v) { std::ostringstream o; o << v; return o.str(); }
template <class A, class B> std::string join(const A& a, const B& b) { return str(a) + str(b); }
inline double clamp(double v, double lo, double hi) { return v < lo ? lo : v > hi ? hi : v; }

inline void init() {
    if (ready) return;
    ready = true;
    SetConfigFlags(FLAG_MSAA_4X_HINT);
    if (!IsWindowReady()) InitWindow((int)W, (int)H, "CScratch stage");
    SetExitKey(KEY_NULL);
    SetTargetFPS(60);
    pen = LoadRenderTexture(480 * 3, 360 * 3);
    stroke = LoadRenderTexture(480 * 3, 360 * 3);
    SetTextureFilter(pen.texture, TEXTURE_FILTER_BILINEAR);
    BeginTextureMode(pen); ClearBackground(BLANK); EndTextureMode();
    Image im = GenImageColor(96, 96, BLANK);
    ImageDrawCircle(&im, 48, 48, 40, Color{255, 171, 25, 255});
    ImageDrawCircle(&im, 62, 34, 10, WHITE);
    ImageDrawCircle(&im, 62, 62, 10, WHITE);
    ImageDrawCircle(&im, 65, 34, 4, BLACK);
    ImageDrawCircle(&im, 65, 62, 4, BLACK);
    ImageDrawCircle(&im, 86, 48, 8, Color{220, 80, 40, 255});
    costume = LoadTextureFromImage(im);
    UnloadImage(im);
    SetTextureFilter(costume, TEXTURE_FILTER_BILINEAR);
    costumes.push_back(costume);
    start = GetTime();
}

inline void sprite(float scale) {
    double sx = scale == S ? S : W / 480.0, sy = scale == S ? S : H / 360.0;
    double px = size / 100 * 0.5;   // 96px image = 48 stage units
    float w = (float)(costume.width * px * sx), h = (float)(costume.height * px * sy);
    float flip = (style == 1 && dir < 0) ? -1.0f : 1.0f;
    DrawTexturePro(costume, {0, 0, (float)costume.width * flip, (float)costume.height},
        {(float)((x + 240) * sx), (float)((180 - y) * sy), w, h}, {w / 2, h / 2},
        style == 0 ? (float)(dir - 90) : 0.0f, Fade(WHITE, (float)(1 - ghost / 100)));
}

// Draw onto the pen layer, keeping its colors premultiplied.
template <class F> void onPen(F draw) {
    BeginTextureMode(pen);
    rlSetBlendFactorsSeparate(RL_SRC_ALPHA, RL_ONE_MINUS_SRC_ALPHA, RL_ONE,
                              RL_ONE_MINUS_SRC_ALPHA, RL_FUNC_ADD, RL_FUNC_ADD);
    BeginBlendMode(BLEND_CUSTOM_SEPARATE);
    draw();
    EndBlendMode();
    EndTextureMode();
}

inline void line(double ax, double ay, double bx, double by) {
    init();
    Color c = ColorFromHSV((float)(hue * 3.6), (float)(sat / 100), (float)(bri / 100));
    float a = (float)(1 - alpha / 100), t = (float)(width * S);
    Vector2 p{(float)((ax + 240) * S), (float)((180 - ay) * S)};
    Vector2 q{(float)((bx + 240) * S), (float)((180 - by) * S)};
    auto shape = [&]() { DrawLineEx(p, q, t, c); DrawCircleV(p, t / 2, c); DrawCircleV(q, t / 2, c); };
    if (a >= 1) { onPen(shape); return; }
    // Translucent: draw solid first so the round caps do not double up.
    BeginTextureMode(stroke); ClearBackground(BLANK); shape(); EndTextureMode();
    onPen([&]() {
        DrawTextureRec(stroke.texture, {0, 0, 480 * S, -360 * S}, {0, 0}, Fade(WHITE, a));
    });
}

inline void frame() {
    init();
    if (WindowShouldClose()) { CloseWindow(); std::exit(0); }
    BeginDrawing();
    ClearBackground(backdrop);
    if (backdropImage.id)
        DrawTexturePro(backdropImage, {0, 0, (float)backdropImage.width, (float)backdropImage.height},
                       {0, 0, W, H}, {0, 0}, 0, WHITE);
    BeginBlendMode(BLEND_ALPHA_PREMULTIPLY);
    DrawTexturePro(pen.texture, {0, 0, 480 * S, -360 * S}, {0, 0, W, H}, {0, 0}, 0, WHITE);
    EndBlendMode();
    if (visible) sprite(2);
    if (visible && !bubble.empty()) {
        int tw = MeasureText(bubble.c_str(), 24) + 28;
        float bx = (float)clamp((x + 240) * W / 480 + 30, 4, W - tw - 4);
        float by = (float)clamp((180 - y) * H / 360 - 100, 4, H - 50);
        DrawRectangleRounded({bx, by, (float)tw, 44}, thinking ? 1.0f : 0.35f, 8, Color{235, 238, 245, 255});
        DrawText(bubble.c_str(), (int)bx + 14, (int)by + 10, 24, DARKGRAY);
    }
    int row = 8;
    for (auto& m : monitors) {
        std::string s = m.first + "  " + m.second;
        DrawRectangle(8, row, MeasureText(s.c_str(), 20) + 16, 28, Color{255, 140, 26, 230});
        DrawText(s.c_str(), 16, row + 4, 20, WHITE);
        row += 34;
    }
    if (!prompt.empty()) {
        DrawRectangle(20, (int)H - 90, (int)W - 40, 70, Color{235, 238, 245, 255});
        DrawText(prompt.c_str(), 34, (int)H - 82, 20, DARKGRAY);
        DrawText((typed + "_").c_str(), 34, (int)H - 52, 24, BLACK);
    }
    EndDrawing();
    drawn = GetTime();
}

inline void step() { init(); if (!turbo || GetTime() - drawn > 1.0 / 30) frame(); }
inline void wait(double seconds) { init(); double end = GetTime() + seconds; do frame(); while (GetTime() < end); }
inline void finish() { if (!ready) return; while (true) frame(); }
inline void quit() { if (ready) CloseWindow(); std::exit(0); }

inline void go(double nx, double ny) { init(); if (down) line(x, y, nx, ny); x = nx; y = ny; }
inline void point(double d) { dir = std::remainder(d, 360.0); }
inline void move(double n) { go(x + n * std::sin(dir * DEG2RAD), y + n * std::cos(dir * DEG2RAD)); }
inline double mouseX() { init(); return GetMouseX() * 480.0 / W - 240; }
inline double mouseY() { init(); return 180 - GetMouseY() * 360.0 / H; }
inline bool mouseDown() { init(); return IsMouseButtonDown(MOUSE_BUTTON_LEFT); }
inline bool keyDown(int k) { init(); return IsKeyDown(k); }
inline bool keyDown(const std::string& name) {
    init();
    if (name.size() == 1) {
        unsigned char key = static_cast<unsigned char>(name[0]);
        if (key >= 'a' && key <= 'z') key = static_cast<unsigned char>(std::toupper(key));
        return ((key >= 'A' && key <= 'Z') || (key >= '0' && key <= '9'))
            && IsKeyDown(key);
    }
    static const std::map<std::string, int> keys = {
        {"space", KEY_SPACE}, {"enter", KEY_ENTER}, {"escape", KEY_ESCAPE},
        {"left arrow", KEY_LEFT}, {"right arrow", KEY_RIGHT},
        {"up arrow", KEY_UP}, {"down arrow", KEY_DOWN},
        {"backspace", KEY_BACKSPACE}, {"tab", KEY_TAB},
    };
    auto key = keys.find(name);
    return key != keys.end() && IsKeyDown(key->second);
}
inline double timer() { init(); return GetTime() - start; }
inline void resetTimer() { init(); start = GetTime(); }
inline double distanceToMouse() { return std::hypot(mouseX() - x, mouseY() - y); }
inline void pointToMouse() { point(std::atan2(mouseX() - x, mouseY() - y) * RAD2DEG); }
inline void glide(double secs, double tx, double ty) {
    init();
    double ax = x, ay = y, t0 = GetTime(), p;
    do {
        p = secs > 0 ? clamp((GetTime() - t0) / secs, 0, 1) : 1;
        go(ax + (tx - ax) * p, ay + (ty - ay) * p);
        frame();
    } while (p < 1);
}
inline double radius() { return 24 * size / 100; }
inline bool touchingEdge() { return std::fabs(x) >= 240 - radius() || std::fabs(y) >= 180 - radius(); }
inline void bounce() {
    if (!touchingEdge()) return;
    double dx = std::sin(dir * DEG2RAD), dy = std::cos(dir * DEG2RAD), r = radius();
    if (std::fabs(x) >= 240 - r) dx = x > 0 ? -std::fabs(dx) : std::fabs(dx);
    if (std::fabs(y) >= 180 - r) dy = y > 0 ? -std::fabs(dy) : std::fabs(dy);
    point(std::atan2(dx, dy) * RAD2DEG);
    go(clamp(x, r - 240, 240 - r), clamp(y, r - 180, 180 - r));
}
template <class A, class B> auto random(A a, B b) {
    init();
    if constexpr (std::is_integral_v<A> && std::is_integral_v<B>)
        return GetRandomValue((int)a, (int)b);
    else
        return a + (b - a) * (GetRandomValue(0, 1000000) / 1000000.0);
}

inline void penDown() { init(); down = true; line(x, y, x, y); }
inline void eraseAll() { init(); BeginTextureMode(pen); ClearBackground(BLANK); EndTextureMode(); }
inline void stamp() { init(); onPen([]() { sprite(S); }); }
inline void penSize(double v) { width = clamp(v, 1, 1200); }
// p: 0 color (wraps), 1 saturation, 2 brightness, 3 transparency
inline void penParam(int p, double v, bool change) {
    double* slot[] = {&hue, &sat, &bri, &alpha};
    double n = change ? *slot[p] + v : v;
    *slot[p] = p == 0 ? std::fmod(std::fmod(n, 100) + 100, 100) : clamp(n, 0, 100);
}
inline void penHex(const std::string& s) {
    unsigned long n = std::strtoul(s.c_str() + (s.empty() || s[0] != '#' ? 0 : 1), nullptr, 16);
    Vector3 h = ColorToHSV(Color{(unsigned char)(n >> 16), (unsigned char)(n >> 8), (unsigned char)n, 255});
    hue = h.x / 3.6; sat = h.y * 100; bri = h.z * 100; alpha = 0;
}

template <class T> void say(const T& v, bool think = false) { init(); bubble = str(v); thinking = think; }
inline void loadCostume(const std::string& path) {
    init();
    const char* root = std::getenv("BLOCKCPP_ASSET_DIR");
    std::string full = root ? std::string(root) + "/" + path : path;
    Texture2D t = LoadTexture(full.c_str());
    if (t.id) { SetTextureFilter(t, TEXTURE_FILTER_BILINEAR); costumes.push_back(t); costume = t; costumeNumber = (int)costumes.size(); }
}
inline void ask(const std::string& question) {
    init();
    prompt = question; typed.clear();
    while (GetCharPressed()) {}
    do {
        frame();
        for (int c = GetCharPressed(); c; c = GetCharPressed())
            if (c >= 32 && c < 127) typed += (char)c;
        if (IsKeyPressed(KEY_BACKSPACE) && !typed.empty()) typed.pop_back();
    } while (!IsKeyPressed(KEY_ENTER));
    answer = typed; prompt.clear();
}
inline std::string asset(const std::string& path) {
    const char* root = std::getenv("BLOCKCPP_ASSET_DIR");
    return root ? std::string(root) + "/" + path : path;
}
inline bool keyPressed(int k) { init(); return IsKeyPressed(k); }
inline bool clicked() {
    init();
    return visible && IsMouseButtonPressed(MOUSE_BUTTON_LEFT)
        && std::hypot(mouseX() - x, mouseY() - y) <= radius();
}
inline void setBackdrop(const std::string& path) {
    init();
    Texture2D t = LoadTexture(asset(path).c_str());
    if (!t.id) return;
    if (backdropImage.id) UnloadTexture(backdropImage);
    backdropImage = t;
}
inline void backdropHex(const std::string& s) {
    init();
    unsigned long n = std::strtoul(s.c_str() + (!s.empty() && s[0] == '#'), nullptr, 16);
    backdrop = Color{(unsigned char)(n >> 16), (unsigned char)(n >> 8), (unsigned char)n, 255};
    if (backdropImage.id) UnloadTexture(backdropImage);
    backdropImage = Texture2D{};
}
inline void setCostume(int n) {
    init();
    int count = (int)costumes.size();
    costumeNumber = ((n - 1) % count + count) % count + 1;
    costume = costumes[costumeNumber - 1];
}
inline void audio() { init(); if (!IsAudioDeviceReady()) InitAudioDevice(); }
inline void setVolume(double v) {
    audio(); volume = clamp(v, 0, 100);
    SetMasterVolume((float)(volume / 100));
}
inline void play(const std::string& key, bool untilDone) {
    Sound& snd = sounds[key];
    if (!snd.frameCount) return;
    PlaySound(snd);
    while (untilDone && IsSoundPlaying(snd)) frame();
}
inline void playFile(const std::string& path, bool untilDone) {
    audio();
    if (!sounds.count(path)) sounds[path] = LoadSound(asset(path).c_str());
    play(path, untilDone);
}
inline void note(double midi, double secs) {
    audio();
    secs = clamp(secs, 0, 30);
    std::string key = "note " + str(midi) + " " + str(secs);
    if (!sounds.count(key) && secs > 0) {
        const int rate = 22050;
        std::vector<short> data((size_t)(secs * rate) + 1);
        double f = 440 * std::pow(2.0, (midi - 69) / 12);
        for (size_t i = 0; i < data.size(); ++i) {
            double fade = clamp((data.size() - i) / 500.0, 0, 1) * clamp(i / 200.0, 0, 1);
            data[i] = (short)(9000 * fade * std::sin(2 * PI * f * i / rate));
        }
        Wave w{(unsigned)data.size(), (unsigned)rate, 16, 1, data.data()};
        sounds[key] = LoadSoundFromWave(w);
    }
    play(key, true);
}
inline void stopSounds() { for (auto& s : sounds) StopSound(s.second); }
}
'''

# kind: (title, category, default fields, C++ template)
BLOCKS = {}
def add(category, kind, title, code, **fields):
    BLOCKS["sc_" + kind] = (title, category, fields, code)

M, L, P, C, N = "Motion", "Looks", "Pen", "Control", "Sensing"
add(M, "move", "Move steps", "sc::move({steps});", steps="10")
add(M, "right", "Turn right", "sc::point(sc::dir + {degrees});", degrees="15")
add(M, "left", "Turn left", "sc::point(sc::dir - {degrees});", degrees="15")
add(M, "goto", "Go to x, y", "sc::go({x}, {y});", x="0", y="0")
add(M, "gotomouse", "Go to mouse", "sc::go(sc::mouseX(), sc::mouseY());")
add(M, "glide", "Glide secs, x, y", "sc::glide({secs}, {x}, {y});", secs="1", x="0", y="0")
add(M, "point", "Point in direction", "sc::point({direction});", direction="90")
add(M, "pointmouse", "Point towards mouse", "sc::pointToMouse();")
add(M, "changex", "Change x by", "sc::go(sc::x + {dx}, sc::y);", dx="10")
add(M, "changey", "Change y by", "sc::go(sc::x, sc::y + {dy});", dy="10")
add(M, "setx", "Set x to", "sc::go({x}, sc::y);", x="0")
add(M, "sety", "Set y to", "sc::go(sc::x, {y});", y="0")
add(M, "bounce", "If on edge, bounce", "sc::bounce();")
add(M, "style", "Rotation style", "sc::init(); sc::style = {style};", style="1")
add(L, "say", "Say", "sc::say({text});", text='"Hello!"')
add(L, "sayfor", "Say for secs", "sc::say({text}); sc::wait({secs}); sc::say(\"\");", text='"Hello!"', secs="2")
add(L, "think", "Think", "sc::say({text}, true);", text='"Hmm..."')
add(L, "show", "Show sprite", "sc::init(); sc::visible = true;")
add(L, "hide", "Hide sprite", "sc::init(); sc::visible = false;")
add(L, "size", "Set size %", "sc::init(); sc::size = sc::clamp({size}, 5, 500);", size="100")
add(L, "changesize", "Change size by", "sc::init(); sc::size = sc::clamp(sc::size + {amount}, 5, 500);", amount="10")
add(L, "ghost", "Set ghost effect", "sc::init(); sc::ghost = sc::clamp({value}, 0, 100);", value="50")
add(L, "costume", "Load costume image", "sc::loadCostume({path});", path='"cat.png"')
add(P, "erase", "Erase all", "sc::eraseAll();")
add(P, "stamp", "Stamp", "sc::stamp();")
add(P, "down", "Pen down", "sc::penDown();")
add(P, "up", "Pen up", "sc::init(); sc::down = false;")
add(P, "color", "Set pen color", "sc::penHex({hex});", hex='"#4c4cff"')
add(P, "setparam", "Set pen effect", "sc::penParam({param}, {value}, false);", param="0", value="50")
add(P, "changeparam", "Change pen effect", "sc::penParam({param}, {amount}, true);", param="0", amount="10")
add(P, "width", "Set pen size", "sc::penSize({size});", size="1")
add(P, "changewidth", "Change pen size by", "sc::penSize(sc::width + {amount});", amount="1")
add(C, "wait", "Wait seconds", "sc::wait({secs});", secs="1")
add(C, "waituntil", "Wait until", "while (!({condition})) sc::frame();", condition="sc::mouseDown()")
add(C, "turbo", "Set turbo mode", "sc::turbo = {on};", on="true")
add(C, "stopall", "Stop all", "sc::quit();")
add(N, "ask", "Ask and wait", "sc::ask({question});", question='"Name?"')
add(N, "resettimer", "Reset timer", "sc::resetTimer();")
add(N, "watch", "Show variable", "sc::init(); sc::monitors[{name}] = sc::str({value});", name='"score"', value="score")
add(N, "unwatch", "Hide variable", "sc::monitors.erase({name});", name='"score"')

S, V = "Audio", "Variables"
add(L, "nextcostume", "Next costume", "sc::setCostume(sc::costumeNumber + 1);")
add(L, "setcostume", "Switch costume", "sc::setCostume({number});", number="1")
add(L, "backdrop", "Backdrop color", "sc::backdropHex({hex});", hex='"#ffffff"')
add(L, "backdropimage", "Backdrop image", "sc::setBackdrop({path});", path='"stage.png"')
add(L, "cleareffects", "Clear effects", "sc::init(); sc::ghost = 0;")
add(L, "changeghost", "Change ghost", "sc::init(); sc::ghost = sc::clamp(sc::ghost + {amount}, 0, 100);", amount="10")
add(S, "note", "Play note", "sc::note({note}, {secs});", note="60", secs="0.5")
add(S, "play", "Start sound", "sc::playFile({path}, false);", path='"pop.wav"')
add(S, "playwait", "Play until done", "sc::playFile({path}, true);", path='"pop.wav"')
add(S, "stopsounds", "Stop all sounds", "sc::stopSounds();")
add(S, "volume", "Set volume %", "sc::setVolume({value});", value="100")
add(S, "changevolume", "Change volume", "sc::setVolume(sc::volume + {amount});", amount="-10")
add(V, "changeby", "Change variable", "{name} += {amount};", name="count", amount="1")
add(V, "listclear", "Delete all of list", "{list}.clear();", list="items")
add(V, "listinsert", "Insert in list", "if ({index} >= 0 && (size_t)({index}) <= {list}.size()) {list}.insert({list}.begin() + ({index}), {value});", list="items", index="0", value="1")
add(V, "listreplace", "Replace list item", "if ({index} >= 0 && (size_t)({index}) < {list}.size()) {list}[{index}] = {value};", list="items", index="0", value="1")

# C-shaped blocks: kind: (title, fields, C++ loop header)
LOOPS = {
    "sc_forever": ("Forever", {}, "while (true)"),
    "sc_repeat": ("Repeat", {"times": "10"}, "for (int sc_i = 0, sc_end = {times}; sc_i < sc_end; ++sc_i)"),
    "sc_ifkey": ("If key pressed", {"key": "KEY_SPACE"}, "if (sc::keyPressed({key}))"),
    "sc_ifclick": ("If sprite clicked", {}, "if (sc::clicked())"),
    "sc_until": ("Repeat until", {"condition": "sc::touchingEdge()"}, "while (!({condition}))"),
}
COLORS = {M: "#4c7df0", L: "#8b5cf6", P: "#0f9d75", N: "#2a9fc4"}
OLD_BLUE, HEADER = "#147bc1", "#147bc1"

def install(app):
    app.COLORS.update(COLORS)
    app.RAY_BLOCKS.update(BLOCKS)
    for kind, (title, category, fields, _) in BLOCKS.items():
        app.SPECS[kind] = (title, category, fields, False)
    for kind, (title, fields, _) in LOOPS.items():
        app.SPECS[kind] = (title, "Control", fields, True)

    old_emit, old_ray, old_generate = app.emit, app.uses_raylib, app.generate
    old_translation_unit, old_label = app.generate_translation_unit, app.label
    old_generate_workspaces = getattr(app, "generate_workspaces", None)

    def emit(nodes, depth=1):
        lines, pad = [], "    " * depth
        for b in nodes:
            if b["kind"] not in LOOPS:
                if b["kind"] == "forever" and uses_frame_runtime([b]):
                    import hashlib
                    name = "scratch_forever_" + hashlib.sha256(repr(b).encode()).hexdigest()[:12]
                    lines.append(pad + "blockcpp::timer(" + app.cpp_string(name)
                                 + ", 60, [=]() mutable {")
                    lines.extend(emit(b["body"], depth + 1))
                    tick = "sc::step();" if is_scratch([b]) else "csframe::present();"
                    lines.append(pad + "    " + tick)
                    lines.append(pad + "});")
                    continue
                generated = old_emit([b], depth)
                if (b["kind"] in ("forever", "while", "for", "range")
                        and is_scratch([b]) and generated):
                    lines.extend(generated[:-1])
                    lines.append(pad + "    sc::step();")
                    lines.append(generated[-1])
                else:
                    lines += generated
                continue
            if b["kind"] == "sc_forever":
                import hashlib
                name = "scratch_forever_" + hashlib.sha256(repr(b).encode()).hexdigest()[:12]
                lines.append(pad + "blockcpp::timer(" + app.cpp_string(name)
                             + ", 60, [=]() mutable {")
                lines.extend(emit(b["body"], depth + 1))
                tick = "sc::step();" if is_scratch(b["body"]) else "csframe::present();"
                lines.append(pad + "    " + tick)
                lines.append(pad + "});")
                continue
            head = LOOPS[b["kind"]][2].format_map(b["fields"])
            lines.append(pad + head + " {")
            lines += emit(b["body"], depth + 1)
            if b["kind"] not in ("sc_ifkey", "sc_ifclick"):
                lines.append(pad + "    sc::step();")
            lines.append(pad + "}")
        return lines

    def is_scratch(nodes):
        def needs_runtime(value):
            node = decode(value)
            if not node:
                return False
            return (node["kind"] in ("op_random", "op_join")
                    or any(needs_runtime(value) for value in node["fields"].values()))
        return any(b["kind"] in BLOCKS or b["kind"] in LOOPS
                   or any("sc::" in v or needs_runtime(v) for v in b["fields"].values())
                   or is_scratch(b.get("body", [])) or is_scratch(b.get("otherwise", []))
                   for b in nodes)

    def uses_frame_runtime(nodes):
        return is_scratch(nodes) or any(
            b["kind"] in ("scene_property", "scene_loop", "scene_wait_until")
            or uses_frame_runtime(b.get("body", []))
            or uses_frame_runtime(b.get("otherwise", []))
            for b in nodes)

    def generate(nodes, main_signature="int main()"):
        code = old_generate(nodes, main_signature)
        if not is_scratch(nodes):
            return code
        code = code.replace("csinput::key(", "sc::keyDown(")
        at = code.index("\n\n") + 2   # just after the #include lines
        code = code[:at] + RUNTIME + "\n" + code[at:]
        code = code.replace("    blockcpp::run();",
                            '    blockcpp::timer("sc_stage", 60, []() { sc::step(); });\n    blockcpp::run();')
        head, mark, tail = code.rpartition("    return 0;")
        return head + "    sc::finish();\n" + mark + tail

    def generate_translation_unit(nodes, main_signature="int main()", extra_includes=()):
        code = old_translation_unit(nodes, main_signature, extra_includes)
        if main_signature is not None or not is_scratch(nodes):
            return code
        code = code.replace("csinput::key(", "sc::keyDown(")
        lines = code.splitlines()
        index = 0
        while index < len(lines) and lines[index].startswith("#include "):
            index += 1
        lines[index:index] = [RUNTIME, ""]
        return "\n".join(lines)

    def generate_workspaces(workspaces, main_signature="int main()", scene_objects=None,
                            resolution=(960, 720)):
        main, generated, cycles = old_generate_workspaces(
            workspaces, main_signature, scene_objects, resolution)
        sprites = {obj.get("script"): obj for obj in scene_objects or []
                   if obj.get("kind") == "sprite" and obj.get("asset") and obj.get("script")}
        for filename, source in generated.items():
            blocks = workspaces.get(filename, {}).get("blocks", [])
            if is_scratch(blocks):
                source = source.replace("csinput::key(", "sc::keyDown(")
                sprite = sprites.get(filename)
                if sprite:
                    import hashlib
                    registrar = "cscratch_register_" + hashlib.sha256(
                        filename.encode()).hexdigest()[:16]
                    marker = "void " + registrar + "() {"
                    if marker in source:
                        source = source.replace(
                            marker, marker + "\n    sc::loadCostume("
                            + app.cpp_string(sprite["asset"]) + ");", 1)
                generated[filename] = source
        return main, generated, cycles

    def label(b):
        if b["kind"] not in BLOCKS and b["kind"] not in LOOPS:
            return old_label(b)
        values = ", ".join(b["fields"].values())
        return app.SPECS[b["kind"]][0] + ("  " + values if values else "")

    app.emit, app.generate, app.generate_translation_unit, app.label = (
        emit, generate, generate_translation_unit, label)
    if old_generate_workspaces is not None:
        app.generate_workspaces = generate_workspaces
    app.uses_raylib = lambda nodes: old_ray(nodes) or is_scratch(nodes)
    app.Editor.block_label = staticmethod(label)
    style_editor(app)
    fix_editor(app)

def templates(app):
    def block(kind, *body, **fields):
        b = app.configured("sc_" + kind if "sc_" + kind in app.SPECS else kind, **fields)
        if body:
            b["body"] = list(body)
        return b
    spiro = block("started",
        block("turbo"), block("hide"), block("width", size="2"), block("down"),
        block("repeat",
            block("repeat", block("move", steps="7"), block("right", degrees="10"), times="36"),
            block("right", degrees="15"), block("changeparam", amount="4"), times="24"))
    paint = block("started",
        block("width", size="8"),
        block("forever",
            block("gotomouse"),
            block("else", condition="sc::mouseDown()"),
            block("if", block("erase"), condition="sc::keyDown(KEY_SPACE)"),
            block("changeparam", amount="0.3")))
    paint["body"][1]["body"][1].update(body=[block("down")], otherwise=[block("up")])
    return {"Pen spirograph": [spiro], "Mouse paint (Space clears)": [paint]}

def style_editor(app):
    old_build = app.Editor.build_ui

    def walk(widget):
        yield widget
        for child in widget.winfo_children():
            yield from walk(child)

    def build_ui(self):
        from tkinter import ttk
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background="#f1f0f8", foreground="#282440")
        style.configure("TButton", padding=(10, 5), relief="flat", background="#e2dff3")
        style.map("TButton", background=[("active", "#cfc9ee")])
        style.configure("TNotebook.Tab", padding=(12, 5))
        self.configure(bg="#f1f0f8")
        old_build(self)
        for w in walk(self):
            keys = w.keys()
            for option in ("bg", "activebackground"):
                if option in keys and str(w.cget(option)) in (OLD_BLUE, "#1067a5"):
                    w.configure(**{option: HEADER if str(w.cget(option)) == OLD_BLUE else "#3a3080"})
            if w.winfo_class() == "Menubutton" and str(w.cget("text")).startswith("Templates"):
                menu = w.nametowidget(w.cget("menu"))
                menu.add_separator()
                for name, nodes in templates(app).items():
                    menu.add_command(label=name, command=lambda n=nodes: self.load_template(
                        app.json.loads(app.json.dumps(n))))

    app.Editor.build_ui = build_ui

def fix_editor(app):
    import os, signal
    old_parts = app.Editor.block_parts

    def block_parts(self, b):
        kind, f = b["kind"], b["fields"]
        if kind in BLOCKS or kind in LOOPS:
            parts = [app.SPECS[kind][0].lower()]
            for key, value in f.items():
                if len(f) > 1:
                    parts.append(key)
                parts.append((str(value), key))
            return parts
        return [(str(f[p[0]]), p[0]) if isinstance(p, tuple) and len(p) == 1 else p
                for p in old_parts(self, b)]

    def stop(self):
        self.cancel.set()
        p = self.proc
        if p and p.poll() is None:
            try:
                if os.name != "nt" and os.getpgid(p.pid) == p.pid:
                    os.killpg(p.pid, signal.SIGTERM)
                else:
                    p.terminate()
            except OSError:
                pass

    app.Editor.block_parts = block_parts
    app.Editor.stop = stop
