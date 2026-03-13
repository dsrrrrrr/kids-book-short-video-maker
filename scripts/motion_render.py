from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from subtitle_gen import write_ass


def _run(cmd: list[str]) -> None:
    subprocess.run(
        cmd,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _ffmpeg_subtitle_path(path: Path) -> str:
    value = path.resolve().as_posix().replace(":", r"\:")
    return value.replace("'", r"\'")


def _font_name_from_file(path: Path) -> str:
    return path.stem


def _resolve_subtitle_style(render_cfg: dict[str, Any]) -> dict[str, Any]:
    font_file_raw = str(render_cfg.get("subtitle_font_file", "")).strip()
    font_file: Path | None = None
    if font_file_raw:
        font_file = Path(font_file_raw).resolve()
        if not font_file.exists():
            raise FileNotFoundError(f"Subtitle font file not found: {font_file}")

    font_name = str(render_cfg.get("subtitle_font", "")).strip()
    if not font_name:
        font_name = _font_name_from_file(font_file) if font_file else "ZCOOL KuaiLe"

    return {
        "font_file": font_file,
        "font_name": font_name,
        "font_size": int(render_cfg.get("subtitle_font_size", 28)),
        "margin_v": int(render_cfg.get("subtitle_margin_v", 36)),
        "spacing": float(render_cfg.get("subtitle_spacing", 1.6)),
        "bold": bool(render_cfg.get("subtitle_bold", False)),
        "scale_x": float(render_cfg.get("subtitle_scale_x", 118.0)),
        "scale_y": float(render_cfg.get("subtitle_scale_y", 92.0)),
        "primary_color": str(render_cfg.get("subtitle_primary_color", "#FFFFFF")),
        "outline_color": str(render_cfg.get("subtitle_outline_color", "#000000")),
        "outer_glow_color": str(render_cfg.get("subtitle_outer_glow_color", "#FFD6E7")),
        "outline_width": float(render_cfg.get("subtitle_outline_width", 2.0)),
        "outer_glow_width": float(render_cfg.get("subtitle_outer_glow_width", 5.0)),
    }


def _motion_filter(motion_variant: str, width: int, height: int, beat_duration_sec: float) -> str:
    scale_factor = 1.12
    scaled_w = int(width * scale_factor)
    scaled_h = int(height * scale_factor)
    target_ratio = width / height
    if motion_variant == "pan_left_focus":
        x_expr = "(in_w-out_w)-18*t"
        y_expr = "(in_h-out_h)/2"
    elif motion_variant == "pan_right_focus":
        x_expr = "18*t"
        y_expr = "(in_h-out_h)/2"
    elif motion_variant == "zoom_out_hold":
        x_expr = "(in_w-out_w)/2"
        y_expr = "(in_h-out_h)/2"
    elif motion_variant == "float_center":
        x_expr = "(in_w-out_w)/2+8*sin(t/3)"
        y_expr = "(in_h-out_h)/2+5*cos(t/4)"
    else:
        x_expr = "(in_w-out_w)/2"
        y_expr = "(in_h-out_h)/2"

    fade_out_start = max(0.01, beat_duration_sec - 0.20)
    return (
        f"scale=w='if(gte(iw/ih,{target_ratio:.8f}),-2,{scaled_w})':"
        f"h='if(gte(iw/ih,{target_ratio:.8f}),{scaled_h},-2)',"
        f"crop={width}:{height}:x='{x_expr}':y='{y_expr}',"
        "setsar=1,"
        "fade=t=in:st=0:d=0.18,"
        f"fade=t=out:st={fade_out_start:.3f}:d=0.18"
    )


def _render_scene_video(
    *,
    ffmpeg_path: str,
    image_path: Path,
    scene: dict[str, Any],
    render_cfg: dict[str, Any],
    scene_work_dir: Path,
) -> Path:
    width = int(render_cfg.get("width", 1280))
    height = int(render_cfg.get("height", 720))
    fps = int(render_cfg.get("fps", 25))
    beat_dir = scene_work_dir / "beats"
    beat_dir.mkdir(parents=True, exist_ok=True)

    beat_paths: list[Path] = []
    for beat in scene.get("beats", []):
        beat_duration = max(0.08, float(beat["end_sec"]) - float(beat["start_sec"]))
        beat_path = beat_dir / f"{beat['beat_id']}.mp4"
        filter_expr = _motion_filter(str(beat["motion_variant"]), width, height, beat_duration)
        _run(
            [
                ffmpeg_path,
                "-y",
                "-loop",
                "1",
                "-i",
                str(image_path),
                "-t",
                f"{beat_duration:.3f}",
                "-vf",
                filter_expr,
                "-r",
                str(fps),
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-tune",
                "stillimage",
                "-pix_fmt",
                "yuv420p",
                str(beat_path),
            ]
        )
        beat_paths.append(beat_path)

    concat_list = scene_work_dir / "beats_concat.txt"
    concat_text = "\n".join([f"file '{path.resolve().as_posix()}'" for path in beat_paths]) + "\n"
    concat_list.write_text(concat_text, encoding="utf-8")

    scene_video_path = scene_work_dir / "scene_video.mp4"
    _run(
        [
            ffmpeg_path,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:v",
            "libx264",
                "-pix_fmt",
                "yuv420p",
                str(scene_video_path),
            ]
        )
    return scene_video_path


def _mux_scene_audio(
    *,
    ffmpeg_path: str,
    scene_video_path: Path,
    audio_path: Path,
    clip_duration_sec: float,
    scene_work_dir: Path,
) -> Path:
    scene_clip_path = scene_work_dir / "scene_clip.mp4"
    _run(
        [
            ffmpeg_path,
            "-y",
            "-i",
            str(scene_video_path),
            "-i",
            str(audio_path),
            "-filter:a",
            "apad",
            "-t",
            f"{clip_duration_sec:.3f}",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(scene_clip_path),
        ]
    )
    return scene_clip_path


def render_video(
    *,
    ffmpeg_path: str,
    scenes: list[dict[str, Any]],
    image_paths: list[Path],
    audio_paths: list[Path],
    subtitle_path: Path,
    output_video_path: Path,
    render_cfg: dict[str, Any],
    work_dir: Path,
) -> Path:
    clips_dir = work_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    clip_paths: list[Path] = []
    width = int(render_cfg.get("width", 1280))
    height = int(render_cfg.get("height", 720))

    for idx, scene in enumerate(scenes):
        scene_work_dir = clips_dir / scene["scene_id"]
        scene_work_dir.mkdir(parents=True, exist_ok=True)
        scene_video_path = _render_scene_video(
            ffmpeg_path=ffmpeg_path,
            image_path=image_paths[idx],
            scene=scene,
            render_cfg=render_cfg,
            scene_work_dir=scene_work_dir,
        )
        scene_clip_path = _mux_scene_audio(
            ffmpeg_path=ffmpeg_path,
            scene_video_path=scene_video_path,
            audio_path=audio_paths[idx],
            clip_duration_sec=float(scene["clip_duration_sec"]),
            scene_work_dir=scene_work_dir,
        )
        final_clip_path = clips_dir / f"{scene['scene_id']}.mp4"
        shutil.copyfile(scene_clip_path, final_clip_path)
        clip_paths.append(final_clip_path)

    concat_list = work_dir / "concat_list.txt"
    concat_text = "\n".join([f"file '{path.resolve().as_posix()}'" for path in clip_paths]) + "\n"
    concat_list.write_text(concat_text, encoding="utf-8")

    no_sub_path = work_dir / "video_no_sub.mp4"
    _run(
        [
            ffmpeg_path,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c:v",
            "libx264",
            "-vf",
            "setsar=1",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(no_sub_path),
        ]
    )

    subtitle_style = _resolve_subtitle_style(render_cfg)
    font_file = subtitle_style["font_file"]
    ass_path = work_dir / "subtitle.ass"
    write_ass(
        _load_srt_as_cues(subtitle_path),
        ass_path,
        resolution=(width, height),
        font_name=str(subtitle_style["font_name"]),
        font_size=int(subtitle_style["font_size"]),
        margin_v=int(subtitle_style["margin_v"]),
        spacing=float(subtitle_style["spacing"]),
        bold=bool(subtitle_style["bold"]),
        scale_x=float(subtitle_style["scale_x"]),
        scale_y=float(subtitle_style["scale_y"]),
        primary_color=str(subtitle_style["primary_color"]),
        outline_color=str(subtitle_style["outline_color"]),
        outer_glow_color=str(subtitle_style["outer_glow_color"]),
        outline_width=float(subtitle_style["outline_width"]),
        outer_glow_width=float(subtitle_style["outer_glow_width"]),
    )
    sub_filter = f"subtitles='{_ffmpeg_subtitle_path(ass_path)}'"
    if font_file:
        sub_filter = f"{sub_filter}:fontsdir='{_ffmpeg_subtitle_path(font_file.parent)}'"

    try:
        _run(
            [
                ffmpeg_path,
                "-y",
                "-i",
                str(no_sub_path),
                "-vf",
                sub_filter,
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-vf",
                f"{sub_filter},setsar=1",
                "-c:a",
                "copy",
                str(output_video_path),
            ]
        )
    except subprocess.CalledProcessError:
        shutil.copyfile(no_sub_path, output_video_path)
        raise

    return output_video_path


def _load_srt_as_cues(path: Path) -> list[dict[str, Any]]:
    blocks = [block.strip() for block in path.read_text(encoding="utf-8").split("\n\n") if block.strip()]
    cues: list[dict[str, Any]] = []
    for block in blocks:
        lines = block.splitlines()
        if len(lines) < 3:
            continue
        times = lines[1]
        start_raw, end_raw = [item.strip() for item in times.split("-->")]
        cues.append(
            {
                "index": int(lines[0]),
                "start": _parse_srt_ts(start_raw),
                "end": _parse_srt_ts(end_raw),
                "text": " ".join(line.strip() for line in lines[2:] if line.strip()),
            }
        )
    return cues


def _parse_srt_ts(value: str) -> float:
    hh_mm_ss, ms = value.split(",")
    hh, mm, ss = hh_mm_ss.split(":")
    return int(hh) * 3600 + int(mm) * 60 + int(ss) + (int(ms) / 1000.0)
