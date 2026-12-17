"""Assemble the fox's existing performances into one centered Spine preview."""

import json

from whitefox_idle import FPS
from whitefox_rear_cleanup import wrap
from whitefox_slow_walk import OUT as SOURCE


OUT = SOURCE.with_name("WhiteFoxPreviewLoop")
CLIP = "preview_all_loop"


def pose_at(clip, frame, names):
    pose = {}
    for name in names:
        track = clip["bones"].get(name, {})
        move = track.get("translate")
        rotate = track.get("rotate")
        x = move[frame]["x"] if move and name != "root" else 0
        y = move[frame]["y"] if move else 0
        pose[name] = (x, y, rotate[frame]["angle"] if rotate else 0)
    return pose


def blend(left, right, progress):
    weight = progress * progress * (3 - 2 * progress)
    pose = {}
    for name, (x, y, angle) in left.items():
        tx, ty, turn = right[name]
        pose[name] = (x + (tx - x) * weight, y + (ty - y) * weight,
                      angle + wrap(turn - angle) * weight)
    return pose


def build():
    data = json.loads((SOURCE / "WhiteFox.json").read_text(encoding="utf-8"))
    animations = data["animations"]
    names = [b["name"] for b in data["bones"]]
    idle, walk, sprint, stop = (animations[name] for name in
                                ("idle", "walk_slow", "sprint_loop", "sprint_to_stop"))
    idle_end = len(idle["bones"]["mid"]["rotate"]) - 1
    walk_period = len(walk["bones"]["mid"]["rotate"]) - 1
    sprint_period = len(sprint["bones"]["mid"]["rotate"]) - 1
    stop_end = len(stop["bones"]["mid"]["rotate"]) - 1
    sequence = [pose_at(idle, frame, names) for frame in range(idle_end + 1)]

    walk_in = 18
    for frame in range(1, 2 * walk_period + 1):
        walking = pose_at(walk, frame % walk_period, names)
        standing = pose_at(idle, frame, names)
        sequence.append(blend(standing, walking, min(1, frame / walk_in)))

    for frame in range(1, sprint_period + 1):
        walking = pose_at(walk, frame % walk_period, names)
        running = pose_at(sprint, frame % sprint_period, names)
        sequence.append(blend(walking, running, frame / sprint_period))
    for frame in range(1, 3 * sprint_period + 1):
        sequence.append(pose_at(sprint, frame % sprint_period, names))

    stop_start = len(sequence) - 1
    for frame in range(1, stop_end + 1):
        running = pose_at(sprint, frame % sprint_period, names)
        braking = pose_at(stop, frame, names)
        sequence.append(blend(running, braking, min(1, frame / 6)))
    sequence.extend([sequence[0]] * 5)

    tracks = {}
    for name in names:
        rotations, translations = [], []
        last_angle = 0
        for frame, pose in enumerate(sequence):
            x, y, angle = pose[name]
            last_angle += wrap(angle - last_angle)
            time = round(frame / FPS, 7)
            rotations.append({"time": time, "angle": round(last_angle, 6)})
            translations.append({"time": time, "x": round(x, 6), "y": round(y, 6)})
        track = {}
        if any(key["angle"] for key in rotations):
            track["rotate"] = rotations
        if any(key["x"] or key["y"] for key in translations):
            track["translate"] = translations
        if track:
            tracks[name] = track

    # Use the same head and scarf attachments across the reel, including the idle blinks.
    slots = idle["slots"]
    events = [{**key, "time": round(stop_start / FPS + key["time"], 7)}
              for key in stop["events"]]
    animations[CLIP] = {"bones": tracks, "slots": slots, "events": events}
    OUT.mkdir(exist_ok=True)
    (OUT / "WhiteFox.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    settings = json.loads((SOURCE / "walk-settings.json").read_text(encoding="utf-8"))
    settings.update(animation=CLIP, fps=15, maxBounds=True)
    (OUT / "preview-settings.json").write_text(json.dumps(settings), encoding="utf-8")


if __name__ == "__main__":
    build()
