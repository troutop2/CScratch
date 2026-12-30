"""Engine-neutral object categories, properties, and C++ generation."""

OBJECT_CATEGORIES = (
    "2D Sprite",
    "3D Model",
    "2D Background",
    "3D Environment",
    "Camera",
    "Light",
    "Audio Source",
    "UI Element",
    "Table / Data",
    "Custom",
)

CATEGORY_DIMENSIONS = {
    "2D Sprite": "2D",
    "3D Model": "3D",
    "2D Background": "2D",
    "3D Environment": "3D",
    "Camera": "3D",
    "Light": "3D",
    "Audio Source": "Non-spatial",
    "UI Element": "2D",
    "Table / Data": "Non-spatial",
    "Custom": "Non-spatial",
}

BLOCK_DIMENSIONS = {
    "object_set_x2d": {"2D"},
    "object_change_y2d": {"2D"},
    "object_rotate2d": {"2D"},
    "object_scale2d": {"2D"},
    "object_opacity2d": {"2D"},
    "object_animation2d": {"2D"},
    "object_layer2d": {"2D"},
    "object_position3d": {"3D"},
    "object_rotate3d": {"3D"},
    "object_scale3d": {"3D"},
    "object_material3d": {"3D"},
    "object_mesh3d": {"3D"},
    "object_lighting3d": {"3D"},
    "object_visibility": {"2D", "3D", "Non-spatial"},
    "object_collision": {"2D", "3D", "Non-spatial"},
    "object_texture": {"2D", "3D"},
    "object_audio": {"Non-spatial"},
    "object_ui_text": {"2D"},
    "object_table_value": {"Non-spatial"},
    "object_light": {"3D"},
    "object_camera_target": {"3D"},
}

BLOCK_CATEGORIES = {
    "object_audio": {"Audio Source"},
    "object_ui_text": {"UI Element"},
    "object_table_value": {"Table / Data"},
    "object_light": {"Light"},
    "object_camera_target": {"Camera"},
}

OBJECT_PREAMBLE = """#ifndef CSCRATCH_OBJECT_MODEL_HPP
#define CSCRATCH_OBJECT_MODEL_HPP
namespace cscratch {
enum class Dimension { NonSpatial, TwoD, ThreeD };

struct Object {
    virtual ~Object() = default;
    bool visible{true};
    bool collision{false};
};

struct Object2D : Object {
    double x{}, y{}, rotation{};
    double scale_x{1.0}, scale_y{1.0}, opacity{1.0};
    int layer{};
    std::string texture, animation;
};

struct Object3D : Object {
    double x{}, y{}, z{};
    double rotation_x{}, rotation_y{}, rotation_z{};
    double scale_x{1.0}, scale_y{1.0}, scale_z{1.0};
    std::string material, texture, mesh, lighting;
};

struct Camera : Object3D {
    double target_x{}, target_y{}, target_z{};
    double field_of_view{45.0};
};

struct Light : Object3D {
    double intensity{1.0};
    std::string color{"white"};
};

struct AudioSource : Object {
    std::string asset;
    double volume{1.0}, pitch{1.0};
    bool looping{false};
};

struct UIElement : Object2D {
    std::string text;
};

struct Table : Object {
    std::vector<std::string> values;
    void set(std::size_t index, std::string value) {
        if (values.size() <= index) values.resize(index + 1);
        values[index] = value;
    }
};

class ObjectBackend {
public:
    virtual ~ObjectBackend() = default;
    virtual void render(const Object& object) = 0;
};
} // namespace cscratch
#endif"""


def object_base(category, dimension):
    bases = {
        "2D Sprite": "Object2D",
        "3D Model": "Object3D",
        "2D Background": "Object2D",
        "3D Environment": "Object3D",
        "Camera": "Camera",
        "Light": "Light",
        "Audio Source": "AudioSource",
        "UI Element": "UIElement",
        "Table / Data": "Table",
    }
    if category == "Custom":
        return {"2D": "Object2D", "3D": "Object3D"}.get(dimension, "Object")
    return bases.get(category, "Object")


def object_declaration(block, class_members):
    fields = block["fields"]
    category = fields["category"]
    dimension = fields["dimension"]
    if category not in OBJECT_CATEGORIES:
        raise ValueError("Unknown object category: " + category)
    if dimension not in ("2D", "3D", "Non-spatial"):
        raise ValueError("Object dimensionality must be 2D, 3D, or Non-spatial.")
    base = object_base(category, dimension)
    actual_dimension = CATEGORY_DIMENSIONS[category] if category != "Custom" else dimension
    dimension_name = {"2D": "TwoD", "3D": "ThreeD", "Non-spatial": "NonSpatial"}[actual_dimension]
    lines = [f"class {fields['name']} : public cscratch::{base} {{", "public:",
             f"    static constexpr cscratch::Dimension dimensionality = cscratch::Dimension::{dimension_name};"]
    lines.extend(class_members(block.get("body", [])))
    lines.extend(["};", ""])
    return lines


def object_statement(kind, fields):
    target = fields["target"]
    if kind == "object_set_x2d":
        return f"{target}.x = {fields['value']};"
    if kind == "object_change_y2d":
        return f"{target}.y += {fields['value']};"
    if kind == "object_rotate2d":
        return f"{target}.rotation += {fields['degrees']};"
    if kind == "object_scale2d":
        return f"{target}.scale_x = {fields['x']}; {target}.scale_y = {fields['y']};"
    if kind == "object_opacity2d":
        return f"{target}.opacity = {fields['value']};"
    if kind == "object_animation2d":
        return f"{target}.animation = {fields['value']};"
    if kind == "object_layer2d":
        return f"{target}.layer = {fields['value']};"
    if kind == "object_position3d":
        return (f"{target}.x = {fields['x']}; {target}.y = {fields['y']}; "
                f"{target}.z = {fields['z']};")
    if kind == "object_rotate3d":
        return (f"{target}.rotation_x += {fields['x']}; "
                f"{target}.rotation_y += {fields['y']}; "
                f"{target}.rotation_z += {fields['z']};")
    if kind == "object_scale3d":
        return (f"{target}.scale_x = {fields['x']}; {target}.scale_y = {fields['y']}; "
                f"{target}.scale_z = {fields['z']};")
    if kind == "object_material3d":
        return f"{target}.material = {fields['value']};"
    if kind == "object_mesh3d":
        return f"{target}.mesh = {fields['value']};"
    if kind == "object_lighting3d":
        return f"{target}.lighting = {fields['value']};"
    if kind == "object_visibility":
        return f"{target}.visible = {fields['value']};"
    if kind == "object_collision":
        return f"{target}.collision = {fields['value']};"
    if kind == "object_texture":
        return f"{target}.texture = {fields['value']};"
    if kind == "object_audio":
        return (f"{target}.asset = {fields['asset']}; {target}.volume = {fields['volume']}; "
                f"{target}.pitch = {fields['pitch']}; {target}.looping = {fields['looping']};")
    if kind == "object_ui_text":
        return f"{target}.text = {fields['value']};"
    if kind == "object_table_value":
        return f"{target}.set({fields['index']}, {fields['value']});"
    if kind == "object_light":
        return f"{target}.intensity = {fields['intensity']}; {target}.color = {fields['color']};"
    if kind == "object_camera_target":
        return (f"{target}.target_x = {fields['x']}; {target}.target_y = {fields['y']}; "
                f"{target}.target_z = {fields['z']}; {target}.field_of_view = {fields['fov']};")
    raise ValueError("Unknown object block: " + kind)


def block_available(kind, category):
    if category == "All object types" or kind not in BLOCK_DIMENSIONS:
        return True
    category_set = BLOCK_CATEGORIES.get(kind)
    if category_set is not None:
        return category in category_set
    if category == "Custom":
        return True
    return CATEGORY_DIMENSIONS.get(category, "Non-spatial") in BLOCK_DIMENSIONS[kind]
