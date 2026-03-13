from __future__ import annotations

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run_pipeline


def _base_config() -> dict:
    return {
        "pipeline": {
            "target_duration_sec": 90,
            "min_duration_sec": 75,
            "max_duration_sec": 105,
            "min_scenes": 8,
            "max_scenes": 12,
            "out_video_name": "video.mp4",
            "out_subtitle_name": "subtitle.srt",
            "out_cover_name": "cover.png",
            "out_script_name": "script.json",
            "out_status_name": "pipeline_status.json",
        },
        "llm": {"base_url": "http://localhost:8000/v1", "api_key": "", "model": "x"},
        "image": {"base_url": "http://localhost:8000/v1", "api_key": "", "model": "x", "size": "1280x720", "retries_per_scene": 2},
        "tts": {"base_url": "http://localhost:8000/v1", "api_key": "", "model": "x", "response_format": "mp3", "retries_per_scene": 2},
        "render": {
            "width": 1280,
            "height": 720,
            "fps": 25,
            "scene_fade_sec": 0.35,
            "scene_tail_pad_sec": 0.2,
            "final_scene_tail_pad_sec": 0.4,
            "subtitle_font_file": "ziti/AlimamaFangYuanTiVF-Thin.ttf",
            "subtitle_primary_color": "#FFFFFF",
            "subtitle_outline_color": "#000000",
            "subtitle_outer_glow_color": "#FFD6E7",
            "subtitle_outline_width": 1.8,
            "subtitle_outer_glow_width": 4.8,
            "ffmpeg": {"auto_download": False},
        },
        "quality_gate": {
            "subtitle_coverage_min": 0.95,
            "max_subtitle_lines": 1,
            "timeline_consistency_tolerance_sec": 0.2,
            "subtitle_audio_sync_tolerance_sec": 0.2,
            "banned_words": ["violence"],
        },
        "corpus": {"index_file": "assets/story_corpus/index.json", "allow_llm_fallback": True},
    }


def _build_script(narration: str = "A warm story continues with gentle details.") -> dict:
    scenes = []
    for i in range(8):
        scenes.append(
            {
                "scene_id": f"scene_{i+1:02d}",
                "duration_sec": 10.0,
                "narration": narration,
                "subtitle": narration,
                "image_prompt": "storybook illustration scene",
                "negative_prompt": "",
                "motion": "pan_left",
                "audio_duration_sec": 0.0,
                "clip_duration_sec": 0.0,
                "tail_pad_sec": 0.0,
                "subtitle_cues": [],
                "beats": [],
            }
        )
    return {"meta": {"story_id": "mock"}, "scenes": scenes, "timing": {}, "qa": {}, "status": "draft"}


class PipelineIntegrationTests(unittest.TestCase):
    def _run_case(self, *, scene_narration: str, image_missing: bool) -> tuple[int, dict, dict[str, bool]]:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg_path = root / "config.yaml"
            outdir = root / "out"
            with cfg_path.open("w", encoding="utf-8") as handle:
                yaml.safe_dump(_base_config(), handle, allow_unicode=True, sort_keys=False)

            script = _build_script(narration=scene_narration)

            def fake_images(**kwargs):  # type: ignore[no-untyped-def]
                output_dir = kwargs["output_dir"]
                paths = []
                for i, _ in enumerate(kwargs["scenes"], start=1):
                    path = output_dir / f"scene_{i:02d}.png"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if image_missing and i == 3:
                        paths.append(None)
                    else:
                        path.write_bytes(b"png")
                        paths.append(path)
                failures = ["scene_03 image failed: mock"] if image_missing else []
                return paths, failures

            def fake_tts(**kwargs):  # type: ignore[no-untyped-def]
                output_dir = kwargs["output_dir"]
                paths = []
                for i, _ in enumerate(kwargs["scenes"], start=1):
                    path = output_dir / f"scene_{i:02d}.mp3"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(b"mp3")
                    paths.append(path)
                return paths, []

            def fake_render(**kwargs):  # type: ignore[no-untyped-def]
                out = kwargs["output_video_path"]
                out.write_bytes(b"mp4")
                return out

            def fake_probe(ffprobe_path: str, media_path: Path) -> float:
                name = media_path.name
                if name == "video.mp4":
                    return 81.6
                return 10.0

            args = argparse.Namespace(
                config=str(cfg_path),
                story_text=None,
                story_id="little-red-riding-hood",
                topic=None,
                outdir=str(outdir),
                reuse_images_from=None,
                reuse_audio_from=None,
            )

            with (
                patch("run_pipeline.resolve_story_input", return_value={"story_text": "mock", "story_id": "mock"}),
                patch("run_pipeline.build_storyboard", return_value=script),
                patch("run_pipeline.generate_images", side_effect=fake_images),
                patch("run_pipeline.generate_narrations", side_effect=fake_tts),
                patch("run_pipeline.resolve_ffmpeg", return_value=("ffmpeg", "ffprobe", "mock")),
                patch("run_pipeline.probe_media_duration", side_effect=fake_probe),
                patch("run_pipeline.render_video", side_effect=fake_render),
            ):
                code = run_pipeline.run_pipeline(args)

            with (outdir / "pipeline_status.json").open("r", encoding="utf-8") as handle:
                status = json.load(handle)
            exists_map = {
                "video": (outdir / "video.mp4").exists(),
                "subtitle": (outdir / "subtitle.srt").exists(),
                "cover": (outdir / "cover.png").exists(),
                "script": (outdir / "script.json").exists(),
            }
            return code, status, exists_map

    def test_reuse_assets_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg_path = root / "config.yaml"
            old_outdir = root / "old"
            old_img = old_outdir / "_work" / "images"
            old_audio = old_outdir / "_work" / "audio"
            old_img.mkdir(parents=True, exist_ok=True)
            old_audio.mkdir(parents=True, exist_ok=True)
            for i in range(1, 9):
                (old_img / f"scene_{i:02d}.png").write_bytes(b"png")
                (old_audio / f"scene_{i:02d}.mp3").write_bytes(b"mp3")
            outdir = root / "out"
            with cfg_path.open("w", encoding="utf-8") as handle:
                yaml.safe_dump(_base_config(), handle, allow_unicode=True, sort_keys=False)
            script = _build_script()
            args = argparse.Namespace(
                config=str(cfg_path),
                story_text=None,
                story_id="little-red-riding-hood",
                topic=None,
                outdir=str(outdir),
                reuse_images_from=str(old_outdir),
                reuse_audio_from=str(old_outdir),
            )

            def fake_render(**kwargs):  # type: ignore[no-untyped-def]
                out = kwargs["output_video_path"]
                out.write_bytes(b"mp4")
                return out

            def fake_probe(ffprobe_path: str, media_path: Path) -> float:
                if media_path.name == "video.mp4":
                    return 81.6
                return 10.0

            with (
                patch("run_pipeline.resolve_story_input", return_value={"story_text": "mock", "story_id": "mock"}),
                patch("run_pipeline.build_storyboard", return_value=script),
                patch("run_pipeline.resolve_ffmpeg", return_value=("ffmpeg", "ffprobe", "mock")),
                patch("run_pipeline.probe_media_duration", side_effect=fake_probe),
                patch("run_pipeline.render_video", side_effect=fake_render),
            ):
                code = run_pipeline.run_pipeline(args)

            self.assertEqual(code, 0)
            self.assertTrue((outdir / "_work" / "images" / "scene_01.png").exists())
            self.assertTrue((outdir / "_work" / "audio" / "scene_01.mp3").exists())

    def test_success_path(self) -> None:
        code, status, exists_map = self._run_case(
            scene_narration="A warm story continues with gentle details.",
            image_missing=False,
        )
        self.assertEqual(code, 0)
        self.assertEqual(status["status"], "auto_publish")
        self.assertTrue(all(exists_map.values()))

    def test_failure_path_needs_review(self) -> None:
        code, status, _ = self._run_case(
            scene_narration="A warm story continues with gentle details.",
            image_missing=True,
        )
        self.assertEqual(code, 2)
        self.assertEqual(status["status"], "needs_review")

    def test_safety_path_needs_review(self) -> None:
        code, status, _ = self._run_case(
            scene_narration="This scene mentions violence and should fail.",
            image_missing=False,
        )
        self.assertEqual(code, 2)
        self.assertEqual(status["status"], "needs_review")


if __name__ == "__main__":
    unittest.main()
