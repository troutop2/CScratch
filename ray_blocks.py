"""Optional raylib blocks. Fields contain C++ expressions."""
RAY_BLOCKS = {
    "window_open": ("Open window", "Window & UI", {"width": "800", "height": "600", "title": '"BlockCpp"'}, "InitWindow({width}, {height}, {title});"),
    "window_close": ("Close window", "Window & UI", {}, "CloseWindow();"),
    "begin_frame": ("Begin frame", "2D / 3D", {}, "BeginDrawing();"),
    "end_frame": ("End frame", "2D / 3D", {}, "EndDrawing();"),
    "clear": ("Clear screen", "2D / 3D", {"color": "RAYWHITE"}, "ClearBackground({color});"),
    "draw_text": ("Draw text", "Window & UI", {"text": '"Hello"', "x": "20", "y": "20", "size": "20", "color": "DARKGRAY"}, "DrawText({text}, {x}, {y}, {size}, {color});"),
    "rectangle": ("Draw rectangle", "2D / 3D", {"x": "20", "y": "20", "width": "120", "height": "40", "color": "BLUE"}, "DrawRectangle({x}, {y}, {width}, {height}, {color});"),
    "camera": ("Begin 3D camera", "2D / 3D", {"camera": "camera"}, "BeginMode3D({camera});"),
    "camera_end": ("End 3D camera", "2D / 3D", {}, "EndMode3D();"),
    "cube": ("Draw cube", "2D / 3D", {"position": "Vector3{0, 0, 0}", "width": "1", "height": "1", "depth": "1", "color": "RED"}, "DrawCube({position}, {width}, {height}, {depth}, {color});"),
    "audio_open": ("Initialize audio", "Audio", {}, "InitAudioDevice();"),
    "audio_close": ("Close audio", "Audio", {}, "CloseAudioDevice();"),
    "music_load": ("Load music", "Audio", {"name": "music", "path": '"music.ogg"'}, "Music {name} = LoadMusicStream(blockcppAsset({path}).c_str());"),
    "music_play": ("Play music", "Audio", {"name": "music"}, "PlayMusicStream({name});"),
    "music_update": ("Update music", "Audio", {"name": "music"}, "UpdateMusicStream({name});"),
    "music_unload": ("Unload music", "Audio", {"name": "music"}, "UnloadMusicStream({name});"),
    "music_stop": ("Stop music", "Audio", {"name": "music"}, "StopMusicStream({name});"),
    "sound_load": ("Load sound", "Audio", {"name": "sound", "path": '"click.wav"'}, "Sound {name} = LoadSound(blockcppAsset({path}).c_str());"),
    "sound_play": ("Play sound", "Audio", {"name": "sound"}, "PlaySound({name});"),
    "sound_unload": ("Unload sound", "Audio", {"name": "sound"}, "UnloadSound({name});"),
    "volume": ("Set music volume", "Audio", {"name": "music", "volume": "0.5f"}, "SetMusicVolume({name}, {volume});"),
    "music_pitch": ("Set music pitch", "Audio", {"name": "music", "pitch": "1.0f"}, "SetMusicPitch({name}, {pitch});"),
    "music_pan": ("Set music pan", "Audio", {"name": "music", "pan": "0.5f"}, "SetMusicPan({name}, {pan});"),
    "music_loop": ("Set music looping", "Audio", {"name": "music", "looping": "true"}, "SetMusicLooping({name}, {looping});"),
    "text_edit": ("Edit text from keyboard", "Window & UI", {"name": "text", "multiline": "true"}, "blockcppEditText({name}, {multiline});"),
    "camera_update": ("Update camera", "2D / 3D", {"camera": "camera", "mode": "CAMERA_ORBITAL"}, "UpdateCamera(&{camera}, {mode});"),
    "music_pause": ("Pause music", "Audio", {"name": "music"}, "PauseMusicStream({name});"),
    "music_resume": ("Resume music", "Audio", {"name": "music"}, "ResumeMusicStream({name});"),
    "sound_stop": ("Stop sound", "Audio", {"name": "sound"}, "StopSound({name});"),
    "sound_pause": ("Pause sound", "Audio", {"name": "sound"}, "PauseSound({name});"),
    "sound_resume": ("Resume sound", "Audio", {"name": "sound"}, "ResumeSound({name});"),
    "sound_volume": ("Set sound volume", "Audio", {"name": "sound", "volume": "1.0f"}, "SetSoundVolume({name}, {volume});"),
    "sound_pitch": ("Set sound pitch", "Audio", {"name": "sound", "pitch": "1.0f"}, "SetSoundPitch({name}, {pitch});"),
    "sound_pan": ("Set sound pan", "Audio", {"name": "sound", "pan": "0.5f"}, "SetSoundPan({name}, {pan});"),
    "tone": ("Generate tone", "Audio", {"name": "tone", "frequency": "440.0f", "seconds": "0.25f"}, "Sound {name} = blockcppTone({frequency}, {seconds});"),
}
BUTTON_FIELDS = {"bounds": "Rectangle{20, 80, 140, 40}", "text": '"Click"', "size": "20"}
ASSET_HELPER = r"""
#include <cstdlib>
#include <filesystem>
inline std::string blockcppAsset(const std::string& path) {
    const char* root = std::getenv("BLOCKCPP_ASSET_DIR");
    return root ? (std::filesystem::path(root) / path).string() : path;
}
"""
TONE_HELPER = r"""
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>
inline Sound blockcppTone(float frequency, float seconds) {
    constexpr unsigned int sampleRate = 44100;
    seconds = std::isfinite(seconds) ? std::clamp(seconds, 0.01f, 10.0f) : 0.25f;
    frequency = std::isfinite(frequency) ? std::clamp(frequency, 20.0f, 20000.0f) : 440.0f;
    unsigned int frames = static_cast<unsigned int>(seconds * sampleRate);
    std::vector<std::int16_t> samples(frames);
    for (unsigned int i = 0; i < frames; ++i) {
        float t = static_cast<float>(i) / sampleRate;
        float fade = std::min({1.0f, t * 100.0f, (seconds - t) * 100.0f});
        samples[i] = static_cast<std::int16_t>(12000 * fade * std::sin(6.283185307f * frequency * t));
    }
    Wave wave{};
    wave.frameCount = frames;
    wave.sampleRate = sampleRate;
    wave.sampleSize = 16;
    wave.channels = 1;
    wave.data = samples.data();
    return LoadSoundFromWave(wave);
}
"""
BUTTON_HELPER = r"""
inline bool blockcppButton(Rectangle bounds, const char* text, int size) {
    bool hover = CheckCollisionPointRec(GetMousePosition(), bounds);
    DrawRectangleRec(bounds, hover ? SKYBLUE : LIGHTGRAY);
    DrawText(text, (int)bounds.x + 8, (int)bounds.y + 8, size, DARKGRAY);
    return hover && IsMouseButtonPressed(MOUSE_BUTTON_LEFT);
}
"""
TEXT_HELPER = r"""
inline void blockcppEditText(std::string& text, bool multiline) {
    int key;
    while ((key = GetCharPressed()) != 0) {
        if (key >= 32 && key <= 0x10ffff) {
            int bytes = 0;
            const char* encoded = CodepointToUTF8(key, &bytes);
            text.append(encoded, bytes);
        }
    }
    if (IsKeyPressed(KEY_BACKSPACE) && !text.empty()) {
        std::size_t i = text.size() - 1;
        while (i > 0 && (static_cast<unsigned char>(text[i]) & 0xc0) == 0x80) --i;
        text.erase(i);
    }
    if (multiline && IsKeyPressed(KEY_ENTER)) text += '\n';
}
"""
