from __future__ import annotations

import base64
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from openai_compat import chat_completion, generate_image_bytes, generate_tts_audio_bytes


class _FakeResponse:
    def __init__(self, *, json_data=None, content=b"", lines: list[str] | None = None) -> None:
        self._json_data = json_data
        self.content = content
        self._lines = lines or []

    def raise_for_status(self) -> None:
        return None

    def json(self):  # noqa: ANN201
        return self._json_data

    def iter_lines(self, decode_unicode: bool = False):  # noqa: ANN201
        for line in self._lines:
            yield line if decode_unicode else line.encode("utf-8")


class OpenAICompatTests(unittest.TestCase):
    @patch("openai_compat.requests.post")
    def test_chat_completion(self, mock_post) -> None:  # type: ignore[no-untyped-def]
        mock_post.return_value = _FakeResponse(
            json_data={"choices": [{"message": {"content": "ok"}}]}
        )
        text = chat_completion(
            {
                "base_url": "http://localhost:8000/v1",
                "endpoint": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
                "model": "x",
                "api_key": "",
                "stream": False,
                "top_p": 0.9,
                "max_tokens": 123,
            },
            messages=[{"role": "user", "content": "hi"}],
        )
        self.assertEqual(text, "ok")
        self.assertEqual(
            mock_post.call_args.args[0],
            "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        )
        self.assertEqual(mock_post.call_args.kwargs["json"]["stream"], False)
        self.assertEqual(mock_post.call_args.kwargs["json"]["top_p"], 0.9)
        self.assertEqual(mock_post.call_args.kwargs["json"]["max_tokens"], 123)

    @patch("openai_compat.requests.post")
    def test_chat_completion_volc_ark_responses(self, mock_post) -> None:  # type: ignore[no-untyped-def]
        mock_post.return_value = _FakeResponse(
            json_data={
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": "ark-ok"}],
                    }
                ]
            }
        )
        text = chat_completion(
            {
                "provider": "volc_ark_responses",
                "base_url": "https://ark.cn-beijing.volces.com/api/v3",
                "endpoint": "https://ark.cn-beijing.volces.com/api/v3/responses",
                "model": "doubao-seed-2-0-lite-260215",
                "api_key": "secret",
                "stream": False,
                "top_p": 0.9,
                "max_tokens": 321,
            },
            messages=[
                {"role": "system", "content": "json only"},
                {"role": "user", "content": "hello"},
            ],
        )
        self.assertEqual(text, "ark-ok")
        self.assertEqual(
            mock_post.call_args.args[0],
            "https://ark.cn-beijing.volces.com/api/v3/responses",
        )
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["input"][0]["content"][0]["type"],
            "input_text",
        )
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["max_output_tokens"],
            321,
        )

    @patch("openai_compat.requests.post")
    def test_generate_image_bytes(self, mock_post) -> None:  # type: ignore[no-untyped-def]
        payload = base64.b64encode(b"fakepng").decode("ascii")
        mock_post.return_value = _FakeResponse(json_data={"data": [{"b64_json": payload}]})
        data = generate_image_bytes(
            {
                "base_url": "http://localhost:8000/v1",
                "endpoint": "https://open.bigmodel.cn/api/paas/v4/images/generations",
                "model": "img",
                "api_key": "",
                "response_format": "b64_json",
            },
            prompt="x",
            size="1280x720",
        )
        self.assertEqual(data, b"fakepng")
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["response_format"],
            "b64_json",
        )
        self.assertEqual(
            mock_post.call_args.args[0],
            "https://open.bigmodel.cn/api/paas/v4/images/generations",
        )

    @patch("openai_compat.requests.get")
    @patch("openai_compat.requests.post")
    def test_generate_image_bytes_local_rest(self, mock_post, mock_get) -> None:  # type: ignore[no-untyped-def]
        mock_post.return_value = _FakeResponse(
            json_data={
                "ok": True,
                "images": [
                    {
                        "seed": 42,
                        "file_name": "abc123.png",
                        "url": "/files/abc123.png",
                    }
                ],
            }
        )
        mock_get.return_value = _FakeResponse(content=b"localpng")
        data = generate_image_bytes(
            {
                "provider": "local_image_rest",
                "base_url": "http://192.168.10.80:8000",
                "endpoint": "http://192.168.10.80:8000/v1/images/generate",
                "api_key": "",
                "width": 1024,
                "height": 1024,
                "steps": 36,
                "guidance_scale": 4.0,
                "n": 1,
            },
            prompt="storybook bear",
            size="1024x1024",
            negative_prompt="text, watermark",
        )
        self.assertEqual(data, b"localpng")
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["negative_prompt"],
            "text, watermark",
        )
        self.assertEqual(
            mock_get.call_args.args[0],
            "http://192.168.10.80:8000/files/abc123.png",
        )

    @patch("openai_compat.requests.get")
    @patch("openai_compat.requests.post")
    def test_generate_image_bytes_volc_ark_image(self, mock_post, mock_get) -> None:  # type: ignore[no-untyped-def]
        mock_post.return_value = _FakeResponse(
            json_data={"data": [{"url": "https://example.com/ark-image.png"}]}
        )
        mock_get.return_value = _FakeResponse(content=b"arkpng")
        data = generate_image_bytes(
            {
                "provider": "volc_ark_image",
                "base_url": "https://ark.cn-beijing.volces.com/api/v3",
                "endpoint": "https://ark.cn-beijing.volces.com/api/v3/images/generations",
                "api_key": "secret",
                "model": "doubao-seedream-5-0-260128",
                "response_format": "url",
                "watermark": False,
            },
            prompt="storybook lion",
            size="2K",
        )
        self.assertEqual(data, b"arkpng")
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["response_format"],
            "url",
        )
        self.assertEqual(mock_post.call_args.kwargs["json"]["watermark"], False)
        self.assertEqual(mock_get.call_args.args[0], "https://example.com/ark-image.png")

    @patch("openai_compat.requests.post")
    def test_generate_tts_audio_bytes(self, mock_post) -> None:  # type: ignore[no-untyped-def]
        mock_post.return_value = _FakeResponse(content=b"mp3bytes")
        data = generate_tts_audio_bytes(
            {
                "base_url": "http://localhost:8000/v1",
                "endpoint": "https://open.bigmodel.cn/api/paas/v4/audio/speech",
                "model": "tts",
                "api_key": "",
                "response_format": "mp3",
                "voice": "tongtong",
            },
            text="hello",
        )
        self.assertEqual(data, b"mp3bytes")
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["response_format"],
            "mp3",
        )
        self.assertEqual(
            mock_post.call_args.args[0],
            "https://open.bigmodel.cn/api/paas/v4/audio/speech",
        )

    @patch("openai_compat.requests.get")
    @patch("openai_compat.requests.post")
    def test_generate_tts_audio_bytes_qwen3_tts_rest(self, mock_post, mock_get) -> None:  # type: ignore[no-untyped-def]
        mock_post.return_value = _FakeResponse(
            json_data={
                "ok": True,
                "file_name": "abc123.wav",
                "url": "/files/abc123.wav",
                "sample_rate": 24000,
            }
        )
        mock_get.return_value = _FakeResponse(content=b"wavbytes")
        data = generate_tts_audio_bytes(
            {
                "provider": "qwen3_tts_rest",
                "base_url": "http://192.168.10.80:8001",
                "endpoint": "http://192.168.10.80:8001/v1/tts",
                "api_key": "",
                "language": "chinese",
                "speaker": "vivian",
                "instruct": "gentle children story narrator",
                "response_format": "wav",
            },
            text="hello",
        )
        self.assertEqual(data, b"wavbytes")
        self.assertEqual(
            mock_post.call_args.kwargs["json"],
            {
                "text": "hello",
                "language": "chinese",
                "speaker": "vivian",
                "instruct": "gentle children story narrator",
            },
        )
        self.assertEqual(
            mock_get.call_args.args[0],
            "http://192.168.10.80:8001/files/abc123.wav",
        )

    @patch("openai_compat.requests.post")
    def test_generate_tts_audio_bytes_volc_doubao_tts_sse(self, mock_post) -> None:  # type: ignore[no-untyped-def]
        chunk_1 = base64.b64encode(b"part1").decode("ascii")
        chunk_2 = base64.b64encode(b"part2").decode("ascii")
        response = _FakeResponse(
            lines=[
                "event: 352",
                f"data: {json.dumps({'code': 0, 'message': '', 'data': chunk_1}, ensure_ascii=False)}",
                "",
                "event: 352",
                f"data: {json.dumps({'code': 0, 'message': '', 'data': chunk_2}, ensure_ascii=False)}",
                "",
                "event: 152",
                'data: {"code":20000000,"message":"OK","data":null}',
                "",
            ]
        )
        response.headers = {"X-Tt-Logid": "test-logid"}
        mock_post.return_value = response
        data = generate_tts_audio_bytes(
            {
                "provider": "volc_doubao_tts_sse",
                "base_url": "https://openspeech.bytedance.com/api/v3",
                "endpoint": "https://openspeech.bytedance.com/api/v3/tts/unidirectional/sse",
                "app_id": "app-id",
                "access_key": "access-key",
                "resource_id": "seed-tts-2.0",
                "speaker": "zh_female_xiaoxue_uranus_bigtts",
                "response_format": "mp3",
                "sample_rate": 24000,
                "speech_rate": 5,
            },
            text="hello",
        )
        self.assertEqual(data, b"part1part2")
        self.assertEqual(
            mock_post.call_args.kwargs["headers"]["X-Api-Resource-Id"],
            "seed-tts-2.0",
        )
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["req_params"]["audio_params"]["speech_rate"],
            5,
        )
        self.assertNotIn("model", mock_post.call_args.kwargs["json"]["req_params"])

    @patch("openai_compat.requests.post")
    def test_generate_tts_audio_bytes_volc_doubao_tts_sse_with_saturn_model(self, mock_post) -> None:  # type: ignore[no-untyped-def]
        chunk = base64.b64encode(b"part").decode("ascii")
        response = _FakeResponse(
            lines=[
                "event: 352",
                f"data: {json.dumps({'code': 0, 'message': '', 'data': chunk}, ensure_ascii=False)}",
                "",
                "event: 152",
                'data: {"code":20000000,"message":"OK","data":null}',
                "",
            ]
        )
        response.headers = {"X-Tt-Logid": "test-logid"}
        mock_post.return_value = response
        data = generate_tts_audio_bytes(
            {
                "provider": "volc_doubao_tts_sse",
                "base_url": "https://openspeech.bytedance.com/api/v3",
                "endpoint": "https://openspeech.bytedance.com/api/v3/tts/unidirectional/sse",
                "app_id": "app-id",
                "access_key": "access-key",
                "resource_id": "seed-tts-2.0",
                "model": "seed-tts-2.0-standard",
                "speaker": "saturn_demo_voice",
                "response_format": "mp3",
                "sample_rate": 24000,
            },
            text="hello",
        )
        self.assertEqual(data, b"part")
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["req_params"]["model"],
            "seed-tts-2.0-standard",
        )

    @patch("openai_compat.requests.post")
    def test_generate_tts_audio_bytes_volc_doubao_tts_sse_error_includes_logid(self, mock_post) -> None:  # type: ignore[no-untyped-def]
        response = _FakeResponse(
            lines=[
                "event: 153",
                'data: {"code":45000030,"message":"requested resource not granted"}',
                "",
            ]
        )
        response.headers = {"X-Tt-Logid": "test-logid"}
        mock_post.return_value = response
        with self.assertRaisesRegex(RuntimeError, "test-logid"):
            generate_tts_audio_bytes(
                {
                    "provider": "volc_doubao_tts_sse",
                    "base_url": "https://openspeech.bytedance.com/api/v3",
                    "endpoint": "https://openspeech.bytedance.com/api/v3/tts/unidirectional/sse",
                    "app_id": "app-id",
                    "access_key": "access-key",
                    "resource_id": "seed-tts-2.0",
                    "speaker": "zh_female_xiaoxue_uranus_bigtts",
                    "response_format": "mp3",
                    "sample_rate": 24000,
                },
                text="hello",
            )

    @patch("openai_compat.requests.post")
    def test_generate_tts_audio_bytes_volc_doubao_tts_chunked_json(self, mock_post) -> None:  # type: ignore[no-untyped-def]
        chunk_1 = base64.b64encode(b"part1").decode("ascii")
        chunk_2 = base64.b64encode(b"part2").decode("ascii")
        response = _FakeResponse()
        response.headers = {"Content-Type": "text/plain; charset=utf-8", "X-Tt-Logid": "test-logid"}
        response.iter_content = lambda chunk_size=4096: iter(  # type: ignore[attr-defined]
            [
                f'{{"code":0,"message":"","data":"{chunk_1}"}}\n{{"code":0,'.encode("utf-8"),
                f'"message":"","data":"{chunk_2}"}}\n{{"code":20000000,"message":"OK","data":null}}\n'.encode("utf-8"),
            ]
        )
        mock_post.return_value = response
        data = generate_tts_audio_bytes(
            {
                "provider": "volc_doubao_tts_sse",
                "base_url": "https://openspeech.bytedance.com/api/v3",
                "endpoint": "https://openspeech.bytedance.com/api/v3/tts/unidirectional",
                "app_id": "app-id",
                "access_key": "access-key",
                "resource_id": "seed-tts-2.0",
                "speaker": "zh_female_xiaoxue_uranus_bigtts",
                "response_format": "mp3",
                "sample_rate": 24000,
            },
            text="hello",
        )
        self.assertEqual(data, b"part1part2")


if __name__ == "__main__":
    unittest.main()
