"""Load declarative add-ons that contribute C++ blocks to CScratch."""
import json
from pathlib import Path
import re
import string
import warnings


_SLUG = re.compile(r"[a-z][a-z0-9_-]{0,39}\Z")
_COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")


def _read_manifest(path):
    with path.open(encoding="utf-8") as stream:
        manifest = json.load(stream)
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    addon_id = manifest.get("id")
    if not isinstance(addon_id, str) or not _SLUG.fullmatch(addon_id):
        raise ValueError("id must be a lowercase slug")
    blocks = manifest.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise ValueError("blocks must be a non-empty array")
    colors = manifest.get("colors", {})
    if not isinstance(colors, dict) or any(
            not isinstance(category, str) or not category.strip()
            or not isinstance(color, str) or not _COLOR.fullmatch(color)
            for category, color in colors.items()):
        raise ValueError("colors must map category names to #RRGGBB strings")

    parsed = []
    kinds = set()
    for block in blocks:
        if not isinstance(block, dict):
            raise ValueError("each block must be an object")
        kind, title, category, fields, code = (
            block.get("kind"), block.get("title"), block.get("category"),
            block.get("fields", {}), block.get("cpp"))
        if not isinstance(kind, str) or not _SLUG.fullmatch(kind) or kind in kinds:
            raise ValueError("block kinds must be unique lowercase slugs")
        if not isinstance(title, str) or not title.strip() or not isinstance(category, str) or not category.strip():
            raise ValueError(f"{kind}: title and category are required")
        if (not isinstance(fields, dict) or any(not isinstance(key, str) or not _SLUG.fullmatch(key)
                                                or not isinstance(value, str)
                                                for key, value in fields.items())):
            raise ValueError(f"{kind}: fields must map lowercase slugs to string defaults")
        if not isinstance(code, str) or not code.strip():
            raise ValueError(f"{kind}: cpp template is required")
        try:
            used = {name for _, name, _, _ in string.Formatter().parse(code) if name}
        except ValueError as exc:
            raise ValueError(f"{kind}: invalid cpp template: {exc}") from exc
        unknown = used - set(fields)
        if unknown:
            raise ValueError(f"{kind}: template uses unknown fields: {', '.join(sorted(unknown))}")
        kinds.add(kind)
        parsed.append((f"addon_{addon_id}_{kind}", title, category, dict(fields), code))
    return addon_id, colors, parsed


def install(app, directories=None):
    """Load JSON add-ons from the bundled and per-user add-on folders."""
    if directories is None:
        directories = (Path(__file__).with_name("addons"), Path.home() / ".cscratch" / "addons")
    installed, failures, seen = [], [], set()
    for directory in directories:
        directory = Path(directory)
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                addon_id, colors, blocks = _read_manifest(path)
                if addon_id in seen:
                    raise ValueError(f"duplicate add-on id: {addon_id}")
                categories = {category for _, _, category, _, _ in blocks}
                missing_colors = categories - set(colors) - set(app.COLORS)
                if missing_colors:
                    raise ValueError("missing color for category: " + ", ".join(sorted(missing_colors)))
                collisions = [kind for kind, *_ in blocks
                              if kind in app.SPECS or kind in app.RAY_BLOCKS]
                if collisions:
                    raise ValueError("block kind already exists: " + ", ".join(collisions))
                for category, color in colors.items():
                    app.COLORS.setdefault(category, color)
                for kind, title, category, fields, code in blocks:
                    app.RAY_BLOCKS[kind] = (title, category, fields, code)
                    app.SPECS[kind] = (title, category, fields, False)
                seen.add(addon_id)
                installed.append(addon_id)
            except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
                message = f"{path}: {exc}"
                failures.append(message)
                warnings.warn("Skipping add-on: " + message, RuntimeWarning, stacklevel=2)
    app.ADDON_NAMES = installed
    app.ADDON_WARNINGS = failures
    return installed, failures
