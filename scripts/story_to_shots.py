from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from io_utils import read_text
from openai_compat import chat_completion


_MOTION_PRESETS = [
    "pan_left",
    "pan_right",
    "zoom_in",
    "zoom_out",
    "float",
]


def _prompt_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "assets" / "prompts"


def _load_prompt(name: str) -> str:
    return read_text(_prompt_dir() / name).strip()


def _load_expand_phrases() -> list[str]:
    text = read_text(_prompt_dir() / "narration_expand_phrases.txt")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _sentence_split_pattern() -> re.Pattern[str]:
    return re.compile(r"[.!?;:。！？；：]+\s*")


def split_sentences(text: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", text.replace("\n", " ")).strip()
    pieces = _sentence_split_pattern().split(normalized)
    sentences = [piece.strip(" ,，、") for piece in pieces if piece.strip(" ,，、")]
    if not sentences:
        return ["一个温暖的小故事开始了"]
    return sentences


def _target_scene_count(sentences: list[str], min_scenes: int, max_scenes: int) -> int:
    guess = max(1, round(len(sentences) / 2))
    return max(min_scenes, min(max_scenes, guess))


def _group_sentences(sentences: list[str], scene_count: int) -> list[str]:
    groups: list[str] = []
    for i in range(scene_count):
        start = math.floor(i * len(sentences) / scene_count)
        end = math.floor((i + 1) * len(sentences) / scene_count)
        segment = "，".join(sentences[start:end]).strip("，")
        if not segment:
            segment = sentences[min(start, len(sentences) - 1)]
        groups.append(segment)
    return groups


def _chars_per_second(cfg: dict[str, Any]) -> float:
    tts_cfg = cfg.get("tts", {})
    override = tts_cfg.get("chars_per_sec_estimate")
    if override is not None:
        return max(1.0, float(override))

    provider = str(tts_cfg.get("provider", "")).strip().lower()
    if provider == "qwen3_tts_rest":
        return 3.0
    return 4.2


def _estimate_duration_for_text(text: str, chars_per_second: float) -> float:
    cleaned = re.sub(r"\s+", "", text)
    char_count = max(1, len(cleaned))
    pause_bonus = 0.18 * len(re.findall(r"[，,。！？!?；;：:]", text))
    return round((char_count / chars_per_second) + pause_bonus, 2)


def _estimated_total_duration(scenes: list[dict[str, Any]], chars_per_second: float) -> float:
    return round(
        sum(_estimate_duration_for_text(str(scene["narration"]), chars_per_second) for scene in scenes),
        2,
    )


def _allocate_durations(
    narrations: list[str],
    target_duration: float,
    min_total: float,
    max_total: float,
) -> list[float]:
    min_scene = 6.0
    lengths = [max(8, len(x)) for x in narrations]
    total = float(sum(lengths))
    raw = [max(min_scene, target_duration * (length / total)) for length in lengths]
    scale = target_duration / sum(raw)
    scaled = [round(value * scale, 2) for value in raw]

    diff = round(target_duration - sum(scaled), 2)
    idx = 0
    while abs(diff) >= 0.01 and idx < 5000:
        current = idx % len(scaled)
        step = 0.01 if diff > 0 else -0.01
        if scaled[current] + step >= min_scene:
            scaled[current] = round(scaled[current] + step, 2)
            diff = round(diff - step, 2)
        idx += 1

    total_scaled = sum(scaled)
    if total_scaled < min_total:
        uplift = (min_total - total_scaled) / len(scaled)
        scaled = [round(value + uplift, 2) for value in scaled]
    elif total_scaled > max_total:
        drop = (total_scaled - max_total) / len(scaled)
        scaled = [round(max(min_scene, value - drop), 2) for value in scaled]
    return scaled


def _base_scene(scene_id: str, narration: str, image_prompt: str, motion: str) -> dict[str, Any]:
    return {
        "scene_id": scene_id,
        "duration_sec": 0.0,
        "narration": narration,
        "subtitle": narration[:90].strip(),
        "image_prompt": image_prompt,
        "negative_prompt": "",
        "motion": motion,
        "audio_duration_sec": 0.0,
        "clip_duration_sec": 0.0,
        "tail_pad_sec": 0.0,
        "subtitle_cues": [],
        "beats": [],
    }


def _heuristic_storyboard(
    *,
    story_text: str,
    min_scenes: int,
    max_scenes: int,
    target_duration: float,
    min_total: float,
    max_total: float,
) -> list[dict[str, Any]]:
    sentences = split_sentences(story_text)
    scene_count = _target_scene_count(sentences, min_scenes, max_scenes)
    grouped = _group_sentences(sentences, scene_count)
    durations = _allocate_durations(grouped, target_duration, min_total, max_total)

    scenes: list[dict[str, Any]] = []
    for i, (segment, duration) in enumerate(zip(grouped, durations), start=1):
        image_prompt = (
            f"儿童绘本场景：{segment[:90].strip()}，"
            "角色表情积极温暖，构图清晰，颜色明亮。"
        )
        scene = _base_scene(
            scene_id=f"scene_{i:02d}",
            narration=segment,
            image_prompt=image_prompt,
            motion=_MOTION_PRESETS[(i - 1) % len(_MOTION_PRESETS)],
        )
        scene["duration_sec"] = duration
        scenes.append(scene)
    return scenes


def _extract_json_block(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in LLM output")
    return stripped[start : end + 1]


def _llm_storyboard(
    *,
    story_text: str,
    llm_cfg: dict[str, Any],
    min_scenes: int,
    max_scenes: int,
) -> list[dict[str, Any]]:
    system_prompt = _load_prompt("storyboard_system.txt")
    user_template = _load_prompt("storyboard_user_template.txt")
    user_prompt = user_template.format(
        min_scenes=min_scenes,
        max_scenes=max_scenes,
        story_text=story_text,
    )
    content = chat_completion(
        llm_cfg,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.4,
        max_tokens=2400,
    )
    parsed = json.loads(_extract_json_block(content))
    raw_scenes = parsed.get("scenes", [])
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise RuntimeError("LLM storyboard returned invalid scenes")

    normalized: list[dict[str, Any]] = []
    for i, scene in enumerate(raw_scenes[:max_scenes], start=1):
        narration = str(scene.get("narration", "")).strip()
        if not narration:
            continue
        subtitle = str(scene.get("subtitle", narration)).strip() or narration
        image_prompt = str(scene.get("image_prompt", "")).strip()
        motion = str(scene.get("motion", _MOTION_PRESETS[(i - 1) % len(_MOTION_PRESETS)])).strip()
        normalized_scene = _base_scene(
            scene_id=f"scene_{i:02d}",
            narration=narration,
            image_prompt=image_prompt or f"儿童绘本场景：{subtitle}",
            motion=motion or _MOTION_PRESETS[(i - 1) % len(_MOTION_PRESETS)],
        )
        normalized_scene["subtitle"] = subtitle
        normalized.append(normalized_scene)

    if len(normalized) < min_scenes:
        raise RuntimeError("LLM storyboard produced too few scenes")
    return normalized


def _rewrite_with_llm(
    scenes: list[dict[str, Any]],
    llm_cfg: dict[str, Any],
    *,
    mode: str,
    target_duration: float,
) -> list[dict[str, Any]]:
    system_prompt = _load_prompt("narration_adjust_system.txt")
    user_template = _load_prompt("narration_adjust_user_template.txt")
    scene_payload = [
        {
            "scene_id": scene["scene_id"],
            "narration": scene["narration"],
            "subtitle": scene.get("subtitle", scene["narration"]),
        }
        for scene in scenes
    ]
    user_prompt = user_template.format(
        mode=mode,
        target_duration_sec=round(target_duration, 1),
        scenes_json=json.dumps(scene_payload, ensure_ascii=False, indent=2),
    )
    content = chat_completion(
        llm_cfg,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.4,
        max_tokens=2400,
    )
    parsed = json.loads(_extract_json_block(content))
    raw_scenes = parsed.get("scenes", [])
    if not isinstance(raw_scenes, list) or len(raw_scenes) != len(scenes):
        raise RuntimeError("LLM narration adjustment returned invalid scene list")

    by_id = {str(item.get("scene_id")): item for item in raw_scenes}
    rewritten: list[dict[str, Any]] = []
    for scene in scenes:
        item = by_id.get(scene["scene_id"])
        if not item:
            raise RuntimeError(f"Missing rewritten scene: {scene['scene_id']}")
        narration = str(item.get("narration", scene["narration"])).strip() or scene["narration"]
        subtitle = str(item.get("subtitle", narration)).strip() or narration
        updated = dict(scene)
        updated["narration"] = narration
        updated["subtitle"] = subtitle
        rewritten.append(updated)
    return rewritten


def _heuristic_expand(scene: dict[str, Any], phrase: str) -> dict[str, Any]:
    updated = dict(scene)
    narration = str(updated["narration"]).strip().rstrip("。")
    updated["narration"] = f"{narration}，{phrase}。"
    updated["subtitle"] = updated["narration"][:90]
    return updated


def _heuristic_compress(scene: dict[str, Any]) -> dict[str, Any]:
    updated = dict(scene)
    parts = [part.strip(" ，。") for part in re.split(r"[，,；;：:]", str(updated["narration"])) if part.strip(" ，。")]
    if len(parts) >= 2:
        updated["narration"] = "，".join(parts[:2]) + "。"
    else:
        updated["narration"] = str(updated["narration"])[:28].rstrip("，,；;：:。") + "。"
    updated["subtitle"] = updated["narration"][:90]
    return updated


def _adjust_narration_length(
    scenes: list[dict[str, Any]],
    llm_cfg: dict[str, Any],
    *,
    min_total: float,
    max_total: float,
    target_duration: float,
    chars_per_second: float,
) -> list[dict[str, Any]]:
    estimate = _estimated_total_duration(scenes, chars_per_second)
    if min_total <= estimate <= max_total:
        return scenes

    mode = "expand" if estimate < min_total else "compress"
    adjusted = scenes
    try:
        adjusted = _rewrite_with_llm(scenes, llm_cfg, mode=mode, target_duration=target_duration)
    except Exception:
        phrases = _load_expand_phrases()
        if mode == "expand":
            adjusted = [
                _heuristic_expand(scene, phrases[idx % len(phrases)])
                for idx, scene in enumerate(scenes)
            ]
        else:
            adjusted = [_heuristic_compress(scene) for scene in scenes]

    adjusted_estimate = _estimated_total_duration(adjusted, chars_per_second)
    if mode == "expand" and adjusted_estimate < min_total:
        phrases = _load_expand_phrases()
        adjusted = [
            _heuristic_expand(scene, phrases[(idx + 2) % len(phrases)])
            for idx, scene in enumerate(adjusted)
        ]
    elif mode == "compress" and adjusted_estimate > max_total:
        adjusted = [_heuristic_compress(scene) for scene in adjusted]
    return adjusted


def build_storyboard(
    *,
    story_item: dict[str, Any],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    pipeline_cfg = cfg.get("pipeline", {})
    min_scenes = int(pipeline_cfg.get("min_scenes", 8))
    max_scenes = int(pipeline_cfg.get("max_scenes", 12))
    target_duration = float(pipeline_cfg.get("target_duration_sec", 90))
    min_total = float(pipeline_cfg.get("min_duration_sec", 75))
    max_total = float(pipeline_cfg.get("max_duration_sec", 105))
    chars_per_second = _chars_per_second(cfg)

    story_text = str(story_item.get("story_text", "")).strip()
    if not story_text:
        raise ValueError("Empty story_text")

    try:
        scenes = _llm_storyboard(
            story_text=story_text,
            llm_cfg=cfg["llm"],
            min_scenes=min_scenes,
            max_scenes=max_scenes,
        )
    except Exception:
        scenes = _heuristic_storyboard(
            story_text=story_text,
            min_scenes=min_scenes,
            max_scenes=max_scenes,
            target_duration=target_duration,
            min_total=min_total,
            max_total=max_total,
        )

    scenes = _adjust_narration_length(
        scenes,
        cfg["llm"],
        min_total=min_total,
        max_total=max_total,
        target_duration=target_duration,
        chars_per_second=chars_per_second,
    )

    planned_durations = _allocate_durations(
        [str(scene["narration"]) for scene in scenes],
        target_duration,
        min_total,
        max_total,
    )
    for scene, duration in zip(scenes, planned_durations):
        scene["duration_sec"] = duration

    return {
        "meta": {
            "story_id": story_item.get("story_id", "unknown"),
            "title": story_item.get("title", "Untitled Story"),
            "source_url": story_item.get("source_url", "unknown"),
            "language": story_item.get("language", "zh"),
        },
        "scenes": scenes[:max_scenes],
        "timing": {},
        "qa": {},
        "status": "draft",
    }
