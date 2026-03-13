from __future__ import annotations

from typing import Any


def evaluate_quality(
    *,
    actual_video_duration: float,
    scene_count: int,
    subtitle_coverage: float,
    subtitle_max_lines: int,
    timeline_consistency_delta: float,
    subtitle_audio_sync_delta: float,
    missing_items: list[str],
    safety_hits: list[str],
    schema_errors: list[str],
    cfg: dict[str, Any],
    min_duration: float,
    max_duration: float,
    min_scenes: int,
    max_scenes: int,
) -> dict[str, Any]:
    reasons: list[str] = []
    checks = {
        "duration_ok": min_duration <= actual_video_duration <= max_duration,
        "scene_count_ok": min_scenes <= scene_count <= max_scenes,
        "subtitle_coverage_ok": subtitle_coverage >= float(cfg.get("subtitle_coverage_min", 0.95)),
        "subtitle_lines_ok": subtitle_max_lines <= int(cfg.get("max_subtitle_lines", 2)),
        "timeline_consistent_ok": timeline_consistency_delta <= float(
            cfg.get("timeline_consistency_tolerance_sec", 0.2)
        ),
        "subtitle_audio_sync_ok": subtitle_audio_sync_delta <= float(
            cfg.get("subtitle_audio_sync_tolerance_sec", 0.2)
        ),
        "assets_complete_ok": not missing_items,
        "safety_ok": not safety_hits,
        "schema_ok": not schema_errors,
    }

    if not checks["duration_ok"]:
        reasons.append(f"duration out of range: {actual_video_duration:.2f}s")
    if not checks["scene_count_ok"]:
        reasons.append(f"scene count out of range: {scene_count}")
    if not checks["subtitle_coverage_ok"]:
        reasons.append(f"subtitle coverage low: {subtitle_coverage:.3f}")
    if not checks["subtitle_lines_ok"]:
        reasons.append(f"subtitle lines exceed limit: {subtitle_max_lines}")
    if not checks["timeline_consistent_ok"]:
        reasons.append(f"timeline mismatch: {timeline_consistency_delta:.3f}s")
    if not checks["subtitle_audio_sync_ok"]:
        reasons.append(f"subtitle overshoots audio: {subtitle_audio_sync_delta:.3f}s")
    if not checks["assets_complete_ok"]:
        reasons.append(f"missing outputs: {', '.join(missing_items)}")
    if not checks["safety_ok"]:
        reasons.append(f"safety hits: {', '.join(safety_hits)}")
    if not checks["schema_ok"]:
        reasons.append(f"schema errors: {', '.join(schema_errors)}")

    status = "auto_publish" if all(checks.values()) else "needs_review"
    return {"status": status, "checks": checks, "reasons": reasons}
