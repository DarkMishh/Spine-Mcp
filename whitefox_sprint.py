"""Build the WhiteFox sprint-to-stop shot from eight registered cutout regions."""
import json
import math
from pathlib import Path
import sys

from PIL import Image

OUT = Path(__file__).resolve().parent / "workspace/WhiteFoxSprint"
FPS = 30
PARTS = ("head", "body", "tail", "scarf", "fore-upper", "fore-paw", "hind-upper", "hind-paw")
FRAMES = 84
BRAKE = 45
HALT = 62
SPEED = 355


def mix(start, end, weight):
    return start + (end - start) * weight


def smooth(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def curve(keys, frame):
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if frame <= t1:
            return mix(v0, v1, smooth((frame - t0) / (t1 - t0)))
    return keys[-1][1]


def travel(frame):
    if frame <= BRAKE:
        return frame * SPEED / FPS
    u = min(1, (frame - BRAKE) / (HALT - BRAKE))
    return BRAKE * SPEED / FPS + (HALT - BRAKE) * SPEED / FPS * (u - u * u / 2)


# Foot placement is authored in world space. At 0..35% of each stride each paw
# stays on one world coordinate. The swing moves it to the next plant.
LEGS = (
    ("hind-far", -72, -8, 53, 56, 3.4, -52, True),
    ("fore-far", 72, -3, 51, 57, 1.8, 64, True),
    ("hind-near", -78, -6, 54, 56, 1.8, -75, False),
    ("fore-near", 77, -1, 52, 57, 0, 97, False),
)


def sprint_foot(frame, leg):
    name, hip, _, _, _, offset, _, _ = leg
    period = 13
    step = (frame + offset) / period
    phase = step % 1
    plant_frame = math.floor(step) * period - offset
    lead = 39 if name.startswith("fore") else 27
    x = travel(plant_frame) + hip + lead
    if phase <= .35:
        return x, 5
    u = (phase - .35) / .65
    return x + period * SPEED / FPS * smooth(u), 5 + 36 * math.sin(math.pi * u) ** 1.2


def stop_foot(frame, leg):
    name, _, _, _, _, _, stand, _ = leg
    start_x, start_y = sprint_foot(BRAKE, leg)
    final_x = travel(HALT) + stand
    timing = {"fore-near": (51, 62, 70, 115), "fore-far": (53, 64, 70, 87),
              "hind-near": (59, 59, 59, -64), "hind-far": (62, 62, 62, -30)}
    plant, pickup, settle, brake_x = timing[name]
    brake_x += travel(HALT)
    if frame <= plant:
        u = (frame - BRAKE) / (plant - BRAKE)
        return mix(start_x, brake_x, smooth(u)), mix(start_y, 5, smooth(u)) + 19 * math.sin(math.pi * u)
    if frame <= pickup:
        return brake_x, 5
    if frame < settle:
        u = (frame - pickup) / (settle - pickup)
        return mix(brake_x, final_x, smooth(u)), 5 + 10 * math.sin(math.pi * u)
    return final_x, 5


def angles(dx, dy, upper, lower, direction):
    dist = max(1, min(math.hypot(dx, dy), upper + lower - .4))
    base = math.atan2(dy, dx)
    bend = math.acos(max(-1, min(1, (dist * dist - upper * upper - lower * lower) / (2 * upper * lower)))) * direction
    shoulder = base - math.atan2(lower * math.sin(bend), upper + lower * math.cos(bend))
    return math.degrees(shoulder), math.degrees(bend)


def pose(frame, moving=True):
    phase = 2 * math.pi * frame / 13
    sprint = 1 - smooth((frame - BRAKE) / 10)
    body_y = (92 + 9 * math.cos(phase - .55)) * sprint + curve(
        [(45, 89), (52, 72), (59, 85), (69, 99), (76, 98), (84, 98)], frame) * (1 - sprint)
    pitch = sprint * (2 + 7 * math.sin(phase - .25)) + (1 - sprint) * curve(
        [(45, 0), (51, -12), (56, -9), (64, 4), (74, -1), (84, 0)], frame)
    root_x = travel(frame) if moving else 0
    offset = curve([(45, 0), (52, 6), (64, -2), (74, 0)], frame) if frame > BRAKE else 0
    result = {
        "root": (root_x, 0, 0),
        "body": (offset, body_y - 90, pitch),
        "head": (0, 0, -pitch * .55 + (1 - sprint) * curve([(45, 0), (52, -7), (59, 6), (74, 0)], frame)),
        "tail": (0, 0, 9 * sprint * math.sin(phase - 1.3) + (1 - sprint) * curve(
            [(45, 0), (52, 13), (58, -17), (66, 8), (75, -3), (84, 0)], frame)),
        "scarf": (0, 0, 12 * sprint * math.sin(phase - 1.8) + (1 - sprint) * curve(
            [(45, 0), (52, -14), (59, 24), (65, 9), (72, 20), (84, 17)], frame)),
    }
    c, s = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    for leg in LEGS:
        name, hx, hy, length1, length2, _, _, _ = leg
        fx, fy = sprint_foot(frame, leg) if frame <= BRAKE else stop_foot(frame, leg)
        wx, wy = fx - travel(frame) - offset, fy - body_y
        dx, dy = c * wx + s * wy - hx, -s * wx + c * wy - hy
        upper, lower = angles(dx, dy, length1, length2, 1 if name.startswith("fore") else -1)
        result[name + "-upper"] = (0, 0, upper)
        result[name + "-paw"] = (0, 0, lower)
    return result


def timeline(frames, moving):
    samples = [pose(frame, moving) for frame in frames]
    tracks = {}
    for name in samples[0]:
        rot = []
        move = []
        previous = 0
        for index, frame in enumerate(frames):
            x, y, angle = samples[index][name]
            angle = previous + (angle - previous + 180) % 360 - 180
            previous = angle
            time = round((frame - frames[0]) / FPS, 7)
            rot.append({"time": time, "angle": round(angle, 4)})
            move.append({"time": time, "x": round(x, 4), "y": round(y, 4)})
        tracks[name] = {"rotate": rot}
        if name in ("root", "body"):
            tracks[name]["translate"] = move
    return {"bones": tracks}


def build(sheet):
    OUT.mkdir(parents=True, exist_ok=True)
    image_dir = OUT / "images"
    image_dir.mkdir(exist_ok=True)
    bounds_file = OUT / "sheet-regions.json"
    with Image.open(sheet).convert("RGBA") as atlas:
        w, h = atlas.size
        bounds = json.loads(bounds_file.read_text()) if bounds_file.exists() else {
            part: (i % 4 * w // 4, i // 4 * h // 2, (i % 4 + 1) * w // 4, (i // 4 + 1) * h // 2)
            for i, part in enumerate(PARTS)}
        art = {}
        for part in PARTS:
            sprite = atlas.crop(bounds[part])
            bbox = sprite.getchannel("A").point(lambda v: 255 if v > 35 else 0).getbbox()
            if not bbox:
                raise ValueError(f"Empty sprite for {part}")
            sprite = sprite.crop(bbox)
            sprite.save(image_dir / f"{part}.png")
            art[part] = sprite.size

    bones = [{"name": "root"}, {"name": "body", "parent": "root", "y": 90},
             {"name": "tail", "parent": "body", "x": -99, "y": 10},
             {"name": "head", "parent": "body", "x": 76, "y": 12},
             {"name": "scarf", "parent": "head", "x": 2, "y": 2}]
    slots, attachments = [], {}

    def region(slot, bone, sprite, x, y, *, size, by="width", rotation=0, color=None):
        width, height = art[sprite]
        scale = size / (width if by == "width" else height)
        slots.append({"name": slot, "bone": bone, "attachment": sprite,
                      **({"color": color} if color else {})})
        attachments[slot] = {sprite: {"path": sprite, "x": x, "y": y,
                                     "width": width, "height": height, "scaleX": scale,
                                     "scaleY": scale, "rotation": rotation}}

    def limb(leg):
        name, x, y, upper, lower, _, _, far = leg
        u, l = name + "-upper", name + "-paw"
        bones.extend([{"name": u, "parent": "body", "x": x, "y": y, "length": upper},
                      {"name": l, "parent": u, "x": upper, "length": lower}])
        prefix = name.split("-")[0]
        tint = "a1a9c3ff" if far else None
        region(u, u, prefix + "-upper", upper * .38, 0, size=upper * 1.62, by="height", rotation=90, color=tint)
        region(l, l, prefix + "-paw", lower * .36, -1, size=lower * 1.37, by="height", rotation=90, color=tint)

    region("tail", "tail", "tail", -91, 27, size=209)
    for leg in LEGS[:2]:
        limb(leg)
    region("body", "body", "body", -5, 17, size=221)
    for leg in LEGS[2:]:
        limb(leg)
    region("scarf", "scarf", "scarf", -71, 3, size=165)
    region("head", "head", "head", 38, 40, size=143)

    # A repeatable in-place stride shares its first/last pose. The one-shot
    # carries actual translation and holds its final pose for 14 frames.
    sprint = timeline(range(0, 14), moving=False)
    for tracks in sprint["bones"].values():
        for keys in tracks.values():
            keys[-1].update({k: v for k, v in keys[0].items() if k != "time"})
    shot = timeline(range(FRAMES + 1), moving=True)
    stop = timeline(range(BRAKE, FRAMES + 1), moving=True)
    for key in stop["bones"]["root"]["translate"]:
        key["x"] = round(key["x"] - travel(BRAKE), 4)
    shot["events"] = [{"time": 1.7, "name": "brake_plant"}, {"time": 2.3333333, "name": "settled"}]
    rig = {"skeleton": {"spine": "3.8.75", "images": (image_dir.resolve()).as_posix() + "/", "fps": FPS},
           "bones": bones, "slots": slots, "skins": [{"name": "default", "attachments": attachments}],
           "events": {"brake_plant": {}, "settled": {}},
           "animations": {"sprint_to_stop": shot, "sprint_loop": sprint, "brake_to_idle": stop}}
    # Match the setup pose to the settled stance, so opening the file shows a
    # coherent character and mixing out of the shot has a useful base pose.
    for bone in bones:
        name = bone["name"]
        x, y, angle = pose(FRAMES)[name]
        if name == "root":
            x = 0
        bone["x"] = bone.get("x", 0) + x
        bone["y"] = bone.get("y", 0) + y
        bone["rotation"] = angle
        for clip in rig["animations"].values():
            tracks = clip["bones"][name]
            for key in tracks["rotate"]:
                key["angle"] = round(key["angle"] - angle, 4)
            for key in tracks.get("translate", []):
                key["x"] = round(key["x"] - x, 4)
                key["y"] = round(key["y"] - y, 4)
    (OUT / "WhiteFox.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    return rig


if __name__ == "__main__":
    build(Path(sys.argv[1]))
