"""Visual blocks and generated C++ API for the CScratch Vulkan preview."""
SCENE_BLOCKS = {
    "scene_clear": ("Clear scene", {"color": '"#202b40"'}, "csframe::clear({color});"),
    "scene_rect": ("Draw 2D rectangle", {"x":"0","y":"0","width":"80","height":"80","color":'"#56a5f5"'},
                   "csframe::rect({x}, {y}, {width}, {height}, {color});"),
    "scene_ellipse": ("Draw 2D ellipse", {"x":"0","y":"0","width":"80","height":"80","color":'"#56a5f5"'},
                      "csframe::ellipse({x}, {y}, {width}, {height}, {color});"),
    "scene_sprite": ("Draw sprite", {"asset":'"sprite.png"',"x":"0","y":"0","width":"80","height":"80"},
                     "csframe::sprite({asset}, {x}, {y}, {width}, {height});"),
    "scene_cube": ("Draw 3D cube", {"x":"0","y":"0","z":"0","scale":"1","rotation":"0","color":'"#56a5f5"'},
                   "csframe::cube({x}, {y}, {z}, {scale}, {rotation}, {color});"),
    "scene_mesh": ("Draw 3D mesh", {"asset":'"model.obj"',"x":"0","y":"0","z":"0","scale":"1","rotation":"0"},
                   "csframe::mesh({asset}, {x}, {y}, {z}, {scale}, {rotation});"),
    "scene_present": ("Present Vulkan frame", {}, "csframe::present();"),
    "scene_position": ("Set object position", {"name":'"Sprite"',"x":"0","y":"0","z":"0"},
                       "csframe::position({name}, {x}, {y}, {z});"),
    "scene_visible": ("Set object visibility", {"name":'"Sprite"',"visible":"true"},
                     "csframe::visible({name}, {visible});"),
}

SCENE_RUNTIME = r"""
#include <cstdlib>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <map>
#include <sstream>
#include <string>
#include <vector>

namespace csframe {
inline std::string background = "#202b40";
inline std::vector<std::string> commands;
struct State {
    std::map<std::string,double> numbers;
    std::map<std::string,std::string> texts;
    std::map<std::string,bool> bools;
};
inline std::map<std::string,State> objects;
inline std::string quote(const std::string& s) {
    std::ostringstream out; out << std::quoted(s); return out.str();
}
inline void clear(const std::string& color) { background = color; commands.clear(); }
inline void shape(const char* kind, double x, double y, double w, double h, const std::string& color) {
    std::ostringstream s;
    s << "{\"kind\":" << quote(kind) << ",\"x\":" << x << ",\"y\":" << y
      << ",\"width\":" << w << ",\"height\":" << h << ",\"color\":" << quote(color) << "}";
    commands.push_back(s.str());
}
inline void rect(double x, double y, double w, double h, const std::string& c) { shape("rectangle",x,y,w,h,c); }
inline void ellipse(double x, double y, double w, double h, const std::string& c) { shape("ellipse",x,y,w,h,c); }
inline void sprite(const std::string& asset, double x, double y, double w, double h) {
    std::ostringstream s;
    s << "{\"kind\":\"sprite\",\"asset\":" << quote(asset) << ",\"x\":" << x
      << ",\"y\":" << y << ",\"width\":" << w << ",\"height\":" << h << "}";
    commands.push_back(s.str());
}
inline void model(const char* kind, const std::string& asset, double x, double y, double z,
                  double scale, double rotation, const std::string& color) {
    std::ostringstream s;
    s << "{\"kind\":" << quote(kind) << ",\"asset\":" << quote(asset) << ",\"x\":" << x
      << ",\"y\":" << y << ",\"z\":" << z << ",\"scale\":" << scale
      << ",\"rotation\":" << rotation << ",\"color\":" << quote(color) << "}";
    commands.push_back(s.str());
}
inline void cube(double x,double y,double z,double scale,double rotation,const std::string& color) {
    model("cube","",x,y,z,scale,rotation,color);
}
inline void mesh(const std::string& asset,double x,double y,double z,double scale,double rotation) {
    model("mesh",asset,x,y,z,scale,rotation,"#56a5f5");
}
inline void position(const std::string& name,double x,double y,double z) {
    auto& s=objects[name].numbers; s["x"]=x; s["y"]=y; s["z"]=z;
}
inline void visible(const std::string& name,bool value) {
    objects[name].bools["visible"]=value;
}
inline void set_number(const std::string& name,const std::string& key,double value) {
    objects[name].numbers[key]=value;
}
inline void move(const std::string& name,double steps,double x,double y) {
    auto& n=objects[name].numbers;
    x=n.emplace("x",x).first->second; y=n.emplace("y",y).first->second;
    double direction=n.emplace("direction",90).first->second * 3.141592653589793 / 180;
    n["x"]=x+steps*std::sin(direction); n["y"]=y+steps*std::cos(direction);
}
inline void turn(const std::string& name,double degrees) {
    auto& n=objects[name].numbers;
    double direction=n.emplace("direction",90).first->second + degrees;
    n["direction"]=direction; n["rotation"]=direction-90;
}
inline void change_number(const std::string& name,const std::string& key,double value,double initial) {
    auto& values=objects[name].numbers;
    auto entry=values.emplace(key,initial).first; entry->second+=value;
}
inline void set_text(const std::string& name,const std::string& key,const std::string& value) {
    objects[name].texts[key]=value;
}
inline void set_bool(const std::string& name,const std::string& key,bool value) {
    objects[name].bools[key]=value;
}
inline void present() {
    const char* path = std::getenv("CSCRATCH_FRAME_PATH");
    if (!path) return;
    std::ofstream out(path, std::ios::trunc);
    out << "{\"background\":" << quote(background) << ",\"objects\":[";
    for (std::size_t i=0;i<commands.size();++i) { if (i) out << ','; out << commands[i]; }
    out << "],\"overrides\":{";
    bool first=true;
    for (const auto& pair:objects) {
        if (!first) out << ','; first=false;
        const auto& s=pair.second;
        out << quote(pair.first) << ":{";
        bool field=false;
        auto key = [&](const std::string& k) { if (field) out << ','; field=true; out << quote(k) << ':'; };
        for (const auto& p:s.numbers) { key(p.first); out << p.second; }
        for (const auto& p:s.texts) { key(p.first); out << quote(p.second); }
        for (const auto& p:s.bools) { key(p.first); out << (p.second?"true":"false"); }
        out << '}';
    }
    out << "}}\n";
}
} // namespace csframe
"""
