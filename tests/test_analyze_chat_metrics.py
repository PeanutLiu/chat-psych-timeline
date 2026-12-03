#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
chat-psych-timeline 自动化单元测试（全部使用虚构脱敏测试数据）。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "analyze_chat_metrics.py"
FIXTURE_PRIMARY = REPO_ROOT / "fixtures" / "sample_chat.json"
FIXTURE_EXTRA = REPO_ROOT / "fixtures" / "sample_extra.jsonl"


class TestAnalyzeChatMetrics(unittest.TestCase):
    """验证 JSON/JSONL 双源对齐、纯文本 TXT 解析、法证勘误与量化指标。"""

    def test_dual_source_json_and_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = os.path.join(tmpdir, "out_dual")
            cmd = [
                sys.executable,
                str(SCRIPT_PATH),
                "--primary",
                str(FIXTURE_PRIMARY),
                "--extra",
                str(FIXTURE_EXTRA),
                "--target-sender",
                "林小禾",
                "--target-label",
                "对象A",
                "--other-label",
                "对象B",
                "--chunks",
                "2",
                "--out-dir",
                out_dir,
            ]
            res = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
            )
            self.assertEqual(res.returncode, 0, msg=f"stderr={res.stderr}\nstdout={res.stdout}")

            summary_path = os.path.join(out_dir, "summary.json")
            self.assertTrue(os.path.exists(summary_path))
            with open(summary_path, "r", encoding="utf-8") as f:
                summary = json.load(f)

            self.assertEqual(summary["total_messages"], 9)
            self.assertEqual(summary["target_sender"], "林小禾")
            self.assertEqual(summary["active_days"], 3)

            # 法证扫描必须检出撤回视角与 HTML/DOM 残留预警
            forensics = summary["forensics"]
            self.assertEqual(forensics["recall_count"], 1)
            self.assertGreaterEqual(forensics["html_leak_count"], 1)
            self.assertGreaterEqual(len(forensics["warnings"]), 2)

            # 补充渠道对齐必须精准抽离中间非重合 Session 且锚定推断时间窗
            extra = summary["extra_alignment"]
            self.assertEqual(extra["total_sessions"], 3)
            self.assertEqual(extra["extra_sessions_count"], 1)
            self.assertEqual(extra["sessions"][0]["session_idx"], 1)
            self.assertTrue(extra["sessions"][0]["window_start"].startswith("2026-03-01"))
            self.assertTrue(extra["sessions"][0]["window_end"].startswith("2026-03-04"))
            self.assertTrue(os.path.exists(extra["extra_file"]))

            # 切片与语言学指标检查
            self.assertEqual(len(summary["chunks"]), 2)
            for ch in summary["chunks"]:
                self.assertTrue(os.path.exists(ch["file"]))
            p1 = summary["metrics"]["phase_metrics"][0]
            p2 = summary["metrics"]["phase_metrics"][1]
            self.assertGreater(p1["linguistic_pct"]["幽默/轻松缓冲"], 0.0)
            self.assertGreater(p2["linguistic_pct"]["负面情绪/边界反击"], 0.0)

    def test_plain_text_export_and_json_mode(self) -> None:
        txt_sample = (
            "2026-04-10 01:20:00 甲同学: 最近失眠很严重，有点焦虑\n"
            "2026-04-10 01:20:30 乙同学: 哈哈别想太多，早点睡\n"
            "2026-04-11 23:10:00 甲同学\n"
            "今天和父母吵架了，心情很差，不想说话\n"
            "2026-04-11 23:12:00 乙同学\n"
            "那你先冷静一下，我不打扰你了\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            txt_path = os.path.join(tmpdir, "chat.txt")
            out_dir = os.path.join(tmpdir, "out_txt")
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(txt_sample)

            cmd = [
                sys.executable,
                str(SCRIPT_PATH),
                "--primary",
                txt_path,
                "--target-sender",
                "甲同学",
                "--chunks",
                "2",
                "--out-dir",
                out_dir,
                "--json",
            ]
            res = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", errors="replace"
            )
            self.assertEqual(res.returncode, 0, msg=f"stderr={res.stderr}")
            parsed = json.loads(res.stdout)
            self.assertEqual(parsed["total_messages"], 4)
            self.assertEqual(parsed["active_days"], 2)
            self.assertEqual(parsed["metrics"]["hourly_target"][1], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
