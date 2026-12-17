"""Fit purpose-drawn transparent parts to the approved WhiteFox gallop."""
import json
from pathlib import Path
import sys

from PIL import Image

from whitefox_gallop import LEGS, OUT as BASE, rotate, smooth, torso_mesh

OUT = BASE.parent / "WhiteFoxPuppet"
PARTS = ("head", "torso", "tail", "scarf", "fore-near", "fore-far", "hind-near", "hind-far")


def extract(sheet):
    """Extract detached sprites with their generated alpha intact."""
    images = OUT / "images"
    images.mkdir(parents=True, exist_ok=True)
    manifest = OUT / "sheet-regions.json"
    with Image.open(sheet).convert("RGBA") as source:
        width, height = source.size
        boxes = json.loads(manifest.read_text()) if manifest.exists() else {
            part: (i % 4 * width // 4, i // 4 * height // 2,
                   (i % 4 + 1) * width // 4, (i // 4 + 1) * height // 2)
            for i, part in enumerate(PARTS)
        }
        sizes = {}
        for part in PARTS:
            sprite = source.crop(boxes[part])
            bounds = sprite.getchannel("A").point(lambda v: 255 if v >= 40 else 0).getbbox()
            if not bounds:
                raise ValueError(f"No opaque art in {part}")
            l,t,r,b = bounds
            sprite = sprite.crop((max(0,l-2),max(0,t-2),min(sprite.width,r+2),min(sprite.height,b+2)))
            sprite.save(images / f"{part}.png")
            sizes[part] = sprite.size
    return sizes


def surface_grid(columns, rows):
    hull = [(i, 0) for i in range(columns + 1)]
    hull += [(columns, j) for j in range(1, rows + 1)]
    hull += [(i, rows) for i in range(columns - 1, -1, -1)]
    hull += [(0, j) for j in range(rows - 1, 0, -1)]
    points = hull + [(i, j) for i in range(1, columns) for j in range(1, rows)]
    index = {p: i for i, p in enumerate(points)}
    triangles = []
    for i in range(columns):
        for j in range(rows):
            a, b, c, d = [index[p] for p in [(i, j), (i+1, j), (i+1, j+1), (i, j+1)]]
            triangles.extend([a, b, c, a, c, d])
    edges = []
    for i, j in points:
        for p in ((i+1, j), (i, j+1)):
            if p in index:
                edges.extend((index[(i,j)]*2, index[p]*2))
    return points, len(hull), triangles, edges


def leg_mesh(name, dimensions, indices):
    """Skin one full limb across the upper leg, lower leg, and paw controls."""
    _, _, _, upper, lower, *_ = LEGS[name]
    top = 20 if name.startswith("hind") else 16
    tip = 12
    length = top + upper + lower + tip
    w, h = dimensions
    width = min(w / h * length, 67 if name.startswith("hind") else 44)
    cols, rows = 8, 20
    points, hull, triangles, edges = surface_grid(cols, rows)
    uvs, vertices = [], []
    for i, j in points:
        u, v = i / cols, j / rows
        uvs.extend([u,v])
        along, across = v * length - top, (u - .5) * width
        elbow = smooth((along - upper + 14) / 28)
        paw = smooth((along - upper - lower + 10) / 20)
        parts = [("upper", 0, 1-elbow), ("lower", upper, elbow-paw), ("toe", upper+lower, paw)]
        influences = [(suffix, offset, weight) for suffix, offset, weight in parts if weight > 1e-7]
        vertices.append(len(influences))
        for suffix, offset, weight in influences:
            x, y = along-offset, across
            # The source paw points right while its shin points down. Bind the
            # paw in its own horizontal frame so a ground-angle key lies flat.
            if suffix == "toe":
                x, y = rotate(x, y, -90)
            vertices.extend([indices[f"{name}-{suffix}"], round(x,6), round(y,6), round(weight,8)])
    return {"type":"mesh", "path":name, "uvs":uvs, "triangles":triangles, "edges":edges,
            "vertices":vertices, "hull":hull, "width":w, "height":h}


def build(sheet):
    sizes = extract(sheet)
    data = json.loads((BASE / "WhiteFox.json").read_text())
    data["skeleton"]["images"] = (OUT/"images").resolve().as_posix()+"/"
    setup = {b["name"]:(b["x"],b["y"],b["rotation"]) for b in data["bones"]}
    indices = {name:i for i,name in enumerate(setup)}
    old_slots = {slot["name"]:slot for slot in data["slots"]}
    old_art = data["skins"][0]["attachments"]
    textures = {}
    slots = []
    for name in ("tail", "hind-far", "fore-far", "torso", "hind-near", "fore-near", "scarf", "head"):
        if name in LEGS:
            slots.append({"name":name,"bone":"mid","attachment":name})
            textures[name] = {name:leg_mesh(name, sizes[name], indices)}
        elif name == "torso":
            slots.append(old_slots[name])
            textures[name] = {name:torso_mesh(sizes[name],setup)}
        else:
            slots.append(old_slots[name])
            region = old_art[name][name].copy()
            width, height = sizes[name]
            size = {"head":150, "scarf":153, "tail":211}[name]
            region.update(width=width,height=height,scaleX=size/width,scaleY=size/width)
            if name == "head":
                region.update(x=21,y=27)
            elif name == "scarf":
                region.update(x=-58,y=0)
            textures[name] = {name:region}
    data["slots"] = slots
    data["skins"][0]["attachments"] = textures
    (OUT/"WhiteFox.json").write_text(json.dumps(data,indent=2),encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
