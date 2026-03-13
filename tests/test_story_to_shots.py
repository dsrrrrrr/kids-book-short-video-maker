from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from story_to_shots import _heuristic_storyboard, split_sentences


class StoryToShotsTests(unittest.TestCase):
    def test_sentence_split_handles_chinese_punctuation(self) -> None:
        story = (
            "\u5728\u68ee\u6797\u8fb9\u7684\u5c0f\u6751\u5e84\u91cc\uff0c\u4f4f\u7740\u4e00\u4e2a\u7231\u753b\u753b\u7684\u5b69\u5b50\u3002"
            "\u4ed6\u6bcf\u5929\u5e26\u7740\u753b\u677f\u53bb\u89c2\u5bdf\u82b1\u8349\u548c\u5c0f\u52a8\u7269\uff01"
            "\u6709\u4e00\u5929\uff0c\u5929\u7a7a\u7a81\u7136\u4e0b\u8d77\u5927\u96e8\uff1f"
        )
        sentences = split_sentences(story)
        self.assertEqual(len(sentences), 3)

    def test_scene_count_and_duration_range(self) -> None:
        story = (
            "\u5728\u68ee\u6797\u8fb9\u7684\u5c0f\u6751\u5e84\u91cc\uff0c\u4f4f\u7740\u4e00\u4e2a\u7231\u753b\u753b\u7684\u5b69\u5b50\u3002"
            "\u4ed6\u6bcf\u5929\u5e26\u7740\u753b\u677f\u53bb\u89c2\u5bdf\u82b1\u8349\u548c\u5c0f\u52a8\u7269\u3002"
            "\u6709\u4e00\u5929\uff0c\u5929\u7a7a\u7a81\u7136\u4e0b\u8d77\u5927\u96e8\uff0c\u4ed6\u8eb2\u8fdb\u4e00\u95f4\u6728\u5c4b\u3002"
            "\u6728\u5c4b\u91cc\u6709\u4e00\u672c\u65e7\u76f8\u518c\uff0c\u8bb0\u5f55\u7740\u6751\u5e84\u56db\u5b63\u53d8\u5316\u3002"
            "\u5b69\u5b50\u53d7\u5230\u542f\u53d1\uff0c\u51b3\u5b9a\u753b\u4e00\u5957\u56db\u5b63\u7ed8\u672c\u3002"
            "\u4ed6\u9080\u8bf7\u670b\u53cb\u4eec\u4e00\u8d77\u6536\u96c6\u6625\u5929\u7684\u82b1\u3001\u590f\u5929\u7684\u98ce\u3001\u79cb\u5929\u7684\u53f6\u548c\u51ac\u5929\u7684\u96ea\u3002"
            "\u5927\u5bb6\u5206\u5de5\u5408\u4f5c\uff0c\u6162\u6162\u5b8c\u6210\u4e86\u8bb8\u591a\u9875\u9762\u3002"
            "\u6700\u540e\uff0c\u5168\u6751\u4eba\u4e00\u8d77\u4e3e\u529e\u4e86\u7ed8\u672c\u5c55\u3002"
            "\u5b69\u5b50\u660e\u767d\u4e86\uff0c\u5206\u4eab\u8ba9\u521b\u4f5c\u66f4\u5feb\u4e50\u3002"
        )
        scenes = _heuristic_storyboard(
            story_text=story,
            min_scenes=8,
            max_scenes=12,
            target_duration=90,
            min_total=75,
            max_total=105,
        )
        total = sum(float(scene["duration_sec"]) for scene in scenes)

        self.assertGreaterEqual(len(scenes), 8)
        self.assertLessEqual(len(scenes), 12)
        self.assertGreaterEqual(total, 75)
        self.assertLessEqual(total, 105)


if __name__ == "__main__":
    unittest.main()

