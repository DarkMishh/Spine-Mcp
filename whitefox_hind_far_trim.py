"""Trim the stray silhouette on the far hind-leg attachment in UV space."""

import json
from collections import defaultdict

from whitefox_idle_actions import OUT as SOURCE


OUT = SOURCE.with_name("WhiteFoxHindFarTrim")
PROFILE = [(0, 0), (248, 0), (270, 16), (292, 22), (319, 30),
           (343, 38), (367, 38), (417, 38)]


def trim_at(y, profile):
    for (start, left), (end, right) in zip(profile, profile[1:]):
        if y <= end:
            return left + (right - left) * (y - start) / (end - start)
    return profile[-1][1]


def influences_at(point, triangles, original_uvs, original_weights):
    x, y = point
    for i, j, k in triangles:
        ax, ay = original_uvs[i]
        bx, by = original_uvs[j]
        cx, cy = original_uvs[k]
        area = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(area) < 1e-12:
            continue
        a = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / area
        b = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / area
        c = 1 - a - b
        if min(a, b, c) < -1e-8:
            continue
        blended = defaultdict(lambda: [0.0, 0.0, 0.0])
        for index, factor in zip((i, j, k), (a, b, c)):
            for bone, lx, ly, weight in original_weights[index]:
                contribution = factor * weight
                if contribution > 1e-10:
                    total = blended[bone]
                    total[0] += lx * contribution
                    total[1] += ly * contribution
                    total[2] += contribution
        return [(bone, lx / w, ly / w, w) for bone, (lx, ly, w) in blended.items()]
    raise ValueError(f"Trim point outside the source mesh: {point}")


def trim_mesh(mesh, profile=PROFILE, *, right_edge=False, strip_width=.2):
    uvs = list(zip(mesh["uvs"][::2], mesh["uvs"][1::2]))
    triangles = list(zip(mesh["triangles"][::3], mesh["triangles"][1::3], mesh["triangles"][2::3]))
    weights = []
    flat = iter(mesh["vertices"])
    for count in flat:
        weights.append([tuple(next(flat) for _ in range(4)) for _ in range(count)])

    # Move the outside edge and sample the original mesh weights at the new UVs.
    trimmed_uvs = []
    trimmed_weights = []
    for index, (u, v) in enumerate(uvs):
        edge = trim_at(v * mesh["height"], profile) / mesh["width"]
        distance = 1 - u if right_edge else u
        offset = edge * max(0, 1 - distance / strip_width)
        point = (u - offset if right_edge else u + offset, v)
        trimmed_uvs.extend(point)
        row = influences_at(point, triangles, uvs, weights) if offset else weights[index]
        trimmed_weights.append(len(row))
        for influence in row:
            trimmed_weights.extend(influence)
    mesh["uvs"] = trimmed_uvs
    mesh["vertices"] = trimmed_weights


if __name__ == "__main__":
    data = json.loads((SOURCE / "WhiteFox.json").read_text(encoding="utf-8"))
    trim_mesh(data["skins"][0]["attachments"]["hind-far"]["hind-far"])
    OUT.mkdir(exist_ok=True)
    (OUT / "WhiteFox.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
