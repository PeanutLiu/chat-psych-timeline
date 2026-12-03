#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Skill 发布前三遍脱密与合规复查脚本 (`audit_skill_release.py`)。

- Pass 1：目录完整性、YAML Frontmatter、豆包跨平台兼容性、Python 语法编译、伦理红线核验
- Pass 2：全仓脱密与隐私信息扫描（动态本机身份 + 通用密钥/路径/邮箱/手机号/UUID/IP + 可选外部敏感词环境变量 AUDIT_DENY_PATTERNS）
- Pass 3：自动化单元测试 + 虚构脱敏样例离线端到端实测
"""

from __future__ import annotations

import getpass
import ipaddress
import json
import os
import py_compile
import re
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

REPO_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FILES = [
    "SKILL.md",
    "DOUBAO.md",
    "README.md",
    "LICENSE",
    ".gitignore",
    "fixtures/sample_chat.json",
    "fixtures/sample_extra.jsonl",
    "references/clinical_frameworks.md",
    "references/workflow_templates.md",
    "scripts/analyze_chat_metrics.py",
    "scripts/audit_skill_release.py",
    "tests/test_analyze_chat_metrics.py",
]

FORBIDDEN_EXTENSIONS = {
    ".env",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".sqlite",
    ".db",
    ".log",
    ".cookies",
    ".csv",
    ".xlsx",
}

# 通用敏感信息与隐私模式（扫描时跳过本脚本自身）
GENERIC_SECRET_PATTERNS = [
    (r"[A-Za-z]:\\Users\\(?!USER\b|Public\b|Default\b)[^\\\s\"'<>%]+", "疑似包含本机 Windows 个人目录路径"),
    (r"[A-Za-z]:\\Antigravity\\", "疑似包含本机个人下载或工作目录路径"),
    (r"(?<!\$)/Users/(?!USER\b|Shared\b)[A-Za-z0-9._-]+/", "疑似包含 macOS 个人目录路径"),
    (r"(?<!\$)/home/(?!USER\b)[A-Za-z0-9._-]+/", "疑似包含 Linux 个人目录路径"),
    (r"\bgh[opsu]_[A-Za-z0-9]{16,}\b", "疑似 GitHub Token"),
    (r"\bsk-[A-Za-z0-9_-]{20,}\b", "疑似 API Secret Key"),
    (r"\bAIza[0-9A-Za-z_-]{30,}\b", "疑似 Google API Key"),
    (r"Bearer\s+[A-Za-z0-9._-]{20,}", "疑似硬编码 Bearer Token"),
    (r"[A-Za-z0-9._%+-]+@(?!users\.noreply\.github\.com\b|example\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "疑似包含真实邮箱地址"),
    (r"(?<!\d)1[3-9]\d{9}(?!\d)", "疑似包含中国大陆 11 位真实手机号"),
    (r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", "疑似包含真实会话或账号 UUID"),
    (r"(?:BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY)", "疑似包含私钥材料"),
    (r"https://drive\.google\.com/file/d/[A-Za-z0-9_-]{15,}", "疑似包含真实 Google Drive 文件链接"),
]

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "reports", "output", "out", "chunks", "scratch"}
SELF_REL = "scripts/audit_skill_release.py"

ALLOWED_IPV4 = {
    ipaddress.ip_address("0.0.0.0"),
    ipaddress.ip_address("127.0.0.1"),
    ipaddress.ip_address("255.255.255.255"),
}
DOC_NETWORKS = [
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("0.0.0.0/8"),
]
IPV4_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")


def _collect_runtime_private_tokens() -> list[str]:
    """在运行时动态收集当前主机名与用户名，严禁硬编码到仓库源码中。"""
    candidates: set[str] = set()
    values = [
        os.environ.get(k, "")
        for k in ("USERNAME", "USER", "USERPROFILE", "HOME", "COMPUTERNAME", "HOSTNAME")
    ]
    values.append(getpass.getuser() or "")
    try:
        values.append(socket.gethostname() or "")
    except OSError:
        pass
    try:
        values.append(Path.home().name)
    except Exception:
        pass

    ignored = {
        "user", "root", "admin", "runner", "github", "public", "windows", "system", "users",
    }
    for raw in values:
        text = str(raw).strip()
        if not text:
            continue
        name = Path(text).name if (("\\" in text) or ("/" in text)) else text
        for item in (text, name):
            cleaned = item.strip()
            if len(cleaned) >= 4 and cleaned.lower() not in ignored:
                candidates.add(cleaned)
    return sorted(candidates, key=len, reverse=True)


def _is_allowed_ipv4(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return True
    if not isinstance(ip, ipaddress.IPv4Address):
        return True
    if ip in ALLOWED_IPV4 or ip.is_loopback or ip.is_unspecified:
        return True
    return any(ip in net for net in DOC_NETWORKS)


def pass_1_structure_and_compatibility() -> None:
    print("=== [PASS 1] 结构、语法、豆包兼容与伦理红线核验 ===")
    for rel in REQUIRED_FILES:
        fp = REPO_ROOT / rel
        assert fp.is_file(), f"缺失必要文件: {rel}"

    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "output/" in gitignore and "reports/" in gitignore, ".gitignore 必须忽略本地分析输出目录"

    skill_md = (REPO_ROOT / "SKILL.md").read_text(encoding="utf-8")
    assert skill_md.startswith("---\n") or skill_md.startswith("---\r\n"), "SKILL.md 必须以 YAML frontmatter 开头"
    assert "name: chat-psych-timeline" in skill_md, "SKILL.md 缺少标准 name 字段"
    assert "description:" in skill_md, "SKILL.md 缺少 description 字段"
    assert "不构成正式精神科临床诊断" in skill_md, "SKILL.md 必须包含非正式诊断伦理声明"
    assert "豆包" in skill_md, "SKILL.md 应声明豆包兼容性及降级模式"
    assert "gdrive" not in skill_md.lower(), "SKILL.md 不应硬绑定平台专有 CLI"
    assert "invoke_subagent" not in skill_md.lower(), "SKILL.md 不应硬绑定平台专有子代理工具名"

    doubao_md = (REPO_ROOT / "DOUBAO.md").read_text(encoding="utf-8")
    assert "我的技能" in doubao_md and "SKILL.md" in doubao_md, "DOUBAO.md 缺少豆包导入操作说明"

    for py_file in REPO_ROOT.rglob("*.py"):
        if any(part in SKIP_DIRS for part in py_file.parts):
            continue
        py_compile.compile(str(py_file), doraise=True)

    print("  [PASS 1 通过] 文件完整、Frontmatter 合法、语法无误、零专有平台锁死、伦理红线齐全。")


def pass_2_sanitization_audit() -> None:
    print("=== [PASS 2] 全仓脱密、零主机痕迹与外部敏感词扫描 ===")
    dynamic_tokens = _collect_runtime_private_tokens()
    extra_deny_raw = os.environ.get("AUDIT_DENY_PATTERNS", "").strip()
    extra_deny = [x.strip() for x in extra_deny_raw.split("|") if x.strip()]
    scanned = 0

    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fn in files:
            fp = Path(root) / fn
            rel = fp.relative_to(REPO_ROOT).as_posix()
            ext = fp.suffix.lower()
            assert ext not in FORBIDDEN_EXTENSIONS, f"禁止入库的敏感/临时文件类型: {rel}"
            assert not fn.startswith(".env"), f"禁止入库环境配置文件: {rel}"
            if any(rel.startswith(p) for p in ("reports/", "output/", "out/", "chunks/")):
                raise AssertionError(f"禁止提交真实运行输出: {rel}")

            try:
                content = fp.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            scanned += 1

            if rel != SELF_REL:
                for pattern, reason in GENERIC_SECRET_PATTERNS:
                    m = re.search(pattern, content, flags=re.IGNORECASE)
                    assert not m, f"脱密扫描失败 [{rel}] ({reason}): 命中 `{m.group(0)}`"

                for m in IPV4_RE.finditer(content):
                    ip_text = m.group(0)
                    assert _is_allowed_ipv4(ip_text), f"脱密扫描失败 [{rel}]：发现非文档/回环 IPv4 `{ip_text}`"

            for priv in dynamic_tokens:
                if re.search(re.escape(priv), content, flags=re.IGNORECASE):
                    raise AssertionError(f"脱密扫描失败 [{rel}]：命中当前主机身份特征")

            for kw in extra_deny:
                if re.search(re.escape(kw), content, flags=re.IGNORECASE):
                    raise AssertionError(f"脱密扫描失败 [{rel}]：命中外部敏感词清单条目")

    extra_note = f" + {len(extra_deny)} 条外部个案敏感词" if extra_deny else ""
    print(
        f"  [PASS 2 通过] 共扫描 {scanned} 个文本文件，零主机身份、零绝对路径、零密钥/邮箱/手机号/Drive链接{extra_note}。"
    )


def pass_3_tests_and_offline_verify() -> None:
    print("=== [PASS 3] 单元测试与虚构脱敏样例离线端到端实测 ===")
    unit_res = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(REPO_ROOT / "tests"), "-v"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert unit_res.returncode == 0, f"单元测试失败:\n{unit_res.stdout}\n{unit_res.stderr}"

    script_py = str(REPO_ROOT / "scripts" / "analyze_chat_metrics.py")
    fixture_primary = str(REPO_ROOT / "fixtures" / "sample_chat.json")
    fixture_extra = str(REPO_ROOT / "fixtures" / "sample_extra.jsonl")

    with tempfile.TemporaryDirectory() as tmpdir:
        r_cli = subprocess.run(
            [
                sys.executable,
                script_py,
                "--primary",
                fixture_primary,
                "--extra",
                fixture_extra,
                "--target-sender",
                "林小禾",
                "--chunks",
                "2",
                "--out-dir",
                tmpdir,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
        assert r_cli.returncode == 0, f"CLI 离线实测失败: {r_cli.stderr}"
        assert "数据法证预警" in r_cli.stdout, "虚构样例应触发数据法证预警"
        assert "补充渠道对齐" in r_cli.stdout, "虚构样例应完成双源对齐"

        summary_fp = Path(tmpdir) / "summary.json"
        assert summary_fp.is_file(), "未生成 summary.json"
        parsed = json.loads(summary_fp.read_text(encoding="utf-8"))
        assert parsed["total_messages"] == 9 and parsed["extra_alignment"]["extra_sessions_count"] == 1

    print("  [PASS 3 通过] 单元测试全过，虚构双源样例端到端离线运行验证通过。")


def main() -> int:
    pass_1_structure_and_compatibility()
    pass_2_sanitization_audit()
    pass_3_tests_and_offline_verify()
    print("\n[ALL 3 PASSES PASSED] 三遍脱密与合规复查全部通过，可安全上传 GitHub！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
