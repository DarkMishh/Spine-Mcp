"""Reference FK/weighted-mesh renderer for this bone-only Spine 3.8 animation.

Renders the authored mesh; never changes the source PNG. Not a full Spine runtime.
"""
from pathlib import Path
import json
import math
import sys
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent / "workspace/WhiteFox"
DATA = json.loads((ROOT / (sys.argv[1] if len(sys.argv) > 1 else "whitefox-run-v3.json")).read_text())
TEX = Image.open(ROOT / "images/WhiteFox.png").convert("RGBa")
MESH = DATA["skins"][0]["attachments"]["fox-mesh"]["WhiteFox"]
ANIM = DATA["animations"]["run"]["bones"]


def lerp(keys, t, field, default):
    if not keys or t < keys[0].get("time", 0):
        return default
    for i in range(len(keys) - 1):
        a, b = keys[i:i + 2]
        ta, tb = a.get("time", 0), b.get("time", 0)
        if ta <= t < tb:
            progress = (t - ta) / (tb - ta)
            if a.get("curve") == "stepped":
                progress = 0
            elif isinstance(a.get("curve"), (float, int)):
                x1, y1, x2, y2 = a["curve"], a.get("c2", 0), a.get("c3", 1), a.get("c4", 1)
                lo, hi = 0.0, 1.0
                for _ in range(15):
                    u = (lo + hi) / 2
                    x = 3 * (1 - u) ** 2 * u * x1 + 3 * (1 - u) * u * u * x2 + u ** 3
                    if x < progress:
                        lo = u
                    else:
                        hi = u
                u = (lo + hi) / 2
                progress = 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u * u * y2 + u ** 3
            return a.get(field, default) + progress * (b.get(field, default) - a.get(field, default))
    return keys[-1].get(field, default)


def transforms(t):
    matrices = []
    by_name = {}
    for bone in DATA["bones"]:
        timeline = ANIM.get(bone["name"], {})
        x = bone.get("x", 0) + lerp(timeline.get("translate"), t, "x", 0)
        y = bone.get("y", 0) + lerp(timeline.get("translate"), t, "y", 0)
        r = math.radians(bone.get("rotation", 0) + lerp(timeline.get("rotate"), t, "angle", 0))
        sx = bone.get("scaleX", 1) * lerp(timeline.get("scale"), t, "x", 1)
        sy = bone.get("scaleY", 1) * lerp(timeline.get("scale"), t, "y", 1)
        a, b, c, d = math.cos(r) * sx, -math.sin(r) * sy, math.sin(r) * sx, math.cos(r) * sy
        if "parent" in bone:
            pa, pb, pc, pd, px, py = by_name[bone["parent"]]
            m = (pa * a + pb * c, pa * b + pb * d, pc * a + pd * c, pc * b + pd * d,
                 pa * x + pb * y + px, pc * x + pd * y + py)
        else:
            m = (a, b, c, d, x, y)
        matrices.append(m)
        by_name[bone["name"]] = m
    return matrices


def positions(t):
    matrices = transforms(t)
    raw = MESH["vertices"]
    result = []
    i = 0
    while i < len(raw):
        n = raw[i]
        i += 1
        x = y = 0
        for _ in range(n):
            idx, lx, ly, weight = raw[i:i + 4]
            i += 4
            a, b, c, d, px, py = matrices[idx]
            x += (a * lx + b * ly + px) * weight
            y += (c * lx + d * ly + py) * weight
        result.append((x, y))
    return result


def affine(src, dest, ox, oy):
    x0, y0 = dest[0]
    x1, y1 = dest[1]
    x2, y2 = dest[2]
    det = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    if abs(det) < .01:
        return None
    values = []
    for k in (0, 1):
        u0, u1, u2 = src[0][k], src[1][k], src[2][k]
        a = ((u1 - u0) * (y2 - y0) - (u2 - u0) * (y1 - y0)) / det
        b = ((x1 - x0) * (u2 - u0) - (x2 - x0) * (u1 - u0)) / det
        c = u0 - a * x0 - b * y0
        values.extend([a, b, c + a * ox + b * oy])
    return values


def render(t):
    width, height, zoom = 840, 470, 1.12
    out = Image.new("RGBA", (width, height), (29, 37, 50, 255))
    draw = ImageDraw.Draw(out)
    draw.line((20, 419, width - 20, 419), fill=(65, 78, 96), width=1)
    draw.ellipse((265, 411, 672, 428), fill=(20, 26, 36, 255))
    pts = [(420 + x * zoom, 410 - y * zoom) for x, y in positions(t)]
    uv = list(zip(MESH["uvs"][::2], MESH["uvs"][1::2]))
    texpts = [(u * TEX.width, v * TEX.height) for u, v in uv]
    triangles = MESH["triangles"]
    for j in range(0, len(triangles), 3):
        ids = triangles[j:j + 3]
        dest = [pts[i] for i in ids]
        src = [texpts[i] for i in ids]
        x0 = max(0, math.floor(min(p[0] for p in dest)))
        y0 = max(0, math.floor(min(p[1] for p in dest)))
        x1 = min(width, math.ceil(max(p[0] for p in dest))) + 1
        y1 = min(height, math.ceil(max(p[1] for p in dest))) + 1
        if x1 <= x0 or y1 <= y0:
            continue
        coeff = affine(src, dest, x0, y0)
        if coeff is None:
            continue
        region = TEX.transform((x1 - x0, y1 - y0), Image.Transform.AFFINE, coeff, Image.Resampling.BICUBIC).convert("RGBA")
        mask = Image.new("L", region.size)
        ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in dest], fill=255)
        # Clip texture samples to this triangle, then composite the rendered result.
        from PIL import ImageChops
        region.putalpha(ImageChops.multiply(region.getchannel("A"), mask))
        out.alpha_composite(region, (x0, y0))
    return out.convert("RGB")


if __name__ == "__main__":
    frames = [render(i * .64 / 16) for i in range(16)]
    for i in [0, 4, 8, 12]:
        frames[i].save(ROOT / f"review-{i:02d}.png")
    sheet = Image.new("RGB", (1680, 940))
    for i, f in enumerate([frames[0], frames[4], frames[8], frames[12]]):
        sheet.paste(f, ((i % 2) * 840, (i // 2) * 470))
    sheet.save(ROOT / "run-contact-sheet.png")
    frames[0].save(ROOT / "WhiteFox-Run-Preview.gif", save_all=True, append_images=frames[1:], duration=40, loop=0)
    print("Rendered 16 frames, four pose images, contact sheet and 0.64-second looping GIF")
