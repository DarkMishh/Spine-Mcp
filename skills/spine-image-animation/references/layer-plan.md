# Layer plan for Spine MCP

Call `build_layered_rig` with `output_directory`, `root`, `scale`, `bones`, `layers`, and `clips`. The tool writes `rig.json` and `images/` together. All input paths are under the MCP workspace or bundled example assets.

- Canvas coordinates are measured from the top left, X right, Y down. The compiler converts to Spine's Y-up coordinates. A bone `pivot` is in canvas pixels. Supply parent bones before children. The implicit `root` bone sits at the supplied canvas point.
- Each layer is one draw-ordered slot. Put the head base behind the features, and eyelids or lashes over anything they should cover. Leave the setup state null to hide a slot. Each sprite is a PNG or an optional polygon cut from one. Polygon points are in pixels local to that PNG. Set `origin` to the PNG's top-left position on the shared canvas, or omit it for full-canvas art. The compiler preserves attachment alignment when trimming transparency.
- Cut art must overlap any intended joint that would otherwise open a hole. A moving feature lifted from the same unchanged base will leave a duplicate underneath. For a closed eye with a separate iris, key the iris to hidden or cover it with opaque lid artwork. A mouth state needs the correct surrounding fill or a clean base, especially when exposing teeth or the mouth interior.
- Key the first pose at frame zero. Each clip defines a duration in frames and an FPS. A looping swap track closes back to its initial state. Mouth states may stay in place through the end of a non-looping clip. Pass slot names as keys in `swaps`.
- Use `inspect_skeleton` with `include_data=true` when composing an existing clip. For 3.8.75, cubic easing uses numeric `curve` (cx1), `c2` (cy1), `c3` (cx2), `c4` (cy2) on a non-final key. Rotation and translation are offsets, scale is a multiplier, and native animation time is seconds.

Example for an eye layer with artwork already registered to a shared canvas:

```json
{
  "output_directory": "fox/face-v1",
  "root": [500, 750],
  "scale": 0.5,
  "bones": [{"name": "head", "pivot": [500, 600]}],
  "layers": [
    {"name": "base", "bone": "head", "setup": "clean",
     "sprites": [{"name": "clean", "source": "fox/input/head-clean.png"}]},
    {"name": "eye", "bone": "head", "setup": "open", "sprites": [
      {"name": "open", "source": "fox/input/eye-open.png", "origin": [540, 396]},
      {"name": "half", "source": "fox/input/eye-half.png", "origin": [540, 396]},
      {"name": "closed", "source": "fox/input/eye-closed.png", "origin": [540, 396]}
    ]}
  ],
  "clips": [{"name": "blink", "frames": 60, "fps": 30, "swaps": {
    "eye": [{"frame": 0, "sprite": "open"}, {"frame": 23, "sprite": "half"},
            {"frame": 24, "sprite": "closed"}, {"frame": 26, "sprite": "half"},
            {"frame": 28, "sprite": "open"}]
  }}]
}
```
