from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from schema_utils import validate_script_schema
from subtitle_gen import (
    build_scene_beats,
    build_scene_subtitle_cues,
    max_subtitle_lines,
    split_narration_into_segments,
    subtitle_coverage,
    write_ass,
)


class SchemaAndSubtitleTests(unittest.TestCase):
    def test_split_narration_into_segments(self) -> None:
        text = (
            "\u5c0f\u72d0\u72f8\u7a7f\u8fc7\u68ee\u6797\uff0c\u770b\u89c1\u4e86\u4e00\u6761\u4eae\u4eae\u7684\u5c0f\u6cb3\uff0c"
            "\u53c8\u542c\u89c1\u8fdc\u5904\u6709\u670b\u53cb\u5728\u547c\u5524\u4ed6\u3002"
        )
        segments = split_narration_into_segments(
            text,
            delimiters=["\u3002", "\uff0c", ",", "\uff1f", "\uff01"],
            min_chars=8,
            max_chars=18,
            max_segments=5,
        )
        self.assertGreaterEqual(len(segments), 2)
        self.assertLessEqual(len(segments), 5)
        self.assertTrue(all("\u3002" not in item and "\uff0c" not in item for item in segments))

    def test_scene_cues_and_beats_cover_audio(self) -> None:
        cues = build_scene_subtitle_cues(
            "\u7b2c\u4e00\u5e55\uff0c\u9633\u5149\u7167\u5728\u5c0f\u8def\u4e0a\uff0c\u5927\u5bb6\u4e00\u8d77\u51fa\u53d1\uff0c\u6bcf\u4e2a\u4eba\u90fd\u5e26\u7740\u7b11\u5bb9\u3002",
            audio_duration_sec=10.0,
            delimiters=["\u3002", "\uff0c", ",", "\uff1f", "\uff01"],
        )
        beats = build_scene_beats(cues, clip_duration_sec=10.2)
        self.assertGreaterEqual(len(cues), 2)
        self.assertAlmostEqual(cues[-1]["end_sec"], 9.95, places=2)
        self.assertAlmostEqual(beats[-1]["end_sec"], 10.2, places=2)
        self.assertTrue(all("\n" not in cue["text"] for cue in cues))
        self.assertTrue(all("\u3002" not in cue["text"] and "\uff0c" not in cue["text"] for cue in cues))

    def test_script_schema(self) -> None:
        scenes = []
        for i in range(8):
            scenes.append(
                {
                    "scene_id": f"scene_{i+1:02d}",
                    "duration_sec": 10.2,
                    "narration": "\u6e29\u6696\u7684\u6545\u4e8b\u7ee7\u7eed\u5c55\u5f00\u3002",
                    "subtitle": "\u6e29\u6696\u7684\u6545\u4e8b\u7ee7\u7eed\u5c55\u5f00\u3002",
                    "image_prompt": "\u513f\u7ae5\u7ed8\u672c\u98ce\u683c\u573a\u666f",
                    "negative_prompt": "",
                    "motion": "pan_left",
                    "audio_duration_sec": 10.0,
                    "clip_duration_sec": 10.2,
                    "tail_pad_sec": 0.2,
                    "subtitle_cues": [
                        {"cue_id": "cue_01", "text": "abc", "start_sec": 0.05, "end_sec": 9.95}
                    ],
                    "beats": [
                        {"beat_id": "beat_01", "start_sec": 0.05, "end_sec": 10.2, "motion_variant": "zoom_out_hold"}
                    ],
                }
            )
        script_data = {"meta": {}, "scenes": scenes, "timing": {}, "qa": {}, "status": "draft"}
        self.assertEqual(validate_script_schema(script_data), [])

    def test_subtitle_coverage_and_line_limit(self) -> None:
        cues = [
            {"index": 1, "start": 0.05, "end": 9.95, "text": "one two"},
            {"index": 2, "start": 10.25, "end": 19.95, "text": "three"},
        ]
        coverage = subtitle_coverage(cues, 20.0)
        self.assertGreaterEqual(coverage, 0.95)
        self.assertLessEqual(max_subtitle_lines(cues), 1)

    def test_write_ass_contains_dual_layer_styles(self) -> None:
        with self.subTest("ass"), tempfile.TemporaryDirectory() as td:
            target = Path(td) / "test-subtitle.ass"
            try:
                write_ass(
                    [{"index": 1, "start": 0.0, "end": 1.0, "text": "\u5c0f\u7ea2\u5e3d\u51fa\u53d1"}],
                    target,
                    resolution=(1280, 720),
                    font_name="AlimamaFangYuanTiVF-Thin",
                    font_size=30,
                    margin_v=36,
                    spacing=0.8,
                    bold=True,
                    scale_x=114,
                    scale_y=95,
                    primary_color="#FFFFFF",
                    outline_color="#000000",
                    outer_glow_color="#FFD6E7",
                    outline_width=1.8,
                    outer_glow_width=4.8,
                )
                text = target.read_text(encoding="utf-8")
                self.assertIn("Style: SubtitleGlow", text)
                self.assertIn("Style: SubtitleMain", text)
                self.assertIn("Dialogue: 0", text)
                self.assertIn("Dialogue: 1", text)
                self.assertIn("114.0,95.0,0.8", text)
            finally:
                if target.exists():
                    target.unlink()


if __name__ == "__main__":
    unittest.main()
