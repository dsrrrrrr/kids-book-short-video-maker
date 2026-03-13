from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from motion_render import _resolve_subtitle_style


class MotionRenderTests(unittest.TestCase):
    def test_resolve_subtitle_style_defaults_to_noto(self) -> None:
        style = _resolve_subtitle_style({})
        self.assertIsNone(style["font_file"])
        self.assertEqual(style["font_name"], "ZCOOL KuaiLe")
        self.assertEqual(style["spacing"], 1.6)
        self.assertFalse(style["bold"])
        self.assertEqual(style["scale_x"], 118.0)
        self.assertEqual(style["scale_y"], 92.0)

    def test_resolve_subtitle_style_uses_explicit_font_file_and_values(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            font_path = Path(td) / "DemoRounded.ttf"
            font_path.write_bytes(b"fake")
            style = _resolve_subtitle_style(
                {
                    "subtitle_font_file": str(font_path),
                    "subtitle_font": "Demo Rounded",
                    "subtitle_spacing": 1.9,
                    "subtitle_scale_x": 121,
                    "subtitle_scale_y": 90,
                }
            )
            self.assertEqual(style["font_file"], font_path.resolve())
            self.assertEqual(style["font_name"], "Demo Rounded")
            self.assertEqual(style["spacing"], 1.9)
            self.assertEqual(style["scale_x"], 121.0)
            self.assertEqual(style["scale_y"], 90.0)


if __name__ == "__main__":
    unittest.main()
