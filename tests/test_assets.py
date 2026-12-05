"""Tests for pixel-art Shiba sprite assets and manifest.json schema."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

REQUIRED_STATES = (
    "idle",
    "walk",
    "happy",
    "thinking",
    "working",
    "sleeping",
    "tired",
    "alert",
)
PASSIVE_STATES = {"idle", "sleeping", "tired"}
ACTIVE_STATES = {"walk", "happy", "thinking", "working", "alert"}


def test_manifest_json_matches_schema_and_fps_bounds(sprites_dir: Path) -> None:
    manifest_path = sprites_dir / "manifest.json"
    assert manifest_path.is_file(), f"Missing manifest.json at {manifest_path}"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["version"] == 1
    assert manifest["canvas_size"] == [128, 128]
    assert manifest["anchor"] == [64, 128]

    states = manifest["states"]
    assert isinstance(states, dict)
    for state_name in REQUIRED_STATES:
        assert state_name in states, f"Missing required state {state_name!r} in manifest.json"
        entry = states[state_name]
        assert entry["loop"] is True
        assert entry["anchor"] == [64, 128]
        assert isinstance(entry["frames"], list) and len(entry["frames"]) >= 2

        fps = entry["fps"]
        assert isinstance(fps, int)
        if state_name in PASSIVE_STATES:
            assert 4 <= fps <= 6, f"Passive state {state_name} fps={fps} outside 4..6"
        else:
            assert state_name in ACTIVE_STATES
            assert 12 <= fps <= 15, f"Active state {state_name} fps={fps} outside 12..15"


def test_all_manifest_png_frames_are_valid_128x128_rgba_transparent(sprites_dir: Path) -> None:
    manifest = json.loads((sprites_dir / "manifest.json").read_text(encoding="utf-8"))
    sprites_root = sprites_dir.resolve()

    for state_name in REQUIRED_STATES:
        frames = manifest["states"][state_name]["frames"]
        for rel_path in frames:
            assert not Path(rel_path).is_absolute(), f"Frame path must be relative: {rel_path}"
            png_path = (sprites_dir / rel_path).resolve()
            # Ensure frame path does not escape sprites_dir
            png_path.relative_to(sprites_root)
            assert png_path.is_file(), f"Missing sprite PNG: {png_path}"

            with Image.open(png_path) as img:
                assert img.format == "PNG"
                assert img.size == (128, 128), f"{rel_path} size is {img.size}, expected (128, 128)"
                assert img.mode == "RGBA", f"{rel_path} mode is {img.mode}, expected RGBA"

                alpha_band = img.getchannel("A")
                alpha_bytes = alpha_band.tobytes()
                total_pixels = 128 * 128
                transparent_count = alpha_bytes.count(0)
                opaque_count = sum(1 for a in alpha_bytes if a > 0)

                assert transparent_count > total_pixels // 4, (
                    f"{rel_path} lacks transparent background (transparent={transparent_count})"
                )
                assert opaque_count > 100, (
                    f"{rel_path} has unexpectedly few non-transparent pixels ({opaque_count})"
                )
                # Corner pixel should be transparent background
                assert alpha_band.getpixel((0, 0)) == 0, f"{rel_path} top-left corner is not transparent"
