"""Remove owned project items without deleting the original imported files."""
import base64
import json
from pathlib import PurePosixPath


def contains_reference(value, name):
    if isinstance(value, str): return name in value
    if isinstance(value, dict): return any(contains_reference(v, name) for v in value.values())
    if isinstance(value, (list, tuple)): return any(contains_reference(v, name) for v in value)
    return False


def gltf_buffers(name, assets):
    if PurePosixPath(name).suffix.lower() != ".gltf" or name not in assets: return set()
    try:
        doc = json.loads(base64.b64decode(assets[name]))
        parent = PurePosixPath(name).parent
        return {str(parent / buf["uri"]) for buf in doc.get("buffers", [])
                if buf.get("uri") and not buf["uri"].startswith("data:")}
    except (ValueError, KeyError, TypeError): return set()


def remove_entity(objects, workspaces, files, assets, index):
    """Remove the entity and its exclusive script and imported asset.

    References from other objects or code keep shared files alive.
    """
    obj = objects.pop(index)
    removed_scripts, removed_assets = [], []
    script = obj.get("script")
    if script and script != "main.cpp" and not any(o.get("script") == script for o in objects):
        if script in workspaces:
            del workspaces[script]
            removed_scripts.append(script)
    asset = obj.get("asset")
    if asset and asset in assets:
        referenced = lambda name: (contains_reference(objects, name) or contains_reference(workspaces, name)
                                    or contains_reference(files, name))
        if not referenced(asset):
            candidates = {asset} | gltf_buffers(asset, assets)
            for candidate in sorted(candidates):
                if candidate not in assets or referenced(candidate): continue
                # Other glTF models may share an external buffer.
                if any(candidate in gltf_buffers(other, assets) for other in assets if other not in candidates):
                    continue
                del assets[candidate]
                removed_assets.append(candidate)
    return removed_scripts, removed_assets
