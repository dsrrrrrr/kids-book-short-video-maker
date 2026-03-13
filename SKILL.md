---
name: kids-book-short-video-maker
description: Generate 90-second children storybook-style cartoon short videos from Chinese story text or classic fairy tale IDs, including storyboard illustrations, narration, subtitles, and final MP4 rendering. Use when Codex needs to run or maintain an end-to-end pipeline that selects story text from user input or built-in public-domain corpus, splits it into 8-12 scenes, generates child-safe illustrations through Doubao Ark image APIs, generates narration through Doubao voice APIs, adds light motion and subtitle burn-in, and quality-gates outputs into auto_publish or needs_review.
---

# Kids Book Short Video Maker

## Overview

Create an almost fully automated short-video pipeline for children's stories.
Produce `video.mp4`, `subtitle.srt`, `cover.png`, and `script.json` with a consistent cartoon picture-book style.

## Workflow

1. Prepare runtime config from `references/config.example.yaml`.
2. Run `scripts/run_pipeline.py` with `--story-text`, `--story-id`, or fallback corpus sampling.
3. Generate storyboard script (8-12 scenes) and write `script.json`.
4. Generate per-scene images and narration audio through configured provider APIs.
5. Build `subtitle.srt`, render motion video, and output `cover.png`.
6. Evaluate quality gate and write `pipeline_status.json` with `auto_publish` or `needs_review`.

## Script Entry Points

- `scripts/run_pipeline.py`: Orchestrate the end-to-end pipeline and emit all output files.
- `scripts/story_source.py`: Resolve story input with priority `--story-text` > `--story-id` > built-in corpus > LLM fallback.
- `scripts/story_to_shots.py`: Build 8-12 scene storyboard and timing around target duration.
- `scripts/image_gen.py`: Generate scene images with style-lock and negative prompts.
- `scripts/tts_gen.py`: Generate single-narrator Chinese TTS per scene.
- `scripts/subtitle_gen.py`: Build subtitle cues and write SRT with high coverage.
- `scripts/motion_render.py`: Create scene clips with light motion, fade transitions, concat, and subtitle burn-in.
- `scripts/cover_pick.py`: Export a cover image from generated scene artwork.
- `scripts/ffmpeg_bootstrap.py`: Resolve local or portable `ffmpeg/ffprobe` binaries.

## Defaults

- Duration target: `90` seconds, allowed range `75-105`.
- Scene count: `8-12`.
- Video format: `16:9`, `1280x720`, `25fps`, `H.264 + AAC`.
- Safety policy: block horror, violence, gore, adult content, logo/watermark/text artifacts.
- Retry policy: image and TTS generation retry up to `2` times per scene.

## References

- Use `references/config.example.yaml` for the full runtime contract.
- Use `references/operations.md` for setup, run commands, and troubleshooting.
- Use `references/public_domain_sources.md` for built-in corpus provenance.

## Quick Start

```bash
python scripts/run_pipeline.py --config references/config.example.yaml --story-id little-red-riding-hood --outdir outputs/demo_red
```

```bash
python scripts/run_pipeline.py --config references/config.example.yaml --story-text "A warm story starts in a small village..." --outdir outputs/demo_custom
```
