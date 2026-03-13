from __future__ import annotations

import argparse
import datetime as dt
import shutil
import traceback
from pathlib import Path
from typing import Any

from cover_pick import pick_cover
from ffmpeg_bootstrap import resolve_ffmpeg
from image_gen import generate_images, load_style_prompts
from io_utils import ensure_dir, load_yaml, save_json
from motion_render import render_video
from quality_gate import evaluate_quality
from safety import find_banned_hits
from schema_utils import validate_script_schema
from story_source import resolve_story_input
from story_to_shots import build_storyboard
from subtitle_gen import (
    build_scene_timelines,
    max_subtitle_lines,
    subtitle_coverage,
    write_srt,
)
from tts_gen import generate_narrations, probe_media_duration


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Kids story to short video pipeline")
    parser.add_argument("--config", required=True, help="YAML config path")
    parser.add_argument("--story-text", default=None, help="Direct story text")
    parser.add_argument("--story-id", default=None, help="Built-in corpus story id")
    parser.add_argument("--topic", default=None, help="Topic hint for corpus selection or fallback generation")
    parser.add_argument("--outdir", required=True, help="Output directory")
    parser.add_argument("--reuse-images-from", default=None, help="Reuse images from a previous output directory")
    parser.add_argument("--reuse-audio-from", default=None, help="Reuse audio from a previous output directory")
    return parser.parse_args()


def _resolve_reused_assets(
    *,
    source_outdir: str | None,
    target_dir: Path,
    expected_count: int,
    subdir_name: str,
    extensions: tuple[str, ...],
) -> tuple[list[Path | None], list[str]]:
    if not source_outdir:
        return [], []

    source_dir = Path(source_outdir).resolve() / "_work" / subdir_name
    if not source_dir.exists():
        raise FileNotFoundError(f"Reuse source directory not found: {source_dir}")

    target_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path | None] = []
    failures: list[str] = []
    for idx in range(1, expected_count + 1):
        source_path: Path | None = None
        for ext in extensions:
            candidate = source_dir / f"scene_{idx:02d}.{ext}"
            if candidate.exists():
                source_path = candidate
                break
        if source_path is None:
            failures.append(f"scene_{idx:02d} missing reused asset in {source_dir}")
            paths.append(None)
            continue
        target_path = target_dir / source_path.name
        shutil.copyfile(source_path, target_path)
        paths.append(target_path)
    return paths, failures


def _probe_audio_durations(audio_paths: list[Path | None], ffprobe_path: str | None) -> list[float]:
    durations: list[float] = []
    for path in audio_paths:
        if not ffprobe_path or not path or not path.exists():
            durations.append(0.3)
            continue
        durations.append(round(max(0.3, probe_media_duration(ffprobe_path, path)), 3))
    return durations


def run_pipeline(args: argparse.Namespace) -> int:
    skill_root = Path(__file__).resolve().parents[1]
    cfg = load_yaml(Path(args.config).resolve())
    pipeline_cfg = cfg.get("pipeline", {})
    render_cfg = cfg.get("render", {})
    quality_cfg = cfg.get("quality_gate", {})
    subtitle_font_file = str(render_cfg.get("subtitle_font_file", "")).strip()
    if subtitle_font_file:
        font_path = Path(subtitle_font_file)
        render_cfg["subtitle_font_file"] = str((font_path if font_path.is_absolute() else skill_root / font_path).resolve())

    outdir = ensure_dir(Path(args.outdir).resolve())
    workdir = ensure_dir(outdir / "_work")
    image_dir = ensure_dir(workdir / "images")
    audio_dir = ensure_dir(workdir / "audio")

    video_path = outdir / str(pipeline_cfg.get("out_video_name", "video.mp4"))
    srt_path = outdir / str(pipeline_cfg.get("out_subtitle_name", "subtitle.srt"))
    cover_path = outdir / str(pipeline_cfg.get("out_cover_name", "cover.png"))
    script_path = outdir / str(pipeline_cfg.get("out_script_name", "script.json"))
    status_path = outdir / str(pipeline_cfg.get("out_status_name", "pipeline_status.json"))

    status_notes: list[str] = []
    missing_items: list[str] = []
    ffmpeg_source = "unresolved"
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None

    min_duration = float(pipeline_cfg.get("min_duration_sec", 75))
    max_duration = float(pipeline_cfg.get("max_duration_sec", 105))
    min_scenes = int(pipeline_cfg.get("min_scenes", 8))
    max_scenes = int(pipeline_cfg.get("max_scenes", 12))

    try:
        story_item = resolve_story_input(
            cfg=cfg,
            skill_root=skill_root,
            story_text=args.story_text,
            story_id=args.story_id,
            topic=args.topic,
        )
        script_data = build_storyboard(story_item=story_item, cfg=cfg)
        scenes = script_data["scenes"]

        if args.reuse_images_from:
            image_paths, image_failures = _resolve_reused_assets(
                source_outdir=args.reuse_images_from,
                target_dir=image_dir,
                expected_count=len(scenes),
                subdir_name="images",
                extensions=("png", "jpg", "jpeg", "webp"),
            )
        else:
            style_lock, negative_prompt = load_style_prompts(skill_root)
            image_paths, image_failures = generate_images(
                scenes=scenes,
                image_cfg=cfg["image"],
                retries=int(cfg.get("image", {}).get("retries_per_scene", 2)),
                output_dir=image_dir,
                style_lock=style_lock,
                negative_prompt=negative_prompt,
            )
        status_notes.extend(image_failures)

        if args.reuse_audio_from:
            audio_paths, tts_failures = _resolve_reused_assets(
                source_outdir=args.reuse_audio_from,
                target_dir=audio_dir,
                expected_count=len(scenes),
                subdir_name="audio",
                extensions=("mp3", "wav", "ogg", "opus"),
            )
        else:
            audio_paths, tts_failures = generate_narrations(
                scenes=scenes,
                tts_cfg=cfg["tts"],
                retries=int(cfg.get("tts", {}).get("retries_per_scene", 2)),
                output_dir=audio_dir,
            )
        status_notes.extend(tts_failures)

        try:
            ffmpeg_path, ffprobe_path, ffmpeg_source = resolve_ffmpeg(render_cfg, skill_root)
        except Exception as exc:
            status_notes.append(f"ffmpeg unavailable: {exc}")
            missing_items.append("ffmpeg")

        audio_durations = _probe_audio_durations(audio_paths, ffprobe_path)
        scenes, flat_cues, total_audio_duration, subtitle_audio_sync_delta = build_scene_timelines(
            scenes,
            audio_durations,
            skill_root=skill_root,
            tail_pad_sec=float(render_cfg.get("scene_tail_pad_sec", 0.2)),
            final_tail_pad_sec=float(render_cfg.get("final_scene_tail_pad_sec", 0.4)),
        )
        script_data["scenes"] = scenes

        write_srt(flat_cues, srt_path)

        image_ready = [path for path in image_paths if path and path.exists()]
        audio_ready = [path for path in audio_paths if path and path.exists()]
        if len(image_ready) != len(scenes):
            missing_items.append("scene_images")
        if len(audio_ready) != len(scenes):
            missing_items.append("scene_audio")

        if ffmpeg_path and len(image_ready) == len(scenes) and len(audio_ready) == len(scenes):
            try:
                render_video(
                    ffmpeg_path=ffmpeg_path,
                    scenes=scenes,
                    image_paths=[path for path in image_paths if path],
                    audio_paths=[path for path in audio_paths if path],
                    subtitle_path=srt_path,
                    output_video_path=video_path,
                    render_cfg=render_cfg,
                    work_dir=workdir,
                )
            except Exception as exc:
                status_notes.append(f"render failed: {exc}")
                missing_items.append("video_render")
        else:
            missing_items.append("video_render")

        try:
            pick_cover([path for path in image_paths if path], cover_path)
        except Exception as exc:
            status_notes.append(f"cover failed: {exc}")
            missing_items.append("cover")

        expected_video_duration = round(
            sum(float(scene["clip_duration_sec"]) for scene in scenes),
            3,
        )
        actual_video_duration = 0.0
        if ffprobe_path and video_path.exists():
            actual_video_duration = round(probe_media_duration(ffprobe_path, video_path), 3)
        timeline_consistency_delta = (
            round(abs(expected_video_duration - actual_video_duration), 3)
            if actual_video_duration > 0
            else expected_video_duration
        )

        subtitle_lines = max_subtitle_lines(flat_cues)
        coverage = subtitle_coverage(flat_cues, total_audio_duration)

        safety_texts = [str(story_item.get("story_text", ""))]
        safety_texts.extend(str(scene.get("narration", "")) for scene in scenes)
        safety_texts.extend(str(scene.get("image_prompt", "")) for scene in scenes)
        safety_hits = find_banned_hits(safety_texts, list(quality_cfg.get("banned_words", [])))

        script_data["timing"] = {
            "target_duration_sec": float(pipeline_cfg.get("target_duration_sec", 90)),
            "scene_count": len(scenes),
            "total_audio_duration_sec": total_audio_duration,
            "expected_video_duration_sec": expected_video_duration,
            "actual_video_duration_sec": actual_video_duration,
        }
        script_data["qa"] = {
            "subtitle_coverage": round(coverage, 4),
            "subtitle_max_lines": subtitle_lines,
            "subtitle_audio_sync_delta_sec": subtitle_audio_sync_delta,
            "timeline_consistency_delta_sec": timeline_consistency_delta,
            "safety_hits": safety_hits,
            "ffmpeg_source": ffmpeg_source,
            "notes": status_notes,
        }

        schema_errors = validate_script_schema(script_data)
        gate = evaluate_quality(
            actual_video_duration=actual_video_duration if actual_video_duration > 0 else expected_video_duration,
            scene_count=len(scenes),
            subtitle_coverage=coverage,
            subtitle_max_lines=subtitle_lines,
            timeline_consistency_delta=timeline_consistency_delta,
            subtitle_audio_sync_delta=subtitle_audio_sync_delta,
            missing_items=missing_items,
            safety_hits=safety_hits,
            schema_errors=schema_errors,
            cfg=quality_cfg,
            min_duration=min_duration,
            max_duration=max_duration,
            min_scenes=min_scenes,
            max_scenes=max_scenes,
        )
        script_data["qa"]["quality_gate"] = gate["checks"]
        script_data["qa"]["quality_reasons"] = gate["reasons"]
        script_data["status"] = gate["status"]

        save_json(script_path, script_data)
        save_json(
            status_path,
            {
                "status": gate["status"],
                "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
                "outputs": {
                    "video": str(video_path),
                    "subtitle": str(srt_path),
                    "cover": str(cover_path),
                    "script": str(script_path),
                },
                "reasons": gate["reasons"],
                "notes": status_notes,
            },
        )
        return 0 if gate["status"] == "auto_publish" else 2
    except Exception as exc:
        save_json(
            status_path,
            {
                "status": "needs_review",
                "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
                "error": str(exc),
                "traceback": traceback.format_exc(),
                "outputs": {
                    "video": str(video_path),
                    "subtitle": str(srt_path),
                    "cover": str(cover_path),
                    "script": str(script_path),
                },
            },
        )
        return 3


def main() -> None:
    raise SystemExit(run_pipeline(parse_args()))


if __name__ == "__main__":
    main()
