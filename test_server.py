"""Safety/authoring regressions plus real MCP protocol smoke test."""
import asyncio
import argparse
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from PIL import Image
import server


class AuthoringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=server.BASE)
        self.addCleanup(self.tmp.cleanup)
        self.patcher = patch.object(server, "WORK", Path(self.tmp.name).resolve())
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def rig(self):
        return server.create_skeleton("rig.json", [{"name": "root"}, {"name": "hip", "parent": "root"}])

    def test_cycle_preserves_source_and_closes_both_axes(self):
        self.rig()
        original = (server.WORK / "rig.json").read_bytes()
        result = server.create_motion_cycle("rig.json", "idle.json", "idle", 1.2, [
            {"bone": "hip", "timeline": "translate", "axis": "y", "amplitude": 4},
            {"bone": "hip", "timeline": "translate", "axis": "x", "amplitude": 2, "phase": 0.4}])
        self.assertTrue(result["validation"]["valid"])
        self.assertEqual(original, (server.WORK / "rig.json").read_bytes())
        self.assertTrue(server.check_animation_loop("idle.json", "idle")["bone_endpoints_match"])
        keys = server.load("idle.json")["animations"]["idle"]["bones"]["hip"]["translate"]
        self.assertEqual(len(keys), 33)
        self.assertEqual(keys[0]["x"], keys[-1]["x"])
        self.assertEqual(keys[-1]["time"], 1.2)

    def test_reject_escape_and_overwrite(self):
        self.rig()
        with self.assertRaises(ValueError):
            server.path_in("../escape.json", server.WORK, False)
        with self.assertRaises(FileExistsError):
            self.rig()

    def test_invalid_references_version_and_times(self):
        self.rig()
        d = server.load("rig.json")
        for mutation in [lambda x: x["bones"].append({"name": "bad", "parent": "missing"}),
                         lambda x: x["skeleton"].update(spine="4.2.00"),
                         lambda x: x.update(animations={"bad": {"bones": {"hip": {"rotate": [{"time": 1}, {"time": 0}]}}}})]:
            bad = copy.deepcopy(d)
            mutation(bad)
            self.assertFalse(server.validate(bad)["valid"])

    def test_unknown_bone_duplicate_track_nan(self):
        self.rig()
        for track in [{"bone": "missing", "timeline": "rotate"},
                      {"bone": "hip", "timeline": "rotate", "amplitude": float("nan")}]:
            with self.assertRaises(ValueError):
                server.create_motion_cycle("rig.json", "bad.json", "bad", 1, [track])
        d = server.load("rig.json")
        d["bones"][0]["x"] = float("inf")
        with self.assertRaises(ValueError):
            server.save(d, "bad.json")

    def test_cli_passes_argument_list_no_shell(self):
        with patch.object(server.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = "ok"
            run.return_value.stderr = ""
            server.cli(["-i", "file with spaces.json"])
            args, kwargs = run.call_args
            self.assertIsInstance(args[0], list)
            self.assertFalse(kwargs.get("shell", False))
            self.assertEqual(kwargs["timeout"], 120)

    def test_existing_examples(self):
        count = 0
        for p in (server.INSTALL / "examples").glob("*/export/*.json"):
            if p.name in {"pack.json"}:
                continue
            d = json.loads(p.read_text(encoding="utf-8-sig"))
            if "bones" in d:
                self.assertTrue(server.validate(d)["valid"], (p, server.validate(d)))
                count += 1
        self.assertGreater(count, 5)

    def test_empty_atlas_input_rejected_before_cli(self):
        (server.WORK / "images").mkdir()
        with patch.object(server, "cli") as run:
            with self.assertRaises(ValueError):
                server.pack_atlas("images", "atlas")
            run.assert_not_called()


async def protocol_smoke():
    params = StdioServerParameters(command=sys.executable, args=[str(server.BASE / "server.py")],
                                   env={"SPINE_INSTALL_DIR": str(server.INSTALL)})
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert len(tools.tools) >= 10
            result = await session.call_tool("spine_status", {})
            assert not result.isError, result
            result = await session.call_tool("inspect_skeleton", {"path": "examples/spineboy/export/spineboy-pro.json"})
            assert not result.isError, result
            print(f"MCP stdio handshake, {len(tools.tools)} tools, status and example inspection passed")


async def layered_smoke(check_editor=False):
    # Different visible bounds must retain shared canvas placement after alpha trimming.
    with tempfile.TemporaryDirectory(dir=server.BASE) as directory:
        workspace = Path(directory)
        for name, box in [('open', (3, 3, 12, 10)), ('closed', (3, 8, 12, 10))]:
            with Image.new("RGBA", (16, 16)) as sprite:
                sprite.paste((220, 60, 30, 255), box)
                sprite.save(workspace / f"{name}.png")
        plan = {"root": [100, 200], "output_directory": "face",
                "bones": [{"name": "head", "pivot": [120, 190]}],
                "layers": [{"name": "eye", "bone": "head", "setup": "open", "sprites": [
                    {"name": "open", "source": "open.png", "origin": [120, 180],
                     "polygon": [[2, 2], [14, 2], [14, 12], [2, 12]]},
                    {"name": "closed", "source": "closed.png", "origin": [120, 180]}]}],
                "clips": [{"name": "blink", "frames": 30, "swaps": {
                    "eye": [{"frame": 9, "sprite": "closed"}, {"frame": 11, "sprite": None}]}}]}
        params = StdioServerParameters(command=sys.executable, args=[str(server.BASE / "server.py")],
                                       env={**os.environ, "SPINE_WORKSPACE": directory})
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                bad = copy.deepcopy(plan)
                bad["clips"][0]["swaps"]["eye"][0]["sprite"] = "missing"
                result = await session.call_tool("build_layered_rig", bad)
                assert result.isError and not (workspace / "face").exists()
                result = await session.call_tool("build_layered_rig", plan)
                assert not result.isError, result
                result = await session.call_tool("build_layered_rig", plan)
                assert result.isError, "Existing output must be preserved"
        rig = json.loads((workspace / "face/rig.json").read_text())
        eye = rig["skins"][0]["attachments"]["eye"]
        assert eye["open"]["x"] == eye["closed"]["x"] == 7.5
        assert eye["open"]["y"] == 3.5 and eye["closed"]["y"] == 1
        with Image.open(workspace / "face/images/eye--closed.png") as image:
            assert image.size == (9, 2)
        keys = rig["animations"]["blink"]["slots"]["eye"]["attachment"]
        assert [key["name"] for key in keys] == ["open", "closed", None, "open"]
        assert keys[-1]["time"] == 1
        print("Layered MCP test passed: cuts, registered pivots, blink, hide, loop and output protection")
        if check_editor:
            project = workspace / "face/face.spine"
            server.cli(["-i", str(workspace / "face/rig.json"), "-o", str(project), "-r", "Face"])
            info = server.cli(["-i", str(project)])["stdout"]
            assert "Animations (1): blink" in info and "Slots (1): eye" in info
            print("Spine 3.8.75 imported the layered project and listed the blink animation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-editor", action="store_true")
    flags, unittest_args = parser.parse_known_args()
    result = unittest.main(argv=[sys.argv[0], *unittest_args], exit=False)
    if not result.result.wasSuccessful():
        sys.exit(1)
    asyncio.run(protocol_smoke())
    asyncio.run(layered_smoke(flags.check_editor))
