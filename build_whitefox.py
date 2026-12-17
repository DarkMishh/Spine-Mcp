"""Build a Spine 3.8 weighted mesh rig without modifying source raster pixels."""
from pathlib import Path
import json
import math
import shutil
import struct

BASE = Path(__file__).resolve().parent
OUT = BASE / "workspace" / "WhiteFox"
SOURCE = Path("C:/Users/spellenx/Downloads/WhiteFox.png")
SCALE = 0.35
GROUND = 865


def world(p):
    return ((p[0] - 1000) * SCALE, (GROUND - p[1]) * SCALE)


def inside(p, poly):
    x, y = p
    hit = False
    for i, a in enumerate(poly):
        b = poly[i - 1]
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            hit = not hit
    return hit


def clamp(v):
    return max(0, min(1, v))


def smooth(v):
    t = clamp(v)
    return t * t * (3 - 2 * t)


def polygon_distance(p, poly):
    distance = float("inf")
    for i, a in enumerate(poly):
        b = poly[i - 1]
        vx, vy = b[0] - a[0], b[1] - a[1]
        t = clamp(((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / (vx * vx + vy * vy))
        distance = min(distance, math.dist(p, (a[0] + t * vx, a[1] + t * vy)))
    return distance if inside(p, poly) else -distance


bones = []
bind = {}


def bone(name, parent, point, angle=0, length=0, color="b9dceaff"):
    wx, wy = world(point)
    if parent:
        px, py, pa = bind[parent]
        dx, dy = wx - px, wy - py
        a = math.radians(pa)
        x, y = dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a)
        rotation = angle - pa
    else:
        x, y, rotation = wx, wy, angle
    b = {"name": name, "x": round(x, 5), "y": round(y, 5), "rotation": round(rotation, 5),
         "length": round(length * SCALE, 5), "color": color}
    if parent:
        b["parent"] = parent
    bones.append(b)
    bind[name] = (wx, wy, angle)


def chain(names, parent, points, color):
    for i, name in enumerate(names):
        p, q = points[i], points[i + 1]
        angle = math.degrees(math.atan2(p[1] - q[1], q[0] - p[0]))
        bone(name, parent, p, angle, math.dist(p, q), color)
        parent = name


bone("root", None, (1000, GROUND))
bone("motion", "root", (1000, 565), length=100, color="fff099ff")
bone("pelvis", "motion", (930, 575), length=160)
bone("chest", "pelvis", (1220, 560), length=130)
bone("head", "chest", (1300, 425), length=220, color="d4baffff")
bone("ear-near", "head", (1270, 170), 110, 140, "d4baffff")
bone("ear-far", "head", (1420, 150), 105, 120, "d4baffff")
chain(["tail-base", "tail-mid", "tail-tip"], "pelvis", [(765, 555), (570, 520), (365, 380), (140, 310)], "65e5edff")
chain(["scarf-base", "scarf-mid", "scarf-tip"], "chest", [(1220, 425), (1080, 430), (890, 340), (680, 300)], "f77867ff")

legs = {
    "hind-far": {"parent": "pelvis", "p": [(900, 575), (760, 655), (600, 735)],
                 "poly": [(775, 557), (965, 560), (910, 665), (742, 704), (663, 785), (550, 780), (545, 694), (681, 629)]},
    "front-far": {"parent": "chest", "p": [(1290, 565), (1460, 590), (1640, 560)],
                  "poly": [(1280, 510), (1400, 520), (1520, 515), (1730, 488), (1740, 625), (1530, 653), (1390, 625), (1290, 600)]},
    "hind-near": {"parent": "pelvis", "p": [(985, 610), (910, 727), (737, 827)],
                  "poly": [(875, 574), (1060, 595), (1045, 692), (976, 740), (832, 808), (794, 877), (682, 885), (677, 775), (773, 700), (833, 650)]},
    "front-near": {"parent": "chest", "p": [(1270, 585), (1400, 675), (1550, 731)],
                   "poly": [(1210, 545), (1335, 556), (1423, 625), (1525, 665), (1620, 694), (1623, 790), (1524, 800), (1457, 737), (1340, 710), (1230, 650)]},
}
for name, leg in legs.items():
    p, q, r = leg["p"]
    chain([name + "-upper", name + "-lower"], leg["parent"], [p, q, r], "e7b66bff")
    angle = math.degrees(math.atan2(q[1] - r[1], r[0] - q[0]))
    bone(name + "-paw", name + "-lower", r, angle, 65, "e7b66bff")

scarfpoly = [(600, 175), (1010, 180), (1140, 350), (1240, 380), (1290, 425), (1235, 490),
             (1105, 485), (993, 451), (923, 427), (832, 418), (730, 449), (613, 425)]
tailpoly = [(0, 85), (535, 85), (635, 400), (785, 512), (765, 588), (627, 654), (495, 712), (0, 710)]
headpoly = [(1090, 0), (1774, 0), (1774, 430), (1510, 490), (1350, 510), (1230, 430), (1110, 372)]


def weights(p):
    x, y = p
    if inside(p, scarfpoly):
        # Tip lags behind two driven scarf joints.
        if x < 900:
            t = smooth((900 - x) / 210)
            return {"scarf-mid": 1 - t, "scarf-tip": t}
        t = smooth((1150 - x) / 230)
        return {"scarf-base": 1 - t, "scarf-mid": t}
    if inside(p, headpoly):
        if y < 190:
            ear = "ear-near" if x < 1355 else "ear-far"
            t = 0.65 * smooth((205 - y) / 140)
            return {"head": 1 - t, ear: t}
        t = smooth((485 - y) / 100)
        return {"chest": 1 - t, "head": t}
    if inside(p, tailpoly):
        if x < 450:
            t = smooth((450 - x) / 270)
            return {"tail-mid": 1 - t, "tail-tip": t}
        if x < 650:
            t = smooth((650 - x) / 240)
            return {"tail-base": 1 - t, "tail-mid": t}
        t = smooth((790 - x) / 145)
        return {"pelvis": 1 - t, "tail-base": t}
    # Compose feathered regions continuously, with near limbs over far limbs.
    chest_mix = smooth((x - 940) / 300)
    result = {"pelvis": 1 - chest_mix, "chest": chest_mix}
    for name in ["hind-far", "front-far", "hind-near", "front-near"]:
        leg = legs[name]
        border = polygon_distance(p, leg["poly"])
        if border <= -55:
            continue
        limb_strength = smooth((border + 55) / 40)
        a, b, c = leg["p"]
        d = math.dist(p, a)
        root_mix = 1 - smooth((d - 25) / 95)
        vx, vy = c[0] - a[0], c[1] - a[1]
        progress = ((x - a[0]) * vx + (y - a[1]) * vy) / (vx * vx + vy * vy)
        lower_mix = smooth((progress - 0.32) / 0.42)
        paw_mix = smooth((progress - 0.84) / 0.22) * 0.55
        limb_weights = {leg["parent"]: root_mix,
                name + "-upper": (1 - root_mix) * (1 - lower_mix),
                name + "-lower": (1 - root_mix) * lower_mix * (1 - paw_mix),
                name + "-paw": (1 - root_mix) * lower_mix * paw_mix}
        result = {key: weight * (1 - limb_strength) for key, weight in result.items()}
        for key, weight in limb_weights.items():
            result[key] = result.get(key, 0) + weight * limb_strength
    return result


def mesh(width, height):
    # A rectangular texture mesh preserves the complete source in setup pose.
    # Clockwise perimeter vertices come first, followed by the interior lattice.
    nx, ny = 60, 30
    grid = [(i, 0) for i in range(nx + 1)] + [(nx, j) for j in range(1, ny + 1)]
    grid += [(i, ny) for i in range(nx - 1, -1, -1)] + [(0, j) for j in range(ny - 1, 0, -1)]
    hull = len(grid)
    grid += [(i, j) for j in range(1, ny) for i in range(1, nx)]
    lookup = {p: i for i, p in enumerate(grid)}
    indices = {b["name"]: i for i, b in enumerate(bones)}
    uvs, vertices, tris, edges = [], [], [], []
    max_bind_error = 0
    for i, j in grid:
        x, y = width * i / nx, height * j / ny
        uvs.extend([round(x / width, 7), round(y / height, 7)])
        wx, wy = world((x, y))
        w = {k: v for k, v in weights((x, y)).items() if v > 0.00001}
        total = sum(w.values())
        vertices.append(len(w))
        reconstructed = [0, 0]
        for name, v in w.items():
            bx, by, angle = bind[name]
            a = math.radians(angle)
            dx, dy = wx - bx, wy - by
            lx, ly = dx * math.cos(a) + dy * math.sin(a), -dx * math.sin(a) + dy * math.cos(a)
            v /= total
            vertices.extend([indices[name], round(lx, 5), round(ly, 5), round(v, 8)])
            reconstructed[0] += (bx + lx * math.cos(a) - ly * math.sin(a)) * v
            reconstructed[1] += (by + lx * math.sin(a) + ly * math.cos(a)) * v
        max_bind_error = max(max_bind_error, math.dist((wx, wy), reconstructed))
    for j in range(ny):
        for i in range(nx):
            a, b, c, d = [lookup[p] for p in [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]]
            tris.extend([a, b, d, b, c, d] if (i + j) % 2 else [a, b, c, a, c, d])
    for i in range(hull):
        edges.extend([i * 2, ((i + 1) % hull) * 2])
    return {"type": "mesh", "path": "WhiteFox", "uvs": uvs, "triangles": tris,
            "vertices": vertices, "hull": hull, "edges": edges, "width": width, "height": height}, max_bind_error


def animation():
    duration = 0.64
    tracks = {}
    def keys(name, timeline, values, axis="angle", shift=0):
        vals = values[:-1]
        vals = vals[shift:] + vals[:shift]
        vals += vals[:1]
        tracks.setdefault(name, {})[timeline] = [
            {"time": round(i * duration / 8, 6), axis: v, **({"curve": 0.32, "c2": 0, "c3": 0.68, "c4": 1} if i < 8 else {})}
            for i, v in enumerate(vals)]
    tracks["motion"] = {"translate": [
        {"time": round(i * duration / 8, 6), "x": 0, "y": y,
         **({"curve": 0.33, "c2": 0, "c3": 0.67, "c4": 1} if i < 8 else {})}
        for i, y in enumerate([7, -9, -3, 12, 24, 18, 5, 0, 7])],
        "scale": [{"time": round(i * duration / 8, 6), "x": x, "y": y}
                  for i, (x, y) in enumerate([(1, 1), (1.015, .975), (1.01, .99), (1, 1.01),
                                            (.99, 1.025), (.995, 1.015), (1, 1), (1.005, .99), (1, 1)])]}
    keys("pelvis", "rotate", [0, -2, -3, 0, 3, 4, 2, -1, 0])
    keys("chest", "rotate", [0, -2, 0, 3, 1, -1, -3, -1, 0])
    keys("head", "rotate", [0, 3, 3, 0, -3, -4, -1, 1, 0])
    keys("ear-near", "rotate", [0, -4, -7, -2, 4, 7, 4, 1, 0])
    keys("ear-far", "rotate", [0, -2, -4, -1, 3, 4, 2, 1, 0])
    # Staggered quadruped limbs: reach, landing, push-off, folded recovery, flight.
    for name, shift in [("front-near", 0), ("front-far", 1)]:
        amplitude = 1 if name == "front-near" else .65
        keys(name + "-upper", "rotate", [v * amplitude for v in [-7, -28, -45, -25, 16, 34, 22, 6, -7]], shift=shift)
        keys(name + "-lower", "rotate", [0, -5, -18, -45, -60, -50, -24, -8, 0], shift=shift)
        keys(name + "-paw", "rotate", [0, -7, -16, -12, 8, 12, 4, 0, 0], shift=shift)
    for name, shift in [("hind-near", 0), ("hind-far", 1)]:
        keys(name + "-upper", "rotate", [0, 13, 31, 43, 21, -7, -24, -14, 0], shift=shift)
        keys(name + "-lower", "rotate", [0, -17, -37, -29, -5, 15, 20, 8, 0], shift=shift)
        keys(name + "-paw", "rotate", [0, 5, 13, 9, -4, -10, -5, 0, 0], shift=shift)
    for name, amp, shift in [("tail-base", 4, 0), ("tail-mid", 6, 1), ("tail-tip", 7, 2),
                             ("scarf-base", 5, 0), ("scarf-mid", 8, 1), ("scarf-tip", 10, 2)]:
        keys(name, "rotate", [0, -amp * .7, -amp, -amp * .7, 0, amp * .7, amp, amp * .7, 0], shift=shift)
    return {"bones": tracks, "events": [{"time": .08, "name": "footstep_front"}, {"time": .4, "name": "footstep_hind"}]}


def build():
    with SOURCE.open("rb") as f:
        header = f.read(26)
    width, height = struct.unpack(">II", header[16:24])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "images").mkdir(exist_ok=True)
    image = OUT / "images/WhiteFox.png"
    if not image.exists():
        shutil.copyfile(SOURCE, image)
    attachment, error = mesh(width, height)
    data = {"skeleton": {"spine": "3.8.75", "images": (OUT / "images").as_posix() + "/", "fps": 30,
                         "x": -350, "y": -7.7, "width": width * SCALE, "height": height * SCALE},
            "bones": bones, "slots": [{"name": "fox-mesh", "bone": "root", "attachment": "WhiteFox"}],
            "skins": [{"name": "default", "attachments": {"fox-mesh": {"WhiteFox": attachment}}}],
            "events": {"footstep_front": {}, "footstep_hind": {}}, "animations": {}}
    (OUT / "rig-payload.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    (OUT / "run-payload.json").write_text(json.dumps(animation(), separators=(",", ":")), encoding="utf-8")
    print(json.dumps({"bones": len(bones), "vertices": len(attachment["uvs"]) // 2,
                      "triangles": len(attachment["triangles"]) // 3, "bind_pose_error": error, "output": str(OUT)}))


if __name__ == "__main__":
    build()
