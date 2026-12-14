# Spine Animation MCP

Author Spine 3.8 skeleton JSON, build layered rigs from PNGs, and run batch imports, exports and atlas packing through a local MCP server. The server uses the Spine CLI and does not control the live editor.

## Windows setup

Install [uv](https://docs.astral.sh/uv/) and Spine 3.8.75 with its examples. The project requires Python 3.11 or newer. From the repository root, run the following commands, replacing the installation path with the folder containing Spine.com.

```powershell
uv sync --locked
$env:SPINE_INSTALL_DIR = 'C:\Tools\Spine'
.\start-stdio.ps1
```

The stdio process waits for an MCP client. Press Ctrl+C to stop it before running tests. For normal use, let your client launch the server directly.

## Connect a local MCP client

Copy [client-config.example.json](client-config.example.json) to client-config.json, replace both example directories, and merge the server entry into your client's configuration. Set SPINE_INSTALL_DIR in the client because desktop apps may start outside your shell. It defaults to the parent of this repository.

For Codex, add this entry to your config.toml with the same path replacements.

```toml
[mcp_servers.spine-animation]
command = 'C:\Projects\Spine-Mcp\.venv\Scripts\python.exe'
args = ['C:\Projects\Spine-Mcp\server.py', '--transport', 'stdio']

[mcp_servers.spine-animation.env]
SPINE_INSTALL_DIR = 'C:\Tools\Spine'
```

Restart the client and call **spine_status** to verify the installation path. Then call **list_assets** with the examples area.

For local Streamable HTTP, run `./start-http.ps1` and connect to `http://127.0.0.1:8766/mcp`. This endpoint has no authentication. Keep it on loopback.

## Tools

| Tool | Purpose |
| --- | --- |
| `spine_status` | Version, paths and limitations |
| `list_assets` | Workspace or bundled examples |
| `inspect_skeleton` | Bones, slots, skins, animations and structural checks |
| `create_skeleton` | Create a rig with region attachments and optional constraints |
| `write_skeleton` | Save complete authored Spine 3.8 JSON |
| `build_layered_rig` | Compile transparent parts, registered regions and timed attachment swaps from a visual cut plan |
| `set_animation` | Add native bone, slot, event, constraint and deform timelines |
| `create_motion_cycle` | Simple sampled sine cycles, including phase offsets |
| `check_animation_loop` | Bone endpoint comparison |
| `import_project` | Import JSON to a new `.spine` file |
| `export_project` | Export with settings saved by this Spine version |
| `pack_atlas` | Pack a workspace image directory to a new atlas folder |

An `animation_workflow` MCP prompt guides planning and review.

For a single reference image and motion brief, use the `$spine-image-animation` skill
under `skills/spine-image-animation/`. The skill plans parts, pivots, draw order, and
alternate states. The server compiles and cuts PNG files locally. Reconstruct covered
features and draw replacement eye and mouth states when those pixels are absent from
the reference. Keep the imported project beside the generated `images/` folder.
Restart the desktop app after upgrading to discover the new tool.

## Work with your character

Place separated PNG artwork in `workspace/your-character/images/`. Provide the character design, game engine, desired animations, view direction and timing. Alternatively place an existing **3.8 JSON export** in the workspace. Include nonessential data when exporting from Spine for better editor round trips. Binary project files must be exported before JSON inspection.

Example request:

> Inspect my character JSON. Create a one-second idle with breathing and delayed hair sway, preserve the original, check the loop, and import a new Spine project for visual review.

Use parent-first bones and explicit local pivots. Bone translation and rotation timelines are offsets from setup pose, scale keys are multipliers, and times are seconds. Spine 3.8.75 uses numeric `curve` (cx1), `c2` (cy1), `c3` (cx2), and `c4` (cy2) for Bézier easing. A sine cycle is a motion starting point. Contact poses, planted feet, convincing weight, mesh weights and deformation require deliberate authoring and visual iteration.

All authored output is confined to `workspace/`; examples can be read. Existing outputs are refused. Save each revision to a new filename. Relative image paths are resolved by Spine relative to the imported asset/project location; keep JSON and imported projects alongside their image folder, or use an absolute image path for local work. The server preserves image paths when writing revisions.

Export settings must be saved using **Export > Save** in this version of Spine and placed in the workspace. CLI settings differ by version, so the bridge does not assume current-version `-e json` shortcuts work on 3.8.75. Atlas packing uses defaults and rejects `pack.json` overrides. CLI calls have a two-minute timeout and return diagnostic output. A failed operation may leave partial output; retry with a new path after diagnosing it.

Use a game runtime compatible with the authored Spine 3.8 data. Changing the `spine` metadata string does not convert newer data. Original project editor-only information may be lost in export/import round trips. See [Spine CLI](https://en.esotericsoftware.com/spine-command-line-interface) and [JSON format](https://en.esotericsoftware.com/spine-json-format).

Override install/work paths with `SPINE_INSTALL_DIR` and `SPINE_WORKSPACE` before starting. Only point these at directories you intend to grant the client access to.

## Verification

```powershell
./.venv/Scripts/python.exe test_server.py
./.venv/Scripts/python.exe test_http.py
```

Tests cover source preservation, loop closure, invalid references/versions/times, path traversal, overwrite refusal, nonfinite numbers, subprocess argument handling, bundled JSON compatibility and a real MCP stdio handshake/tool calls. Structural validation is not a complete JSON schema or runtime validation for meshes, deforms and all advanced timelines. Review imported output in Spine before shipping.
