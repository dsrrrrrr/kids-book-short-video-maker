# Operations

## 1. Runtime

- Python 3.10+
- Install dependencies:

```bash
python -m pip install -r requirements.txt
```

- `ffmpeg/ffprobe` can be absent in PATH. The pipeline auto-downloads a portable build when `render.ffmpeg.auto_download=true`.

## 2. Configure APIs

Copy [config.example.yaml](/D:/CodexHome/儿童读物/kids-book-short-video-maker/references/config.example.yaml) to a local file such as `references/config.local.yaml`, then edit the local copy.

Current defaults:

- LLM: `https://ark.cn-beijing.volces.com/api/v3/responses`
- Image: `https://ark.cn-beijing.volces.com/api/v3/images/generations`
- TTS: `https://openspeech.bytedance.com/api/v3/tts/unidirectional`

Required credentials:

- `ARK_API_KEY`
  - Used by `llm.api_key_env` and `image.api_key_env`
- `VOLC_TTS_APP_ID`
  - Used by `tts.app_id_env`
- `VOLC_TTS_ACCESS_KEY`
  - Used by `tts.access_key_env`

You can configure the TTS credentials in either place:

- Environment variables `ARK_API_KEY`, `VOLC_TTS_APP_ID`, and `VOLC_TTS_ACCESS_KEY`
- Directly in your local config file, for example `references/config.local.yaml`

PowerShell example:

```powershell
$env:ARK_API_KEY = "your-ark-api-key"
$env:VOLC_TTS_APP_ID = "your-tts-app-id"
$env:VOLC_TTS_ACCESS_KEY = "your-tts-access-key"
```

LLM notes:

- `llm.provider` is `volc_ark_responses`
- `llm.model` is `doubao-seed-2-0-lite-260215`
- The pipeline calls the Ark `Responses API` and extracts plain text from the structured response
- The current storyboard stage is text-only; the multimodal image input shape from the official sample is not required here

Image notes:

- `image.provider` is `volc_ark_image`
- `image.model` is `doubao-seedream-4-5-251128`
- `image.size = 2K`
- `image.extra_body.aspect_ratio = 16:9`
- `image.response_format = url`
- `image.watermark = true`
- `image.endpoint` uses the Ark image generation endpoint for Seedream 4.5
- `watermark=false` is intentional because the project output requirement forbids visible watermarks or logos

TTS notes:

- `tts.provider` is `volc_doubao_tts_sse`
- `tts.resource_id = seed-tts-2.0`
- `tts.speaker = zh_female_xiaoxue_uranus_bigtts`
- This default speaker is the official `儿童绘本 2.0` voice from the Doubao voice list
- Leave `tts.model` empty for standard `seed-tts-2.0` voices.
- Set `tts.model` only when you are using a `saturn_` cloned voice and need an official 2.0 clone model such as `seed-tts-2.0-standard` or `seed-tts-2.0-expressive`.
- `tts.response_format = mp3`
  - The official V3 streaming docs recommend `mp3 / ogg_opus / pcm`; streaming `wav` is not a good default because it may repeat WAV headers across chunks
- `tts.speech_rate` and `tts.loudness_rate` can be tuned if you want shorter or louder narration
- `tts.chars_per_sec_estimate` is used by storyboard timing estimation so the generated narration length stays closer to the final audio duration
- `render.subtitle_font_file` can point to a project-local TTF file for stable subtitle styling
- The current subtitle renderer supports white text, black inner outline, and a soft pink outer glow through ASS layering

Embedding notes:

- `embedding.model` is `qwen3-embedding:0.6b`
- `embedding.fallback_model` is `mxbai-embed-large:latest`
- The current video pipeline does not consume embeddings yet; this block is recorded for future retrieval or similarity features

## 3. Run Pipeline

Use a built-in story:

```bash
python scripts/run_pipeline.py --config references/config.local.yaml --story-id little-red-riding-hood --outdir outputs/red
```

Reuse prior images and audio while only retuning subtitles and render:

```bash
python scripts/run_pipeline.py --config references/config.local.yaml --story-id little-red-riding-hood --outdir outputs/red_subtitle_tune --reuse-images-from outputs/red --reuse-audio-from outputs/red
```

Use custom story text:

```bash
python scripts/run_pipeline.py --config references/config.local.yaml --story-text "A warm story starts in a small village..." --outdir outputs/custom_story
```

Auto-select one story from the corpus:

```bash
python scripts/run_pipeline.py --config references/config.local.yaml --topic friendship --outdir outputs/topic_friendship
```

## 4. Outputs

Each `--outdir` includes:

- `video.mp4`
- `subtitle.srt`
- `cover.png`
- `script.json`
- `pipeline_status.json`

`pipeline_status.json.status` is `auto_publish` or `needs_review`.

## 5. Troubleshooting

- If Ark image generation fails, verify `ARK_API_KEY`, `image.model`, and that the response format remains `url` or `b64_json`.
- If Ark LLM output is malformed, verify `llm.model` and the `Responses API` credential first; the storyboard stage expects pure text that contains valid JSON when prompted.
- If Doubao TTS fails, verify `VOLC_TTS_APP_ID`, `VOLC_TTS_ACCESS_KEY`, `tts.resource_id`, and `tts.speaker`.
- If Doubao TTS duration is consistently too long or too short, tune `tts.speech_rate` and `tts.chars_per_sec_estimate` together.
- If subtitle burn-in fails, the pipeline still keeps `subtitle.srt` and marks review.
- If duration is outside `75-105s`, tune `pipeline.target_duration_sec`, `tts.speech_rate`, or the storyboard length controls.

## 6. Official References

- Ark image generation example: [Volcengine Ark Images API](https://www.volcengine.com/docs/82379/1513891)
- Doubao voice list: [音色列表](https://www.volcengine.com/docs/6561/1257544)
- Doubao TTS V3 HTTP Chunked/SSE: [HTTP Chunked/SSE单向流式-V3](https://www.volcengine.com/docs/6561/1598757)
