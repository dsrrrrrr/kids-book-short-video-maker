from __future__ import annotations

import shutil
from pathlib import Path


def pick_cover(image_paths: list[Path], output_path: Path) -> Path:
    if not image_paths:
        raise RuntimeError("No image found for cover")
    first = image_paths[0]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(first, output_path)
    return output_path

