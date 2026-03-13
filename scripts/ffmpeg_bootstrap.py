from __future__ import annotations

import shutil
import urllib.request
import zipfile
from pathlib import Path


def _find_binary(root: Path, name: str) -> Path | None:
    for p in root.rglob(name):
        if p.is_file():
            return p
    return None


def _download_and_extract(url: str, target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    zip_path = target_dir / "ffmpeg-portable.zip"
    urllib.request.urlretrieve(url, zip_path)  # nosec: B310
    extract_dir = target_dir / "dist"
    extract_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(extract_dir)


def resolve_ffmpeg(render_cfg: dict, skill_root: Path) -> tuple[str, str, str]:
    ffmpeg_sys = shutil.which("ffmpeg")
    ffprobe_sys = shutil.which("ffprobe")
    if ffmpeg_sys and ffprobe_sys:
        return ffmpeg_sys, ffprobe_sys, "system_path"

    ff_cfg = render_cfg.get("ffmpeg", {})
    cache_dir = Path(skill_root / ff_cfg.get("cache_dir", "tools/ffmpeg")).resolve()
    ffmpeg_local = _find_binary(cache_dir, "ffmpeg.exe")
    ffprobe_local = _find_binary(cache_dir, "ffprobe.exe")
    if ffmpeg_local and ffprobe_local:
        return str(ffmpeg_local), str(ffprobe_local), "portable_cached"

    if not ff_cfg.get("auto_download", True):
        raise RuntimeError("ffmpeg not found in PATH and auto_download is disabled")

    download_url = ff_cfg.get("download_url")
    if not download_url:
        raise RuntimeError("Missing render.ffmpeg.download_url")

    _download_and_extract(download_url, cache_dir)
    ffmpeg_local = _find_binary(cache_dir, "ffmpeg.exe")
    ffprobe_local = _find_binary(cache_dir, "ffprobe.exe")
    if not ffmpeg_local or not ffprobe_local:
        raise RuntimeError("Downloaded archive does not contain ffmpeg/ffprobe binaries")

    return str(ffmpeg_local), str(ffprobe_local), "portable_downloaded"

