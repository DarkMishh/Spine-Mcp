"""Build an in-place, four-beat walk with separate stance and swing phases."""

import json
import math

from whitefox_fore_far_merge import OUT as SOURCE
from whitefox_gallop import LEGS, rotate
from whitefox_idle import FPS
from whitefox_idle_actions import solve
from whitefox_rear_cleanup import relative, transforms, wrap


OUT = SOURCE.with_name("WhiteFoxSlowWalk")
CLIP = "walk_slow"
DURATION = 1.6
STANCE = .70
SPEED = 55.0  # World units per second for a game controller moving this in-place cycle.
CONTACTS = {"hind-near": 0, "fore-near": .25, "hind-far": .5, "fore-far": .75}


def paw_motion(phase, height):
    travel = SPEED * DURATION * STANCE
    if phase < STANCE:
        return travel / 2 - SPEED * DURATION * phase, 0, 0

    swing = (phase - STANCE) / (1 - STANCE)
    ease = swing * swing * (3 - 2 * swing)
    # Match the stance velocity at both ends of swing for quiet lift and contact.
    tangent = -SPEED * DURATION * (1 - STANCE)
    x = travel * (ease - .5) + tangent * swing * (1 - swing) * (1 - 2 * swing)
    y = height * math.sin(math.pi * swing) ** 2
    pitch = -10 * math.sin(math.tau * swing)
    return x, y, pitch


def walk_pose(phase, bones, base, rest):
    beat = math.tau * phase
    half = 2 * beat
    offsets = {
        "mid": (1.1 * math.sin(half), -7 + 1.55 * math.cos(half), 1.2 * math.sin(half - .45)),
        "pelvis": (1.2 * math.sin(beat), .9 * math.sin(half + .45), 2.4 * math.sin(beat - .2)),
        "chest": (1.3 * math.sin(beat - .7), .85 * math.sin(half - .9), 1.65 * math.sin(beat + 1.1)),
        "head": (.6 * math.sin(half - 1.2), .65 * math.sin(half - 1.0), -2.1 * math.sin(half - .5)),
        "tail": (0, 0, 4.4 * math.sin(beat - 1.25) + 1.2 * math.sin(half - 1.3)),
        "ribbon-anchor": (0, 0, 3.5 * math.sin(beat - .9) + 1.5 * math.sin(half - 1.2)),
        "idle-scarf-tip": (0, 0, 5.1 * math.sin(beat - 1.65) + 1.4 * math.sin(half - 1.95)),
        "idle-ear-near": (0, 0, 2.1 * math.sin(half - 1.15)),
        "idle-ear-far": (0, 0, 1.7 * math.sin(half - 1.6)),
    }
    pose = base.copy()
    for name, offset in offsets.items():
        pose[name] = tuple(b + delta for b, delta in zip(base[name], offset))
    live = transforms(bones, pose)

    for leg, contact in CONTACTS.items():
        parent = LEGS[leg][0]
        is_front = leg.startswith("fore")
        dx, dy, pitch = paw_motion((phase - contact) % 1, 15 if is_front else 13)
        center = 4 if is_front else 9
        for prefix in ("", "art-"):
            chain = [f"{prefix}{leg}-{joint}" for joint in ("upper", "lower", "toe")]
            upper, lower, toe = [rest[name] for name in chain]
            px, py, pa = rest[parent]
            cx, cy, ca = live[parent]
            hx, hy = rotate(upper[0] - px, upper[1] - py, ca - pa)
            hip = (cx + hx, cy + hy)
            target = (toe[0] + dx + center, toe[1] + dy)
            bend = 1 if wrap(lower[2] - upper[2]) > 0 else -1
            l1 = math.dist(upper[:2], lower[:2])
            l2 = math.dist(lower[:2], toe[:2])
            solved = solve(hip, target, l1, l2, bend, toe[2] + pitch)
            follows = live["root"] if prefix else live[parent]
            for name, absolute in zip(chain, solved):
                pose[name] = relative(absolute, follows)
                if not prefix:
                    follows = absolute
    return pose


def build():
    data = json.loads((SOURCE / "WhiteFox.json").read_text(encoding="utf-8"))
    bones = data["bones"]
    base = {b["name"]: (b.get("x", 0), b.get("y", 0), b.get("rotation", 0)) for b in bones}
    rest = transforms(bones, base)
    count = round(DURATION * FPS)
    poses = [walk_pose(i / count, bones, base, rest) for i in range(count)]
    poses.append(poses[0])
    tracks = {}
    for name, (bx, by, ba) in base.items():
        translation, rotation = [], []
        for i, pose in enumerate(poses):
            x, y, angle = pose[name]
            time = round(i / FPS, 7)
            translation.append({"time": time, "x": round(x - bx, 6), "y": round(y - by, 6)})
            rotation.append({"time": time, "angle": round(wrap(angle - ba), 6)})
        track = {}
        if any(k["x"] or k["y"] for k in translation):
            track["translate"] = translation
        if any(k["angle"] for k in rotation):
            track["rotate"] = rotation
        if track:
            tracks[name] = track
    idle_slots = data["animations"]["idle"]["slots"]
    slots = {name: {"attachment": [track["attachment"][0]]} for name, track in idle_slots.items()}
    data["animations"][CLIP] = {"bones": tracks, "slots": slots}
    OUT.mkdir(exist_ok=True)
    (OUT / "WhiteFox.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    settings = json.loads((SOURCE / "idle-settings.json").read_text(encoding="utf-8"))
    settings.update(animation=CLIP, fps=30)
    (OUT / "walk-settings.json").write_text(json.dumps(settings), encoding="utf-8")


if __name__ == "__main__":
    build()
