from __future__ import annotations

from typing import Any


ROOT_KEYS = {"meta", "scenes", "timing", "qa", "status"}
SCENE_KEYS = {
    "scene_id",
    "duration_sec",
    "narration",
    "subtitle",
    "image_prompt",
    "negative_prompt",
    "motion",
    "audio_duration_sec",
    "clip_duration_sec",
    "tail_pad_sec",
    "subtitle_cues",
    "beats",
}


def validate_script_schema(script_data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    missing = ROOT_KEYS - set(script_data.keys())
    if missing:
        errors.append(f"missing root keys: {sorted(missing)}")

    scenes = script_data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        errors.append("scenes must be a non-empty list")
        return errors

    for i, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            errors.append(f"scene {i} must be an object")
            continue
        scene_missing = SCENE_KEYS - set(scene.keys())
        if scene_missing:
            errors.append(f"scene {i} missing keys: {sorted(scene_missing)}")
        duration = scene.get("duration_sec")
        if not isinstance(duration, (int, float)) or duration <= 0:
            errors.append(f"scene {i} duration_sec must be > 0")
        audio_duration = scene.get("audio_duration_sec")
        clip_duration = scene.get("clip_duration_sec")
        tail_pad = scene.get("tail_pad_sec")
        if not isinstance(audio_duration, (int, float)) or audio_duration <= 0:
            errors.append(f"scene {i} audio_duration_sec must be > 0")
        if not isinstance(clip_duration, (int, float)) or clip_duration <= 0:
            errors.append(f"scene {i} clip_duration_sec must be > 0")
        if not isinstance(tail_pad, (int, float)) or tail_pad < 0:
            errors.append(f"scene {i} tail_pad_sec must be >= 0")
        if not isinstance(scene.get("subtitle_cues"), list) or not scene["subtitle_cues"]:
            errors.append(f"scene {i} subtitle_cues must be a non-empty list")
        if not isinstance(scene.get("beats"), list) or not scene["beats"]:
            errors.append(f"scene {i} beats must be a non-empty list")
    return errors
