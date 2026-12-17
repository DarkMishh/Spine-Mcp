"""Spine 3.8 MCP bridge. Never edits Spine program files or existing projects."""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import zlib
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import Field
from layered import Clip, Layer, LayerBone, Point, compile_rig

BASE = Path(__file__).resolve().parent
INSTALL = Path(os.environ.get("SPINE_INSTALL_DIR", str(BASE.parent))).resolve()
WORK = Path(os.environ.get("SPINE_WORKSPACE", str(BASE / "workspace"))).resolve()
CLI = INSTALL / "Spine.com"
LOCK = threading.RLock()
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
mcp = FastMCP("Spine Animation", host="127.0.0.1", port=8766,
              stateless_http=True, json_response=True,
              instructions="Author Spine 3.8 skeleton JSON in the workspace. Inspect bones before animating. "
              "Preserve source files; write new revisions. CLI operations are batch operations, not live editor control. "
              "Check loops and validate, then import JSON into a NEW .spine project. "
              "Professional quality requires visual review, character artwork and iteration.")


def path_in(value: str, root: Path, exists: bool = True) -> Path:
    p = (root / value).resolve()
    if not p.is_relative_to(root) or (exists and not p.exists()):
        raise ValueError(f"Path must {'exist ' if exists else ''}inside {root}")
    return p


def source(value: str) -> Path:
    # Workspace and bundled examples are the only readable asset roots.
    if value.startswith("examples/"):
        return path_in(value.removeprefix("examples/"), INSTALL / "examples")
    return path_in(value, WORK)


def load(value: str) -> dict:
    p = source(value)
    if p.suffix.lower() != ".json" or p.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Expected skeleton JSON under 32 MB; export .spine/.skel first")
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("bones"), list):
        raise ValueError("Not a skeleton JSON object")
    return data


def finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate(data: dict) -> dict:
    """Structural checks for authored sections, not a complete Spine runtime validator."""
    errors: list[str] = []
    warnings: list[str] = []
    version = str(data.get("skeleton", {}).get("spine", ""))
    if not version.startswith("3.8."):
        errors.append(f"Expected Spine 3.8 data, got {version!r}; changing metadata does not convert formats")
    seen: set[str] = set()
    for b in data.get("bones", []):
        if not isinstance(b, dict) or not isinstance(b.get("name"), str) or not b["name"]:
            errors.append("Every bone needs a nonempty string name")
            continue
        name = b["name"]
        if name in seen:
            errors.append(f"Duplicate bone {name}")
        if "parent" in b and b["parent"] not in seen:
            errors.append(f"Bone {name}: parent must precede child")
        seen.add(name)
    if not seen:
        errors.append("At least one bone is required")
    slots: set[str] = set()
    for s in data.get("slots", []):
        if s.get("name") in slots or not s.get("name"):
            errors.append("Missing or duplicate slot name")
        slots.add(s.get("name"))
        if s.get("bone") not in seen:
            errors.append(f"Slot {s.get('name')}: missing bone")
    skins = data.get("skins", [])
    if not isinstance(skins, list):
        errors.append("Spine 3.8 skins must be an array")
    else:
        for skin in skins:
            for slot in skin.get("attachments", {}):
                if slot not in slots:
                    errors.append(f"Skin references unknown slot {slot}")
    for kind in ("ik", "transform", "path"):
        for c in data.get(kind, []):
            target_set = slots if kind == "path" else seen
            if c.get("target") not in target_set:
                errors.append(f"{kind} constraint {c.get('name')}: missing target")
            if any(b not in seen for b in c.get("bones", [])):
                errors.append(f"{kind} constraint {c.get('name')}: missing bone")
    durations = {}
    def visit(obj: Any, label: str) -> float:
        duration = 0.0
        if isinstance(obj, dict):
            for k, v in obj.items():
                duration = max(duration, visit(v, f"{label}/{k}"))
        elif isinstance(obj, list):
            previous = -1.0
            for frame in obj:
                if isinstance(frame, dict) and ("time" in frame or "curve" in frame):
                    t = frame.get("time", 0)
                    if not finite(t) or t < 0 or t < previous:
                        errors.append(f"{label}: times must be finite, nonnegative, nondecreasing")
                    else:
                        previous = t
                        duration = max(duration, t)
                duration = max(duration, visit(frame, label))
        return duration
    for name, animation in data.get("animations", {}).items():
        for bone in animation.get("bones", {}):
            if bone not in seen:
                errors.append(f"Animation {name}: unknown bone {bone}")
        for slot in animation.get("slots", {}):
            if slot not in slots:
                errors.append(f"Animation {name}: unknown slot {slot}")
        durations[name] = visit(animation, name)
    if not slots:
        warnings.append("No slots: skeleton has no drawable attachments")
    return {"valid": not errors, "errors": errors, "warnings": warnings,
            "animation_durations": durations,
            "scope": "Structural checks only; meshes, weights, deformation and render correctness require Spine/runtime review"}


def save(data: dict, output: str) -> dict:
    report = validate(data)
    if not report["valid"]:
        raise ValueError(json.dumps(report))
    p = path_in(output, WORK, exists=False)
    if p.suffix.lower() != ".json":
        raise ValueError("Output must end in .json")
    # Reject NaN/infinity anywhere, including otherwise unvalidated sections.
    content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    with LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("x", encoding="utf-8") as f:
            f.write(content + "\n")
    return {"path": str(p), "relative_path": p.relative_to(WORK).as_posix(), "validation": report}


def cli(args: list[str]) -> dict:
    with LOCK:
        try:
            p = subprocess.run([str(CLI), *args], cwd=INSTALL, capture_output=True,
                               text=True, errors="replace", timeout=120,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as e:
            raise ValueError("Spine timed out after 120s; check activation/launcher. Partial output may exist.") from e
    result = {"returncode": p.returncode, "stdout": p.stdout[-16000:], "stderr": p.stderr[-8000:]}
    if p.returncode:
        raise ValueError(json.dumps(result))
    return result


@mcp.tool(annotations=READ)
def spine_status() -> dict:
    """Use first to inspect installed Spine version, workspace and bridge limitations."""
    return {"version": (INSTALL / "Spine/version.txt").read_text().strip(),
            "cli_exists": CLI.is_file(), "workspace": str(WORK),
            "transports": ["stdio", "streamable-http"],
            "limitations": ["No live editor API", "No automatic mesh weighting or visual quality guarantee",
                            "CLI requires a functioning activated Spine installation",
                            "Use matching 3.8 game runtime; newer JSON is not automatically converted"]}


@mcp.tool(annotations=READ)
def list_assets(area: Literal["workspace", "examples"] = "workspace", limit: int = 100) -> dict:
    """List project, skeleton, atlas and image paths. Examples are read only."""
    root = WORK if area == "workspace" else INSTALL / "examples"
    files = []
    for p in root.rglob("*"):
        if p.is_file() and p.resolve().is_relative_to(root) and p.suffix.lower() in {".json", ".spine", ".skel", ".atlas", ".png"}:
            files.append(("examples/" if area == "examples" else "") + p.relative_to(root).as_posix())
            if len(files) >= max(1, min(limit, 1000)):
                break
    return {"files": files, "limit": limit}


@mcp.tool(annotations=READ)
def inspect_skeleton(path: str, include_data: bool = False) -> dict:
    """Inspect JSON bones, slots, skins and animation names before authoring. Optional complete JSON."""
    d = load(path)
    result = {"bones": d["bones"], "slots": d.get("slots", []),
              "skins": [s["name"] for s in d.get("skins", [])],
              "animations": list(d.get("animations", {})), "validation": validate(d)}
    if include_data:
        result["data"] = d
    return result


@mcp.tool(annotations=WRITE)
def create_skeleton(output: str, bones: list[dict], slots: list[dict] | None = None,
                    skins: list[dict] | None = None, images: str = "./images/",
                    ik: list[dict] | None = None, transform: list[dict] | None = None) -> dict:
    """Create Spine 3.8 JSON from explicit bones, slots, skins and optional IK/transform constraints.

    Parent bones come first. Skins: [{name:'default',attachments:{slot:{attachment:{width:64,height:64}}}}].
    Attachment positions are local to bones. images is the editor image directory, relative to JSON.
    Does not create artwork, meshes or weights. Output must be a new workspace .json path.
    """
    d = {"skeleton": {"spine": "3.8.75", "images": images, "fps": 30},
         "bones": bones, "slots": slots or [], "skins": skins or [], "animations": {}}
    if ik:
        d["ik"] = ik
    if transform:
        d["transform"] = transform
    return save(d, output)


@mcp.tool(annotations=WRITE)
def write_skeleton(output: str, data: dict) -> dict:
    """Write a complete Spine 3.8 skeleton to a NEW JSON file. Use for slots/events/constraints/skins
    or advanced authored sections. Preserves supplied data; structural validation is not exhaustive.
    """
    return save(data, output)


@mcp.tool(annotations=WRITE)
def set_animation(path: str, output: str, name: str, animation: dict, replace: bool = False) -> dict:
    """Add a Spine 3.8 animation to a new revision. animation is native timeline JSON, e.g.
    {bones:{hip:{translate:[{time:0,y:0},{time:0.5,y:4},{time:1,y:0}]}}}.
    Supports native slots/events/IK/deform/drawOrder timelines through this payload.
    Bone translate/rotate are offsets from setup pose; scale is a multiplier. Times are seconds.
    In 3.8.75 cubic easing uses numeric curve (cx1), c2 (cy1), c3 (cx2), and c4 (cy2).
    Use 'stepped' for a held key, or omit curve for linear interpolation. Omit curve on the final key.
    Existing animation names require replace=true. Input is never modified.
    """
    d = load(path)
    if not name.strip():
        raise ValueError("Animation name is required")
    if name in d.get("animations", {}) and not replace:
        raise ValueError("Animation exists; choose another name or replace=true")
    d.setdefault("animations", {})[name] = animation
    return save(d, output)


@mcp.tool(annotations=WRITE)
def build_layered_rig(output_directory: str, root: Point,
                      bones: Annotated[list[LayerBone], Field(max_length=100)],
                      layers: Annotated[list[Layer], Field(min_length=1, max_length=60)],
                      clips: Annotated[list[Clip], Field(max_length=24)],
                      scale: float = 1) -> dict:
    """Compile a visual cut plan into separate transparent PNGs and editable Spine 3.8 JSON.

    Pixel origin is top left. root and bone pivots are in shared canvas pixels.
    Layers are back to front. A layer is a Spine slot; sprites are its interchangeable states.
    sprite.source is a workspace PNG, sprite.origin is the top-left location of that PNG on the
    shared canvas, and optional sprite.polygon cuts in source-local pixels. Keep origins and
    pivots registered across states. Supply a clean base and separately drawn covered/closed
    states where needed. This tool crops and masks; it cannot reconstruct hidden artwork.
    Clips author frame-based slot swaps, including blink and mouth states. Null hides a slot.
    Use set_animation separately for authored bone motion. Output directory must be new.
    """
    out = path_in(output_directory, WORK, exists=False)
    if out == WORK:
        raise ValueError("Choose a new subdirectory of the workspace")
    with LOCK:
        if out.exists():
            raise ValueError("Choose a new output directory")
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".layered-", dir=out.parent) as temp:
            stage = Path(temp) / "rig"
            images = stage / "images"
            images.mkdir(parents=True)
            data = compile_rig(root, scale, bones, layers, clips, source, "./images/",
                               lambda name, sprite: sprite.save(images / (name + ".png")))
            report = validate(data)
            if not report["valid"]:
                raise ValueError(json.dumps(report))
            (stage / "rig.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            stage.rename(out)
    return {"path": (out / "rig.json").relative_to(WORK).as_posix(),
            "images": (out / "images").relative_to(WORK).as_posix(),
            "slots": len(layers), "sprites": sum(len(layer.sprites) for layer in layers),
            "validation": report}


@mcp.tool(annotations=WRITE)
def create_motion_cycle(path: str, output: str, name: str, duration: float,
                        tracks: list[dict], samples: int = 32) -> dict:
    """Create an editable looping sine cycle for idle/breathing/sway or secondary motion.
    Each track: {bone:'hip',timeline:'translate',axis:'y',amplitude:3,offset:0,phase:0,cycles:1}.
    phase is radians; cycles is a positive integer. Timelines: rotate(angle), translate(x/y),
    scale(x/y), shear(x/y). Scale offset defaults to 1, others 0. Multiple axes merge.
    These are linear sampled keys, not an automatic professional walk/run generator.
    """
    if not finite(duration) or not 0 < duration <= 120 or not 4 <= samples <= 240 or not tracks:
        raise ValueError("Need 0<duration<=120, 4<=samples<=240 and at least one track")
    if not name.strip():
        raise ValueError("Animation name is required")
    d = load(path)
    if name in d.get("animations", {}):
        raise ValueError("Animation name already exists")
    names = {b["name"] for b in d["bones"]}
    animation: dict = {"bones": {}}
    used = set()
    for track in tracks:
        bone, timeline = track["bone"], track["timeline"]
        axis = track.get("axis", "angle" if timeline == "rotate" else "y")
        if bone not in names or timeline not in {"rotate", "translate", "scale", "shear"}:
            raise ValueError("Unknown bone or timeline")
        if axis not in ({"angle"} if timeline == "rotate" else {"x", "y"}):
            raise ValueError("Invalid axis")
        key = (bone, timeline, axis)
        if key in used:
            raise ValueError("Duplicate track axis")
        used.add(key)
        amp, phase = track.get("amplitude", 0), track.get("phase", 0)
        offset, cycles = track.get("offset", 1 if timeline == "scale" else 0), track.get("cycles", 1)
        if not all(finite(v) for v in (amp, phase, offset, cycles)) or cycles < 1 or int(cycles) != cycles:
            raise ValueError("Track parameters must be finite; cycles must be a positive integer")
        keys = animation["bones"].setdefault(bone, {}).setdefault(timeline,
                  [{"time": round(i * duration / samples, 9)} for i in range(samples + 1)])
        for i, frame in enumerate(keys):
            # Exact endpoint match, even with floating point roundoff.
            frame[axis] = round(offset + amp * math.sin(phase + 2 * math.pi * cycles * (i % samples) / samples), 6)
    d.setdefault("animations", {})[name] = animation
    return save(d, output)


@mcp.tool(annotations=READ)
def check_animation_loop(path: str, name: str, tolerance: float = 0.001) -> dict:
    """Check authored bone timeline endpoints for looping. Does not evaluate constraints or deformation."""
    if not finite(tolerance) or tolerance < 0:
        raise ValueError("Tolerance must be finite and nonnegative")
    d = load(path)
    animation = d.get("animations", {}).get(name)
    if animation is None:
        raise ValueError("Unknown animation")
    problems = []
    duration = validate(d)["animation_durations"][name]
    for bone, timelines in animation.get("bones", {}).items():
        for kind, keys in timelines.items():
            if not keys:
                continue
            if keys[0].get("time", 0) != 0:
                problems.append(f"{bone}/{kind}: missing time-zero key")
            if keys[-1].get("time", 0) != duration:
                problems.append(f"{bone}/{kind}: last key before animation end")
            default = 1 if kind == "scale" else 0
            for field in ("angle", "x", "y"):
                a, b = keys[0].get(field, default), keys[-1].get(field, default)
                if abs(a - b) > tolerance:
                    problems.append(f"{bone}/{kind}/{field}: endpoint difference {b-a}")
    return {"bone_endpoints_match": not problems, "issues": problems,
            "scope": "Bone keys only; render and inspect velocity continuity, slots, events, constraints and deforms"}


@mcp.tool(annotations=WRITE)
def import_project(path: str, output: str, skeleton_name: str = "character") -> dict:
    """Batch-import JSON into a NEW .spine project. Requires working Spine activation. Does not open editor."""
    d = load(path)
    report = validate(d)
    if not report["valid"]:
        raise ValueError(json.dumps(report))
    if not re.fullmatch(r"[A-Za-z0-9_-]+", skeleton_name):
        raise ValueError("Use letters, digits, underscore or hyphen in skeleton_name")
    with LOCK:
        p = path_in(output, WORK, exists=False)
        if p.suffix.lower() != ".spine" or p.exists():
            raise ValueError("Choose a new .spine output")
        p.parent.mkdir(parents=True, exist_ok=True)
        result = cli(["-i", str(source(path)), "-o", str(p), "-r", skeleton_name])
        if not p.is_file() or not p.stat().st_size:
            raise ValueError(f"CLI returned without creating project: {result}")
        # The 3.8.75 CLI expands JSON paths to machine-specific paths.
        # Only modify fresh CLI output, and only for known workspace folders.
        from portable import relocate
        images = (source(path).parent / (d.get("skeleton", {}).get("images") or "images")).resolve()
        if images.is_relative_to(WORK) and images.is_dir():
            try:
                portable = relocate(p, images)
            except (ValueError, zlib.error) as exc:
                result["warning"] = f"Original CLI paths retained: {exc}"
            else:
                with tempfile.TemporaryDirectory(dir=p.parent) as tmp:
                    candidate = Path(tmp) / p.name
                    candidate.write_bytes(portable)
                    candidate.replace(p)
                result["images"] = Path(os.path.relpath(images, p.parent)).as_posix()
        else:
            result["warning"] = "Images outside workspace or missing. Original CLI paths retained."
        return {"path": str(p), **result}


@mcp.tool(annotations=WRITE)
def export_project(path: str, output_directory: str, settings: str) -> dict:
    """Export using a JSON settings file saved from this Spine version's Export dialog.
    Output directory must be new. Input must be .spine/.json/.skel, settings must be workspace JSON.
    For PNG/video, configure animation and format in Spine's saved settings first.
    """
    inp = source(path)
    if inp.suffix.lower() not in {".spine", ".json", ".skel"}:
        raise ValueError("Expected a Spine project or skeleton")
    cfg = path_in(settings, WORK)
    config = json.loads(cfg.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict) or cfg.suffix.lower() != ".json":
        raise ValueError("Expected saved export settings JSON object")
    # Do not allow settings to trigger additional path-based exports/packing outside the workspace.
    if config.get("packAtlas") or config.get("pack"):
        raise ValueError("Export packing is disabled; use pack_atlas separately")
    with LOCK:
        out = path_in(output_directory, WORK, exists=False)
        out.mkdir(parents=True, exist_ok=False)
        result = cli(["-i", str(inp), "-o", str(out), "-e", str(cfg)])
        files = [p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()]
        if not files:
            raise ValueError(f"CLI returned without creating exported files: {result}")
        return {"files": files, **result}


@mcp.tool(annotations=WRITE)
def pack_atlas(images_directory: str, output_directory: str, name: str = "character") -> dict:
    """Pack a workspace image folder to a NEW atlas output directory using Spine default settings."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("Atlas name must contain letters, digits, underscore or hyphen")
    images = path_in(images_directory, WORK)
    if not images.is_dir():
        raise ValueError("Expected image directory")
    if not any(p.is_file() and p.suffix.lower() == ".png" for p in images.rglob("*")):
        raise ValueError("Image directory must contain at least one PNG")
    # Spine can recurse and read pack.json; reject unreviewed settings and links.
    for p in images.rglob("*"):
        if not p.resolve().is_relative_to(WORK) or p.name.lower() == "pack.json":
            raise ValueError("Linked assets outside workspace and pack.json overrides are not supported")
    with LOCK:
        out = path_in(output_directory, WORK, exists=False)
        out.mkdir(parents=True, exist_ok=False)
        result = cli(["-i", str(images), "-o", str(out), "-p", name])
        files = [p.name for p in out.iterdir() if p.is_file()]
        if not any(p.suffix.lower() == ".atlas" for p in out.iterdir()) or not any(p.suffix.lower() == ".png" for p in out.iterdir()):
            raise ValueError(f"CLI returned without creating atlas and texture files: {result}")
        return {"files": files, **result}


@mcp.prompt()
def animation_workflow(character: str, action: str) -> str:
    return (f"Create {action} for {character}. Inspect available assets and skeleton first. "
            "Establish silhouette, pivots, hierarchy and draw order from the supplied artwork. "
            "Plan contact, anticipation, action and recovery poses; use explicit Spine 3.8 timelines. "
            "Keep untouched source files and write a new revision. Check loop endpoints when applicable, "
            "import a new project and visually review in Spine before calling it game ready. "
            "Use a matching Spine 3.8 runtime. Ask for missing artwork or creative requirements.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    mcp.run(transport=args.transport)
