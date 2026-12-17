"""Render the authored cutout bones and regions at Spine timeline frames."""
import json
import math

from PIL import Image, ImageDraw

from whitefox_sprint import OUT, FRAMES, FPS

RIG = json.loads((OUT / "WhiteFox.json").read_text())
ATTACHMENTS = RIG["skins"][0]["attachments"]
TRACKS = RIG["animations"]["sprint_to_stop"]["bones"]
TEXTURES = {p.stem: Image.open(p).convert("RGBA") for p in (OUT / "images").glob("*.png")}
ZOOM = .86


def rotate(x, y, angle):
    a = math.radians(angle)
    return math.cos(a) * x - math.sin(a) * y, math.sin(a) * x + math.cos(a) * y


def frame_image(frame, close=False):
    image = Image.new("RGBA", (520, 300) if close else (1040, 300), "#202d3d")
    draw = ImageDraw.Draw(image)
    line_y = 249
    draw.line((0, line_y, image.width, line_y), fill="#677486", width=1)
    poses = {}
    for bone in RIG["bones"]:
        name = bone["name"]
        tracks = TRACKS[name]
        move = tracks["translate"][frame] if "translate" in tracks else {}
        x, y = bone.get("x", 0) + move.get("x", 0), bone.get("y", 0) + move.get("y", 0)
        angle = bone.get("rotation", 0) + tracks["rotate"][frame]["angle"]
        if "parent" in bone:
            px, py, pa = poses[bone["parent"]]
            x, y = rotate(x, y, pa)
            x, y, angle = x + px, y + py, angle + pa
        poses[name] = (x, y, angle)
    view_x = 275 - (poses["root"][0] * ZOOM if close else 0)
    for slot in RIG["slots"]:
        region = ATTACHMENTS[slot["name"]][slot["attachment"]]
        x, y, a = poses[slot["bone"]]
        dx, dy = rotate(region["x"], region["y"], a)
        source = TEXTURES[region["path"]]
        if slot.get("color"):
            lut = [int(slot["color"][i:i + 2], 16) / 255 for i in (0, 2, 4, 6)]
            source = source.point([round(i * factor) for factor in lut for i in range(256)])
        scaled = source.resize((round(region["width"] * region["scaleX"] * ZOOM),
                                round(region["height"] * region["scaleY"] * ZOOM)),
                               Image.Resampling.LANCZOS)
        art = scaled.rotate(a + region["rotation"], expand=True, resample=Image.Resampling.BICUBIC)
        image.alpha_composite(art, (round(view_x + (x + dx) * ZOOM - art.width / 2),
                                    round(line_y - (y + dy) * ZOOM - art.height / 2)))
    return image.convert("RGB")


if __name__ == "__main__":
    frames = [frame_image(f) for f in range(FRAMES + 1)]
    frames[0].save(OUT / "Sprint-to-stop.gif", save_all=True, append_images=frames[1:],
                   duration=[round((i + 1) * 100 / FPS) * 10 - round(i * 100 / FPS) * 10
                             for i in range(len(frames))], loop=0)
    sheet = Image.new("RGB", (1560, 600))
    for i, (frame, label) in enumerate([(0, "Reach"), (6, "Gather"), (11, "Push-off"),
                                        (51, "Brake"), (58, "Weight transfer"), (84, "Settled")]):
        tile = frame_image(frame, close=True)
        ImageDraw.Draw(tile).text((17, 16), label, fill="white")
        sheet.paste(tile, (i % 3 * 520, i // 3 * 300))
    sheet.save(OUT / "Sprint-poses.jpg", quality=94)
