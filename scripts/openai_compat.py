from __future__ import annotations

import base64
import json
import os
import uuid
from typing import Any
from urllib.parse import urljoin

import requests


def _resolve_url(cfg: dict[str, Any], path_without_v1: str) -> str:
    endpoint = str(cfg.get("endpoint", "")).strip()
    if endpoint:
        return endpoint
    return _endpoint(cfg["base_url"], path_without_v1)


def _endpoint(base_url: str, path_without_v1: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return f"{base}{path_without_v1}"
    if base.endswith("/api/paas/v4"):
        return f"{base}{path_without_v1}"
    if base.endswith("/api/v3"):
        return f"{base}{path_without_v1}"
    return f"{base}/v1{path_without_v1}"


def _cfg_value(cfg: dict[str, Any], key: str, default: Any = None) -> Any:
    value = cfg.get(key)
    if value not in (None, ""):
        return value
    env_name = cfg.get(f"{key}_env")
    if env_name:
        env_value = os.getenv(str(env_name))
        if env_value not in (None, ""):
            return env_value
    return default


def _require_cfg_value(cfg: dict[str, Any], key: str) -> Any:
    value = _cfg_value(cfg, key)
    if value in (None, ""):
        raise RuntimeError(f"Missing required config field: {key}")
    return value


def _headers(api_key: str | None) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def _absolute_url(base_url: str, resource_url: str) -> str:
    if resource_url.startswith(("http://", "https://")):
        return resource_url
    return urljoin(base_url.rstrip("/") + "/", resource_url.lstrip("/"))


def _extract_responses_text(data: dict[str, Any]) -> str:
    output_text = data.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text

    parts: list[str] = []
    for item in data.get("output", []):
        if not isinstance(item, dict):
            continue
        contents = item.get("content", [])
        if isinstance(contents, list):
            for content in contents:
                if not isinstance(content, dict):
                    continue
                text = content.get("text")
                if isinstance(text, str) and text:
                    parts.append(text)
                value = content.get("value")
                if isinstance(value, str) and value:
                    parts.append(value)
        text = item.get("text")
        if isinstance(text, str) and text:
            parts.append(text)

    merged = "\n".join(part.strip() for part in parts if part and part.strip()).strip()
    if not merged:
        raise RuntimeError("Invalid responses API response format")
    return merged


def _messages_to_responses_input(messages: list[dict[str, str]]) -> list[dict[str, Any]]:
    payload_input: list[dict[str, Any]] = []
    for message in messages:
        payload_input.append(
            {
                "role": message["role"],
                "content": [
                    {
                        "type": "input_text",
                        "text": message["content"],
                    }
                ],
            }
        )
    return payload_input


def _merge_extra_body(payload: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    extra_body = cfg.get("extra_body")
    if isinstance(extra_body, dict):
        payload.update(extra_body)
    return payload


def _volc_tts_headers(cfg: dict[str, Any]) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    headers["X-Api-App-Id"] = str(_require_cfg_value(cfg, "app_id"))
    headers["X-Api-Access-Key"] = str(_require_cfg_value(cfg, "access_key"))
    headers["X-Api-Resource-Id"] = str(_require_cfg_value(cfg, "resource_id"))
    headers["X-Api-Request-Id"] = str(_cfg_value(cfg, "request_id", str(uuid.uuid4())))
    usage_tokens = _cfg_value(cfg, "usage_tokens")
    if usage_tokens not in (None, ""):
        headers["X-Control-Require-Usage-Tokens-Return"] = str(usage_tokens)
    return headers


def _should_send_volc_tts_model(cfg: dict[str, Any], speaker: str) -> bool:
    model = cfg.get("model")
    if model in (None, ""):
        return False
    if bool(cfg.get("force_model")):
        return True

    resource_id = str(cfg.get("resource_id", "")).strip().lower()
    normalized_speaker = speaker.strip().lower()
    if resource_id == "seed-tts-2.0" and not normalized_speaker.startswith(("saturn_", "icl_", "s_")):
        return False
    return True


def _volc_tts_request_body(cfg: dict[str, Any], text: str) -> dict[str, Any]:
    speaker = str(_require_cfg_value(cfg, "speaker"))
    audio_params: dict[str, Any] = {
        "format": str(cfg.get("response_format", "mp3")).lower(),
        "sample_rate": int(cfg.get("sample_rate", 24000)),
    }
    if cfg.get("bit_rate") is not None:
        audio_params["bit_rate"] = int(cfg["bit_rate"])
    if cfg.get("speech_rate") is not None:
        audio_params["speech_rate"] = int(cfg["speech_rate"])
    if cfg.get("loudness_rate") is not None:
        audio_params["loudness_rate"] = int(cfg["loudness_rate"])
    if cfg.get("enable_subtitle") is not None:
        audio_params["enable_subtitle"] = bool(cfg["enable_subtitle"])
    if cfg.get("enable_timestamp") is not None:
        audio_params["enable_timestamp"] = bool(cfg["enable_timestamp"])
    if cfg.get("emotion"):
        audio_params["emotion"] = cfg["emotion"]
    if cfg.get("emotion_scale") is not None:
        audio_params["emotion_scale"] = int(cfg["emotion_scale"])

    req_params: dict[str, Any] = {
        "text": text,
        "speaker": speaker,
        "audio_params": audio_params,
    }
    if _should_send_volc_tts_model(cfg, speaker):
        req_params["model"] = cfg["model"]
    if cfg.get("ssml"):
        req_params["ssml"] = cfg["ssml"]

    additions = cfg.get("additions")
    if isinstance(additions, dict):
        req_params["additions"] = json.dumps(additions, ensure_ascii=False)
    elif additions not in (None, ""):
        req_params["additions"] = additions

    return {
        "user": {"uid": str(_cfg_value(cfg, "user_id", "kids-book-short-video-maker"))},
        "namespace": str(cfg.get("namespace", "BidirectionalTTS")),
        "req_params": req_params,
    }


def _response_logid(response: requests.Response) -> str:
    return str(response.headers.get("X-Tt-Logid", "")).strip()


def _raise_volc_tts_error(*, code: int, message: str, logid: str) -> None:
    suffix = f" [logid={logid}]" if logid else ""
    raise RuntimeError(f"Doubao TTS stream failed: {code} {message}{suffix}".strip())


def _parse_volc_tts_chunked_json(response: requests.Response) -> bytes:
    audio = bytearray()
    logid = _response_logid(response)
    buffer = b""

    def handle_line(raw_line: bytes) -> None:
        line = raw_line.strip()
        if not line:
            return
        payload = json.loads(line.decode("utf-8"))
        code = int(payload.get("code", 0))
        message = str(payload.get("message", "")).strip()
        if code not in (0, 20000000):
            _raise_volc_tts_error(code=code, message=message, logid=logid)
        chunk_b64 = payload.get("data")
        if isinstance(chunk_b64, str) and chunk_b64:
            audio.extend(base64.b64decode(chunk_b64))

    for chunk in response.iter_content(chunk_size=4096):
        if not chunk:
            continue
        buffer += chunk
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            handle_line(line)

    if buffer.strip():
        handle_line(buffer)
    if not audio:
        suffix = f" [logid={logid}]" if logid else ""
        raise RuntimeError(f"Doubao TTS stream returned no audio data{suffix}")
    return bytes(audio)


def _parse_volc_tts_stream(response: requests.Response) -> bytes:
    audio = bytearray()
    current_event: str | None = None
    current_data: list[str] = []
    logid = _response_logid(response)

    def flush_event() -> None:
        nonlocal current_event, current_data
        if not current_data:
            current_event = None
            current_data = []
            return

        payload_text = "\n".join(current_data).strip()
        current_event = current_event or ""
        current_data = []

        if not payload_text:
            return
        payload = json.loads(payload_text)
        code = int(payload.get("code", 0))
        message = str(payload.get("message", "")).strip()

        if current_event == "352":
            chunk_b64 = payload.get("data")
            if isinstance(chunk_b64, str) and chunk_b64:
                audio.extend(base64.b64decode(chunk_b64))
            current_event = None
            return

        if current_event in {"151", "153"} or code not in (0, 20000000):
            _raise_volc_tts_error(code=code, message=message, logid=logid)

        current_event = None

    for raw_line in response.iter_lines(decode_unicode=True):
        if raw_line is None:
            continue
        line = raw_line.strip()
        if not line:
            flush_event()
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            current_event = line.split(":", 1)[1].strip()
            continue
        if line.startswith("data:"):
            current_data.append(line.split(":", 1)[1].strip())

    flush_event()
    if not audio:
        suffix = f" [logid={logid}]" if logid else ""
        raise RuntimeError(f"Doubao TTS stream returned no audio data{suffix}")
    return bytes(audio)


def chat_completion(
    cfg: dict[str, Any],
    *,
    messages: list[dict[str, str]],
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    provider = str(cfg.get("provider", "")).strip().lower()
    if provider == "volc_ark_responses":
        url = _resolve_url(cfg, "/responses")
        payload: dict[str, Any] = {
            "model": cfg["model"],
            "input": _messages_to_responses_input(messages),
        }
        if temperature is not None:
            payload["temperature"] = temperature
        elif cfg.get("temperature") is not None:
            payload["temperature"] = cfg["temperature"]
        if cfg.get("top_p") is not None:
            payload["top_p"] = cfg["top_p"]
        if max_tokens is not None:
            payload["max_output_tokens"] = max_tokens
        elif cfg.get("max_tokens") is not None:
            payload["max_output_tokens"] = cfg["max_tokens"]
        if cfg.get("stream") is not None:
            payload["stream"] = bool(cfg["stream"])
        payload = _merge_extra_body(payload, cfg)

        response = requests.post(
            url,
            headers=_headers(_cfg_value(cfg, "api_key")),
            json=payload,
            timeout=cfg.get("timeout_sec", 120),
        )
        response.raise_for_status()
        return _extract_responses_text(response.json())

    url = _resolve_url(cfg, "/chat/completions")
    payload: dict[str, Any] = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": cfg.get("temperature", 0.6) if temperature is None else temperature,
    }
    if cfg.get("stream") is not None:
        payload["stream"] = bool(cfg["stream"])
    if cfg.get("top_p") is not None:
        payload["top_p"] = cfg["top_p"]
    if cfg.get("stop") is not None:
        payload["stop"] = cfg["stop"]
    if max_tokens is not None:
        payload["max_tokens"] = max_tokens
    elif cfg.get("max_tokens") is not None:
        payload["max_tokens"] = cfg["max_tokens"]

    response = requests.post(
        url,
        headers=_headers(_cfg_value(cfg, "api_key")),
        json=payload,
        timeout=cfg.get("timeout_sec", 120),
    )
    response.raise_for_status()
    data = response.json()
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Invalid chat completion response format") from exc


def generate_image_bytes(
    cfg: dict[str, Any],
    *,
    prompt: str,
    size: str,
    negative_prompt: str | None = None,
) -> bytes:
    url = _resolve_url(cfg, "/images/generations")
    provider = str(cfg.get("provider", "")).strip().lower()
    payload: dict[str, Any]
    if provider == "local_image_rest":
        width = int(cfg.get("width", 1024))
        height = int(cfg.get("height", 1024))
        payload = {
            "prompt": prompt,
            "width": width,
            "height": height,
            "steps": int(cfg.get("steps", 36)),
            "guidance_scale": float(cfg.get("guidance_scale", 4.0)),
            "n": int(cfg.get("n", 1)),
        }
        if negative_prompt:
            payload["negative_prompt"] = negative_prompt
        if cfg.get("seed") is not None:
            payload["seed"] = int(cfg["seed"])
    else:
        payload = {
            "model": cfg["model"],
            "prompt": prompt,
            "size": size,
        }
        if negative_prompt:
            payload["negative_prompt"] = negative_prompt
        if cfg.get("quality"):
            payload["quality"] = cfg["quality"]
        if cfg.get("watermark_enabled") is not None:
            payload["watermark_enabled"] = bool(cfg["watermark_enabled"])
        if cfg.get("user_id"):
            payload["user_id"] = cfg["user_id"]
        response_format = str(cfg.get("response_format", "b64_json")).strip()
        if response_format:
            payload["response_format"] = response_format
        if cfg.get("watermark") is not None:
            payload["watermark"] = bool(cfg["watermark"])
        payload = _merge_extra_body(payload, cfg)
    response = requests.post(
        url,
        headers=_headers(_cfg_value(cfg, "api_key")),
        json=payload,
        timeout=cfg.get("timeout_sec", 180),
    )
    response.raise_for_status()
    data = response.json()
    item: dict[str, Any]
    try:
        if "data" in data:
            item = data["data"][0]
        elif data.get("ok") and "images" in data:
            item = data["images"][0]
        else:
            raise KeyError("unsupported image response")
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Invalid image generation response format") from exc

    if "b64_json" in item:
        return base64.b64decode(item["b64_json"])
    if "url" in item:
        image_url = _absolute_url(str(cfg.get("base_url", "")), str(item["url"]))
        image_resp = requests.get(image_url, timeout=cfg.get("timeout_sec", 180))
        image_resp.raise_for_status()
        return image_resp.content
    raise RuntimeError("Image response missing b64_json and url")


def generate_tts_audio_bytes(
    cfg: dict[str, Any],
    *,
    text: str,
) -> bytes:
    provider = str(cfg.get("provider", "")).strip().lower()
    if provider in {"volc_doubao_tts_sse", "volc_doubao_tts_chunked"}:
        url = _resolve_url(
            cfg,
            "/tts/unidirectional/sse" if provider == "volc_doubao_tts_sse" else "/tts/unidirectional",
        )
        response = requests.post(
            url,
            headers=_volc_tts_headers(cfg),
            json=_volc_tts_request_body(cfg, text),
            timeout=cfg.get("timeout_sec", 300),
            stream=True,
        )
        response.raise_for_status()
        content_type = str(response.headers.get("Content-Type", "")).lower()
        if "text/plain" in content_type:
            return _parse_volc_tts_chunked_json(response)
        return _parse_volc_tts_stream(response)

    if provider == "qwen3_tts_rest":
        url = _resolve_url(cfg, "/tts")
        payload: dict[str, Any] = {"text": text}
        if cfg.get("language"):
            payload["language"] = cfg["language"]
        if cfg.get("speaker"):
            payload["speaker"] = cfg["speaker"]
        if cfg.get("instruct"):
            payload["instruct"] = cfg["instruct"]

        response = requests.post(
            url,
            headers=_headers(_cfg_value(cfg, "api_key")),
            json=payload,
            timeout=cfg.get("timeout_sec", 120),
        )
        response.raise_for_status()
        data = response.json()
        try:
            if not data.get("ok"):
                raise KeyError("response not ok")
            file_url = str(data["url"]).strip()
        except (KeyError, TypeError) as exc:
            raise RuntimeError("Invalid Qwen TTS response format") from exc

        audio_url = _absolute_url(str(cfg.get("base_url", "")), file_url)
        audio_response = requests.get(audio_url, timeout=cfg.get("timeout_sec", 120))
        audio_response.raise_for_status()
        return audio_response.content

    url = _resolve_url(cfg, "/audio/speech")
    payload = {
        "model": cfg["model"],
        "voice": cfg.get("voice", "alloy"),
        "input": text,
        "response_format": cfg.get("response_format", cfg.get("format", "mp3")),
    }
    if cfg.get("watermark_enabled") is not None:
        payload["watermark_enabled"] = bool(cfg["watermark_enabled"])
    if cfg.get("stream") is not None:
        payload["stream"] = bool(cfg["stream"])
    if cfg.get("speed") is not None:
        payload["speed"] = cfg["speed"]
    if cfg.get("volume") is not None:
        payload["volume"] = cfg["volume"]
    if cfg.get("user_id"):
        payload["user_id"] = cfg["user_id"]
    response = requests.post(
        url,
        headers=_headers(_cfg_value(cfg, "api_key")),
        json=payload,
        timeout=cfg.get("timeout_sec", 120),
    )
    response.raise_for_status()
    return response.content
