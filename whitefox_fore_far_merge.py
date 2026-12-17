"""Fit the far front leg's mesh to one shin and paw silhouette."""

import json

from whitefox_hind_far_trim import OUT as SOURCE, trim_mesh


OUT = SOURCE.with_name("WhiteFoxFrontFarMerge")
# Right contour in source pixels. Follow the shin through the overlap and round the toe.
CONTOUR = [(0, 187), (145, 187), (165.6, 132), (186.3, 107), (207, 94),
           (227.7, 83), (248.4, 78), (269.1, 73), (289.8, 68), (310.5, 66),
           (331.2, 68), (351.9, 73), (372.6, 87), (393.3, 101), (414, 93)]


if __name__ == "__main__":
    data = json.loads((SOURCE / "WhiteFox.json").read_text(encoding="utf-8"))
    mesh = data["skins"][0]["attachments"]["fore-far"]["fore-far"]
    if (mesh["width"], mesh["height"]) != (187, 414):
        raise ValueError("The far front leg texture no longer matches the contour")
    profile = [(y, mesh["width"] - x) for y, x in CONTOUR]
    trim_mesh(mesh, profile, right_edge=True, strip_width=.92)
    OUT.mkdir(exist_ok=True)
    (OUT / "WhiteFox.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
