"""Compile visually planned PNG layers into a Spine 3.8 cutout rig."""
from contextlib import ExitStack
import math
from pathlib import Path
from typing import Annotated

from PIL import Image, ImageChops, ImageDraw
from pydantic import BaseModel, ConfigDict, Field

Name = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")]
Point = tuple[float, float]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class LayerBone(Spec):
    name: Name
    parent: Name = "root"
    pivot: Point


class Sprite(Spec):
    name: Name
    source: str
    origin: tuple[int, int] = (0, 0)
    polygon: list[Point] | None = Field(default=None, min_length=3, max_length=256)


class Layer(Spec):
    name: Name
    bone: Name = "root"
    setup: Name | None = None
    sprites: list[Sprite] = Field(min_length=1, max_length=24)


class Swap(Spec):
    frame: int = Field(ge=0)
    sprite: Name | None


class Clip(Spec):
    name: Name
    frames: int = Field(ge=1, le=3600)
    fps: int = Field(default=30, ge=1, le=120)
    loop: bool = True
    swaps: dict[Name, list[Swap]]


def read_png(path: Path) -> Image.Image:
    with Image.open(path, formats=["PNG"]) as src:
        if src.width * src.height > 16_000_000:
            raise ValueError("PNG must be at most 16 megapixels")
        return src.convert("RGBA")


def cut(source: Image.Image, polygon: list[Point] | None):
    if polygon is None:
        result = source.copy()
    else:
        if any(not (0 <= x <= source.width and 0 <= y <= source.height) for x, y in polygon):
            raise ValueError("Polygon coordinates must be within their source PNG")
        left = math.floor(min(x for x, _ in polygon))
        top = math.floor(min(y for _, y in polygon))
        right = math.ceil(max(x for x, _ in polygon))
        bottom = math.ceil(max(y for _, y in polygon))
        result = source.crop((left, top, right, bottom))
        if not result.width or not result.height:
            raise ValueError("Polygon has no area")
        # Supersample small masks so diagonal cut edges remain smooth.
        factor = 3 if result.width * result.height <= 1_000_000 else 1
        mask = Image.new("L", (result.width * factor, result.height * factor))
        try:
            ImageDraw.Draw(mask).polygon([((x - left) * factor, (y - top) * factor) for x, y in polygon], fill=255)
            alpha = mask.resize(result.size, Image.Resampling.LANCZOS)
            result.putalpha(ImageChops.multiply(result.getchannel("A"), alpha))
        finally:
            mask.close()
    bounds = result.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError("Sprite has no visible pixels")
    return result.crop(bounds), (
        bounds[0] + (left if polygon is not None else 0),
        bounds[1] + (top if polygon is not None else 0),
    )


def compile_rig(root, scale, bones, layers, clips, source, image_dir, write_sprite):
    """Build textures and region attachment data using the same pixel coordinates."""
    if not math.isfinite(scale) or not 0 < scale <= 10 or any(not math.isfinite(v) for v in root):
        raise ValueError("Use finite coordinates and a scale in (0, 10]")
    pivots = {"root": root}
    data = {"skeleton": {"spine": "3.8.75", "images": image_dir},
            "bones": [{"name": "root"}], "slots": [], "skins": [], "animations": {}}
    for bone in bones:
        if bone.name in pivots or bone.parent not in pivots:
            raise ValueError(f"Bone {bone.name}: name must be unique and parent must precede it")
        px, py = pivots[bone.parent]
        x, y = bone.pivot
        data["bones"].append({"name": bone.name, "parent": bone.parent,
                              "x": (x - px) * scale, "y": (py - y) * scale})
        pivots[bone.name] = bone.pivot

    attachments = {}
    setups = {}
    used_files = set()
    with ExitStack() as cleanup:
        images = {}
        source_pixels = 0
        for layer in layers:
            if layer.name in setups or layer.bone not in pivots:
                raise ValueError(f"Slot {layer.name}: duplicate name or unknown bone")
            slot = {"name": layer.name, "bone": layer.bone}
            if layer.setup is not None:
                slot["attachment"] = layer.setup
            data["slots"].append(slot)
            setups[layer.name] = layer.setup
            regions = attachments[layer.name] = {}
            px, py = pivots[layer.bone]
            for sprite in layer.sprites:
                filename = f"{layer.name}--{sprite.name}"
                if filename.casefold() in used_files:
                    raise ValueError(f"Repeated texture name: {filename}")
                used_files.add(filename.casefold())
                path = source(sprite.source)
                if path not in images:
                    img = cleanup.enter_context(read_png(path))
                    source_pixels += img.width * img.height
                    if source_pixels > 32_000_000:
                        raise ValueError("Use at most 32 megapixels of source PNGs per rig")
                    images[path] = img
                cropped, (left, top) = cut(images[path], sprite.polygon)
                with cropped:
                    x = sprite.origin[0] + left + cropped.width / 2
                    y = sprite.origin[1] + top + cropped.height / 2
                    regions[sprite.name] = {"path": filename, "x": (x - px) * scale,
                                            "y": (py - y) * scale, "width": cropped.width * scale,
                                            "height": cropped.height * scale}
                    write_sprite(filename, cropped)
            if layer.setup is not None and layer.setup not in regions:
                raise ValueError(f"Slot {layer.name}: unknown setup sprite")
    data["skins"].append({"name": "default", "attachments": attachments})
    for clip in clips:
        if clip.name in data["animations"] or not clip.swaps:
            raise ValueError(f"Clip {clip.name}: duplicate name or no swap tracks")
        timelines = {}
        for slot, swaps in clip.swaps.items():
            if slot not in attachments or not swaps:
                raise ValueError(f"Clip {clip.name}: unknown slot or empty track {slot}")
            previous = -1
            keys = []
            for swap in swaps:
                if not previous < swap.frame <= clip.frames:
                    raise ValueError(f"{slot}: frames must increase and fit in the clip")
                if swap.sprite is not None and swap.sprite not in attachments[slot]:
                    raise ValueError(f"{slot}: unknown attachment {swap.sprite}")
                keys.append({"time": round(swap.frame / clip.fps, 7), "name": swap.sprite})
                previous = swap.frame
            if swaps[0].frame != 0:
                keys.insert(0, {"time": 0, "name": setups[slot]})
            if clip.loop and swaps[-1].frame == clip.frames and keys[-1]["name"] != keys[0]["name"]:
                raise ValueError(f"{slot}: loop's last frame must match its first")
            if swaps[-1].frame < clip.frames:
                keys.append({"time": round(clip.frames / clip.fps, 7),
                             "name": keys[0]["name"] if clip.loop else keys[-1]["name"]})
            timelines[slot] = {"attachment": keys}
        data["animations"][clip.name] = {"slots": timelines}
    return data
