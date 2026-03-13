from __future__ import annotations

from pathlib import Path
from typing import Any

from io_utils import read_text
from openai_compat import generate_image_bytes


def load_style_prompts(skill_root: Path) -> tuple[str, str]:
    style_lock = read_text(skill_root / "assets" / "prompts" / "style_lock.txt").strip()
    negative = read_text(skill_root / "assets" / "prompts" / "negative_prompt.txt").strip()
    return style_lock, negative


def _build_prompt(scene: dict[str, Any], style_lock: str) -> str:
    scene_prompt = str(scene.get("image_prompt", "")).strip()
    return (
        f"{scene_prompt}\n"
        f"{style_lock}\n"
        "Scene constraints: no readable text, no logo, no watermark, consistent child-safe storybook style."
    )


def generate_images(
    *,
    scenes: list[dict[str, Any]],
    image_cfg: dict[str, Any],
    retries: int,
    output_dir: Path,
    style_lock: str,
    negative_prompt: str,
) -> tuple[list[Path | None], list[str]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path | None] = []
    failures: list[str] = []

    for idx, scene in enumerate(scenes, start=1):
        out = output_dir / f"scene_{idx:02d}.png"
        prompt = _build_prompt(scene, style_lock)
        ok = False
        last_error = ""
        for _ in range(retries + 1):
            try:
                img_bytes = generate_image_bytes(
                    image_cfg,
                    prompt=prompt,
                    size=str(image_cfg.get("size", "1280x720")),
                    negative_prompt=negative_prompt,
                )
                out.write_bytes(img_bytes)
                ok = True
                break
            except Exception as exc:
                last_error = str(exc)

        if ok:
            paths.append(out)
        else:
            paths.append(None)
            failures.append(f"{scene.get('scene_id', idx)} image failed: {last_error}")
    return paths, failures

