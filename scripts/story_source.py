from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from io_utils import load_json
from openai_compat import chat_completion


def _load_corpus(index_path: Path) -> list[dict[str, Any]]:
    data = load_json(index_path)
    if not isinstance(data, list):
        raise ValueError(f"Corpus index must be a list: {index_path}")
    return data


def _pick_from_corpus(
    corpus: list[dict[str, Any]],
    *,
    story_id: str | None,
    topic: str | None,
) -> dict[str, Any] | None:
    if not corpus:
        return None

    if story_id:
        for item in corpus:
            if str(item.get("story_id")) == story_id:
                return item
        return None

    if topic:
        topic_l = topic.lower().strip()
        filtered = []
        for item in corpus:
            tags = [str(x).lower() for x in item.get("topic_tags", [])]
            joined = f"{item.get('title', '')} {item.get('summary', '')}".lower()
            if topic_l in joined or any(topic_l in tag for tag in tags):
                filtered.append(item)
        if filtered:
            return random.choice(filtered)

    return random.choice(corpus)


def _llm_story_fallback(llm_cfg: dict[str, Any], topic: str | None) -> dict[str, Any]:
    topic_text = topic or "勇气与友谊"
    messages = [
        {
            "role": "system",
            "content": (
                "你是儿童故事作者。写一个中文故事，约 500-700 字，适合 4-10 岁。"
                "风格温暖、积极，无恐怖暴力血腥成人内容。"
            ),
        },
        {
            "role": "user",
            "content": f"主题：{topic_text}。请直接输出故事正文，不要标题和编号。",
        },
    ]
    text = chat_completion(llm_cfg, messages=messages, temperature=0.7, max_tokens=1400)
    return {
        "story_id": "llm-generated",
        "title": "模型生成故事",
        "language": "zh",
        "source_url": "llm-generated",
        "summary": f"自动生成主题：{topic_text}",
        "story_text": text.strip(),
    }


def resolve_story_input(
    *,
    cfg: dict[str, Any],
    skill_root: Path,
    story_text: str | None,
    story_id: str | None,
    topic: str | None,
) -> dict[str, Any]:
    if story_text and story_text.strip():
        return {
            "story_id": "user-text",
            "title": "用户输入故事",
            "language": "zh",
            "source_url": "user-input",
            "summary": "来自用户直接输入",
            "story_text": story_text.strip(),
        }

    corpus_cfg = cfg.get("corpus", {})
    index_file = corpus_cfg.get("index_file", "assets/story_corpus/index.json")
    corpus_path = (skill_root / index_file).resolve()
    corpus = _load_corpus(corpus_path) if corpus_path.exists() else []
    picked = _pick_from_corpus(corpus, story_id=story_id, topic=topic)
    if picked:
        return picked

    if not corpus_cfg.get("allow_llm_fallback", True):
        raise RuntimeError("No story source available and llm fallback is disabled")

    return _llm_story_fallback(cfg["llm"], topic)

