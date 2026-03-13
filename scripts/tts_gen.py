from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from openai_compat import generate_tts_audio_bytes


def generate_narrations(
    *,
    scenes: list[dict[str, Any]],
    tts_cfg: dict[str, Any],
    retries: int,
    output_dir: Path,
) -> tuple[list[Path | None], list[str]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    audio_paths: list[Path | None] = []
    failures: list[str] = []

    ext = str(tts_cfg.get("response_format", tts_cfg.get("format", "mp3"))).lower()
    for idx, scene in enumerate(scenes, start=1):
        text = str(scene.get("narration", "")).strip()
        out = output_dir / f"scene_{idx:02d}.{ext}"
        ok = False
        last_error = ""
        for _ in range(retries + 1):
            try:
                audio_bytes = generate_tts_audio_bytes(tts_cfg, text=text)
                out.write_bytes(audio_bytes)
                ok = True
                break
            except Exception as exc:
                last_error = str(exc)
        if ok:
            audio_paths.append(out)
        else:
            audio_paths.append(None)
            failures.append(f"{scene.get('scene_id', idx)} tts failed: {last_error}")
    return audio_paths, failures


def probe_media_duration(ffprobe_path: str, media_path: Path) -> float:
    cmd = [
        ffprobe_path,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    result = subprocess.run(cmd, check=True, capture_output=True)
    return float(result.stdout.decode("utf-8", errors="ignore").strip())


def probe_audio_duration(ffprobe_path: str, audio_path: Path) -> float:
    return probe_media_duration(ffprobe_path, audio_path)
