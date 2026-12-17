"""Polish rear-leg and rear-back motion in the sprint-to-stop clip only."""
import json
import math
from pathlib import Path

from whitefox_gallop import LEGS, angles, rotate, smooth

WORK = Path(__file__).resolve().parent / "workspace"
SOURCE = WORK / "WhiteFoxRegistered"
OUT = WORK / "WhiteFoxRearCleanup"
CLIP = "sprint_to_stop"


def clamp(value, low, high):
    return min(high, max(low, value))


def transforms(bones, local):
    result = {}
    for bone in bones:
        n = bone["name"]
        x, y, angle = local[n]
        if parent := bone.get("parent"):
            px, py, pa = result[parent]
            x, y = rotate(x, y, pa)
            x, y, angle = x + px, y + py, angle + pa
        result[n] = (x, y, angle)
    return result


def relative(child, parent):
    x, y, angle = child
    px, py, pa = parent
    x, y = rotate(x - px, y - py, -pa)
    return x, y, angle - pa


def protect_angle(angle, center, limit, weight):
    offset = (angle - center + 180) % 360 - 180
    return center + offset + (clamp(offset, -limit, limit) - offset) * weight


def build():
    data = json.loads((SOURCE / "WhiteFox.json").read_text())
    bones = data["bones"]
    base = {b["name"]: (b.get("x", 0), b.get("y", 0), b.get("rotation", 0)) for b in bones}
    clip = data["animations"][CLIP]
    old = clip["bones"]
    timeline = old["root"]["rotate"]
    edited = {n: {"translate": [], "rotate": []} for n in ("mid", "pelvis", "chest", "tail")}
    plan = json.loads((SOURCE / "cut-plan.json").read_text())
    for leg in ("hind-near", "hind-far"):
        edited.update({f"{prefix}{leg}-{part}": {"translate": [], "rotate": []}
                       for prefix in ("", "art-") for part in ("upper", "lower", "toe")})
    setup = transforms(bones, base)
    prev = {}

    for f, time in enumerate(timeline):
        local = {}
        for n, (x, y, a) in base.items():
            track = old[n]
            t = track.get("translate")
            local[n] = (x + (t[f]["x"] if t else 0), y + (t[f]["y"] if t else 0),
                        a + track["rotate"][f]["angle"])
        before = transforms(bones, local)
        root = before["root"]
        # Damp the bend through the middle and hips. Compensate the chest and
        # tail in local space so their existing world motion is preserved.
        mx, my, ma = before["mid"]
        mid = (mx, my, ma * .58)
        local["mid"] = relative(mid, root)
        px, py, pa = before["pelvis"]
        pelvis = (px, py, pa * .50)
        local["pelvis"] = relative(pelvis, mid)
        local["chest"] = relative(before["chest"], mid)
        local["tail"] = relative(before["tail"], pelvis)

        for leg in ("hind-near", "hind-far"):
            joints = plan["parts"][leg]["joints"]
            # Visit both the editable chain and the artwork chain so the
            # displayed controls agree with the rendered limb.
            for prefix in ("", "art-"):
                u, l, t = (f"{prefix}{leg}-{part}" for part in ("upper", "lower", "toe"))
                hx, hy, _ = before[u]
                dx, dy = rotate(hx - px, hy - py, pelvis[2] - pa)
                hip = (px + dx, py + dy)
                tx, ty, toe_angle = before[t]
                lift = max(0, ty - setup[t][1])
                weight = smooth(lift / 24)
                # Keep the planted foot fixed. During swing, round off the
                # reach behind the rump and bring high paws below the back.
                incoming_angle = -113 + wrap(before[u][2] + 113)
                rollover = smooth((-152 - incoming_angle) / 29) * weight
                back_reach = hip[0] - (84 - 34 * rollover)
                tx += max(0, back_reach - tx) * .72 * weight
                ty -= min(16, max(0, ty - (hip[1] - 27))) * weight
                ty -= max(0, ty - (hip[1] - 54)) * rollover
                toe_angle = protect_angle(toe_angle, 0, 66, weight)
                if prefix:
                    l1 = math.dist(joints[0], joints[1]) * plan["scale"]
                    l2 = math.dist(joints[1], joints[2]) * plan["scale"]
                    direction = -1 if wrap(setup[l][2] - setup[u][2]) < 0 else 1
                else:
                    l1, l2, direction = LEGS[leg][3:6]
                stretch = max(1, (math.hypot(tx - hip[0], ty - hip[1]) + .5) / (l1 + l2))
                upper, bend = angles(tx - hip[0], ty - hip[1], l1*stretch, l2*stretch, direction)
                # Keep the knee below the hip on the gather and braking beats.
                upper = protect_angle(upper, -113, 46, weight)
                kx, ky = rotate(l1*stretch, 0, upper)
                knee = (hip[0] + kx, hip[1] + ky)
                lower = math.degrees(math.atan2(ty - knee[1], tx - knee[0]))
                if math.hypot(ty - knee[1], tx - knee[0]) < 1e-4:
                    lower = upper + bend
                upper_pose = (*hip, upper)
                lower_pose = (*knee, lower)
                toe_pose = (tx, ty, toe_angle)
                if prefix:
                    for n, p in [(u, upper_pose), (l, lower_pose), (t, toe_pose)]:
                        local[n] = relative(p, root)
                else:
                    local[u] = relative(upper_pose, pelvis)
                    local[l] = relative(lower_pose, upper_pose)
                    local[t] = relative(toe_pose, lower_pose)

        # Keep the original ending stance exactly once the motion has settled.
        if f >= 73:
            release = smooth((f - 73) / (len(timeline) - 1 - 73))
            for n in edited:
                track = old[n]
                t = track.get("translate")
                x, y, angle = base[n]
                original = (x + (t[f]["x"] if t else 0), y + (t[f]["y"] if t else 0),
                            angle + track["rotate"][f]["angle"])
                cx, cy, ca = local[n]
                local[n] = (cx + (original[0] - cx)*release, cy + (original[1] - cy)*release,
                            ca + wrap(original[2] - ca)*release)

        for n, track in edited.items():
            x, y, a = local[n]
            bx, by, ba = base[n]
            previous = prev.get(n, 0)
            angle = previous + wrap(a - ba - previous)
            prev[n] = angle
            track["translate"].append({"time": time["time"], "x": round(x - bx, 6), "y": round(y - by, 6)})
            track["rotate"].append({"time": time["time"], "angle": round(angle, 6)})
    old.update(edited)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "WhiteFox.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


def wrap(angle):
    return (angle + 180) % 360 - 180


if __name__ == "__main__":
    build()
