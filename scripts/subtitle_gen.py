from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from io_utils import read_text, write_text


def _format_ts(sec: float) -> str:
    ms_total = int(round(sec * 1000))
    ms = ms_total % 1000
    s_total = ms_total // 1000
    s = s_total % 60
    m_total = s_total // 60
    m = m_total % 60
    h = m_total // 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _format_ass_ts(sec: float) -> str:
    cs_total = int(round(sec * 100))
    cs = cs_total % 100
    s_total = cs_total // 100
    s = s_total % 60
    m_total = s_total // 60
    m = m_total % 60
    h = m_total // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _load_delimiters(skill_root: Path) -> list[str]:
    text = read_text(skill_root / "assets" / "prompts" / "subtitle_delimiters.txt")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\n", " ")).strip()


def _strip_subtitle_punctuation(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff ]+", "", text, flags=re.UNICODE)


def _clean_subtitle_segment(text: str) -> str:
    normalized = _normalize_text(text)
    cleaned = _strip_subtitle_punctuation(normalized)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.rstrip()


def _compact_len(text: str) -> int:
    return len(text.replace(" ", ""))


def _split_keep_delimiters(text: str, delimiters: list[str]) -> list[str]:
    if not delimiters:
        return [text]
    pattern = "(" + "|".join(re.escape(item) for item in delimiters) + ")"
    parts = re.split(pattern, text)
    merged: list[str] = []
    buffer = ""
    for part in parts:
        if not part:
            continue
        if part in delimiters:
            buffer += part
            merged.append(buffer.strip())
            buffer = ""
        else:
            if buffer:
                merged.append(buffer.strip())
            buffer = part
    if buffer.strip():
        merged.append(buffer.strip())
    return [piece for piece in merged if piece]


def _split_segment_by_length(segment: str, max_chars: int) -> list[str]:
    if _compact_len(segment) <= max_chars:
        return [segment]

    words = [word for word in segment.split(" ") if word]
    if len(words) > 1:
        chunks: list[str] = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if current and _compact_len(candidate) > max_chars:
                chunks.append(current)
                current = word
            else:
                current = candidate
        if current:
            chunks.append(current)
        return chunks

    compact = segment.replace(" ", "")
    return [compact[idx : idx + max_chars].strip() for idx in range(0, len(compact), max_chars)]


def split_narration_into_segments(
    text: str,
    *,
    delimiters: list[str],
    min_chars: int = 8,
    max_chars: int = 18,
    max_segments: int = 5,
) -> list[str]:
    normalized = _normalize_text(text)
    base_segments = _split_keep_delimiters(normalized, delimiters)
    if not base_segments:
        base_segments = [normalized]

    semantic_segments: list[str] = []
    for segment in base_segments:
        cleaned = _clean_subtitle_segment(segment)
        if not cleaned:
            continue
        if semantic_segments and _compact_len(cleaned) < min_chars:
            merged = f"{semantic_segments[-1]} {cleaned}".strip()
            if _compact_len(merged) <= max_chars + min_chars:
                semantic_segments[-1] = merged
                continue
        semantic_segments.append(cleaned)

    refined: list[str] = []
    for segment in semantic_segments:
        refined.extend(_split_segment_by_length(segment, max_chars=max_chars))

    compacted: list[str] = []
    for segment in refined:
        cleaned = _clean_subtitle_segment(segment)
        if not cleaned:
            continue
        if compacted and _compact_len(cleaned) < min_chars:
            merged = f"{compacted[-1]} {cleaned}".strip()
            if _compact_len(merged) <= max_chars + min_chars:
                compacted[-1] = merged
                continue
        compacted.append(cleaned)

    while len(compacted) > max_segments:
        shortest_idx = min(
            range(len(compacted) - 1),
            key=lambda idx: _compact_len(compacted[idx]) + _compact_len(compacted[idx + 1]),
        )
        compacted[shortest_idx] = f"{compacted[shortest_idx]} {compacted[shortest_idx + 1]}".strip()
        del compacted[shortest_idx + 1]

    return [piece for piece in compacted if _clean_subtitle_segment(piece)]


def build_scene_subtitle_cues(
    text: str,
    *,
    audio_duration_sec: float,
    delimiters: list[str],
    start_pad_sec: float = 0.05,
    end_pad_sec: float = 0.05,
    min_chars: int = 8,
    max_chars: int = 18,
    max_segments: int = 5,
) -> list[dict[str, Any]]:
    segments = split_narration_into_segments(
        text,
        delimiters=delimiters,
        min_chars=min_chars,
        max_chars=max_chars,
        max_segments=max_segments,
    )
    if not segments:
        fallback = _clean_subtitle_segment(text)
        segments = [fallback] if fallback else []

    audio_duration_sec = max(0.3, float(audio_duration_sec))
    available = max(0.1, audio_duration_sec - start_pad_sec - end_pad_sec)
    weights = [max(1, _compact_len(segment)) for segment in segments]
    total_weight = float(sum(weights)) if weights else 1.0

    cues: list[dict[str, Any]] = []
    cursor = start_pad_sec
    for idx, segment in enumerate(segments):
        duration = available * (weights[idx] / total_weight)
        start_sec = round(cursor, 3)
        end_sec = round(cursor + duration, 3)
        cursor += duration
        cues.append(
            {
                "cue_id": f"cue_{idx + 1:02d}",
                "text": segment,
                "start_sec": start_sec,
                "end_sec": end_sec,
            }
        )

    if cues:
        cues[-1]["end_sec"] = round(max(cues[-1]["start_sec"] + 0.05, audio_duration_sec - end_pad_sec), 3)
        cues[0]["start_sec"] = round(min(cues[0]["start_sec"], max(0.0, start_pad_sec)), 3)
    return cues


def build_scene_beats(
    subtitle_cues: list[dict[str, Any]],
    *,
    clip_duration_sec: float,
) -> list[dict[str, Any]]:
    beats: list[dict[str, Any]] = []
    motion_cycle = ["zoom_in_center", "pan_left_focus", "pan_right_focus", "float_center"]
    for idx, cue in enumerate(subtitle_cues):
        beats.append(
            {
                "beat_id": f"beat_{idx + 1:02d}",
                "start_sec": float(cue["start_sec"]),
                "end_sec": float(cue["end_sec"]),
                "motion_variant": motion_cycle[min(idx, len(motion_cycle) - 1)],
            }
        )

    if beats:
        beats[-1]["end_sec"] = round(max(beats[-1]["end_sec"], clip_duration_sec), 3)
        beats[-1]["motion_variant"] = "zoom_out_hold"
    else:
        beats.append(
            {
                "beat_id": "beat_01",
                "start_sec": 0.0,
                "end_sec": round(clip_duration_sec, 3),
                "motion_variant": "float_center",
            }
        )
    return beats


def build_scene_timelines(
    scenes: list[dict[str, Any]],
    audio_durations: list[float],
    *,
    skill_root: Path,
    tail_pad_sec: float = 0.2,
    final_tail_pad_sec: float = 0.4,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float, float]:
    delimiters = _load_delimiters(skill_root)
    enriched_scenes: list[dict[str, Any]] = []
    flat_cues: list[dict[str, Any]] = []
    cursor = 0.0
    total_audio_duration = 0.0
    max_sync_delta = 0.0

    for idx, scene in enumerate(scenes):
        audio_duration_sec = max(0.3, float(audio_durations[idx]))
        current_tail_pad = final_tail_pad_sec if idx == len(scenes) - 1 else tail_pad_sec
        clip_duration_sec = round(audio_duration_sec + current_tail_pad, 3)

        subtitle_cues = build_scene_subtitle_cues(
            str(scene["narration"]),
            audio_duration_sec=audio_duration_sec,
            delimiters=delimiters,
        )
        beats = build_scene_beats(subtitle_cues, clip_duration_sec=clip_duration_sec)

        enriched = dict(scene)
        enriched["audio_duration_sec"] = round(audio_duration_sec, 3)
        enriched["clip_duration_sec"] = clip_duration_sec
        enriched["tail_pad_sec"] = round(current_tail_pad, 3)
        enriched["duration_sec"] = clip_duration_sec
        enriched["subtitle_cues"] = subtitle_cues
        enriched["beats"] = beats
        enriched["scene_start_sec"] = round(cursor, 3)
        enriched_scenes.append(enriched)

        for cue in subtitle_cues:
            global_start = round(cursor + float(cue["start_sec"]), 3)
            global_end = round(cursor + float(cue["end_sec"]), 3)
            flat_cues.append(
                {
                    "index": len(flat_cues) + 1,
                    "start": global_start,
                    "end": global_end,
                    "text": cue["text"],
                }
            )
            max_sync_delta = max(max_sync_delta, max(0.0, float(cue["end_sec"]) - audio_duration_sec))

        cursor += clip_duration_sec
        total_audio_duration += audio_duration_sec

    return enriched_scenes, flat_cues, round(total_audio_duration, 3), round(max_sync_delta, 3)


def write_srt(cues: list[dict[str, Any]], path: Path) -> None:
    lines: list[str] = []
    for cue in cues:
        lines.append(str(cue["index"]))
        lines.append(f"{_format_ts(float(cue['start']))} --> {_format_ts(float(cue['end']))}")
        lines.append(str(cue["text"]))
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def _escape_ass_text(text: str) -> str:
    return str(text).replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}")


def _hex_to_ass_bgr(color: str, *, alpha: str = "00") -> str:
    value = str(color).strip().lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Invalid hex color: {color}")
    rr = value[0:2]
    gg = value[2:4]
    bb = value[4:6]
    return f"&H{alpha}{bb}{gg}{rr}"


def write_ass(
    cues: list[dict[str, Any]],
    path: Path,
    *,
    resolution: tuple[int, int],
    font_name: str,
    font_size: int,
    margin_v: int,
    spacing: float,
    bold: bool,
    scale_x: float,
    scale_y: float,
    primary_color: str,
    outline_color: str,
    outer_glow_color: str,
    outline_width: float,
    outer_glow_width: float,
) -> None:
    width, height = resolution
    primary = _hex_to_ass_bgr(primary_color)
    outline = _hex_to_ass_bgr(outline_color)
    glow = _hex_to_ass_bgr(outer_glow_color)
    ass_bold = -1 if bold else 0
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,"
        "Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV,Encoding",
        f"Style: SubtitleGlow,{font_name},{font_size},{glow},{glow},{glow},&H00000000,"
        f"{ass_bold},0,0,0,{scale_x:.1f},{scale_y:.1f},{spacing:.1f},0,1,{outer_glow_width:.1f},0,2,48,48,{margin_v},1",
        f"Style: SubtitleMain,{font_name},{font_size},{primary},{primary},{outline},&H00000000,"
        f"{ass_bold},0,0,0,{scale_x:.1f},{scale_y:.1f},{spacing:.1f},0,1,{outline_width:.1f},0,2,48,48,{margin_v},1",
        "",
        "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    for cue in cues:
        text = _escape_ass_text(cue["text"])
        start = _format_ass_ts(float(cue["start"]))
        end = _format_ass_ts(float(cue["end"]))
        lines.append(f"Dialogue: 0,{start},{end},SubtitleGlow,,0,0,0,,{text}")
        lines.append(f"Dialogue: 1,{start},{end},SubtitleMain,,0,0,0,,{text}")
    write_text(path, "\n".join(lines) + "\n")


def subtitle_coverage(cues: list[dict[str, Any]], total_audio_duration: float) -> float:
    if total_audio_duration <= 0:
        return 0.0
    covered = 0.0
    for cue in cues:
        covered += max(0.0, float(cue["end"]) - float(cue["start"]))
    return min(1.0, covered / total_audio_duration)


def max_subtitle_lines(cues: list[dict[str, Any]]) -> int:
    return max((len(str(cue["text"]).splitlines()) for cue in cues), default=0)
