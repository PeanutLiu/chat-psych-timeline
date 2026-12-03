#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通用聊天记录预处理、双源对齐、数据法证扫描与心理行为量化工具。

特性：
- 仅依赖 Python 3.9+ 标准库，零第三方依赖，兼容 Windows / macOS / Linux 及各类沙盒环境。
- 支持主记录格式：JSON 数组、包裹列表的 JSON 对象、逐行 JSONL、以及常见纯文本导出（TXT）。
- 支持可选补充渠道（OpenAI messages 格式 JSONL）时间窗对齐与非重合对话抽离。
- 自动执行数据法证扫描：撤回/系统提示视角预警、HTML/DOM 残留错标检测。
- 输出均衡切分的时间线文本块与完整结构化 summary.json（24h 节律、逐日字数比/延迟、语言学防御指标）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


# 常见导出字段别名
TIME_KEYS = ("time", "timestamp", "datetime", "date", "created_at", "send_time")
SENDER_KEYS = ("sender", "author", "from", "name", "user", "role", "nickname")
CONTENT_KEYS = ("content", "text", "message", "msg", "body")

# 通用中文心理语言学与防御指标正则（每百条出现率）
LINGUISTIC_MARKERS = {
    "幽默/轻松缓冲": r"(哈哈|呵呵|笑死|嘿嘿|嘻嘻|开玩笑|逗你|好玩|没事啦|还好吧)",
    "表情/颜文字": r"(\[表情\]|\[动画表情\]|\[图片\]|🥹|😂|😭|🥺|🤣|😅|😊|🙂|😢|😠|owo|qwq|T_T)",
    "自我指代(我)": r"我",
    "回避/抽离/缓冲": r"(没事|没关系|算了|随便|不知道|没办法|不想说|别说了|无语|累了|懒得|挺淡|放空)",
    "负面情绪/边界反击": r"(生气|烦死|别管|不要|拒绝|讨厌|委屈|失望|吵架|拉黑|删除|取关|威胁|控制|不需要|受够)",
}

# 通用心理与生活压力主题正则
PSYCH_THEMES = {
    "睡眠/躯体/健康": r"(失眠|睡不着|熬夜|很累|疲惫|头疼|头痛|胃疼|胃痛|发烧|生病|医院|医生|吃药|没吃饭|没胃口|体重|头晕)",
    "家庭/亲属关系": r"(父母|爸爸|妈妈|家里|家人|亲戚|兄弟|姐妹|回家|原生家庭|吵架)",
    "情感/亲密边界": r"(恋爱|对象|喜欢|爱上|表白|暧昧|占有欲|前任|分手|结婚|亲密|安全感|朋友)",
    "情绪压力/内耗": r"(崩溃|焦虑|抑郁|内耗|压力|委屈|难受|窒息|心累|痛苦|难过|想哭|哭了|麻木|无力|孤独|害怕)",
    "工作/经济/学业": r"(工作|上班|加班|辞职|工资|赚钱|没钱|花钱|转账|红包|礼物|学习|考试|毕业|房租)",
    "冲突/拉扯/断联": r"(取关|拉黑|删除|冷暴力|回避|误会|解释|道歉|威胁|操控|边界|冷静|分开|告别|撤回)",
}

# 纯文本聊天记录常见行首正则（兼容微信/QQ/通用导出）
TXT_PATTERNS = [
    # 例：2026-01-01 12:30:00 张三: 内容  或  [2026-01-01 12:30] 张三：内容
    re.compile(
        r"^\[?(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\]?\s+([^:：\n]{1,40})[:：]\s*(.*)$"
    ),
    # 例：2026-01-01 12:30:00 张三  （下一行为消息正文）
    re.compile(r"^\[?(\d{4}[-/]\d{1,2}[-/]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)\]?\s+(.{1,40})$"),
]


def clean_text(raw: Any) -> str:
    """清理常见网页抓取残留的 HTML 属性前缀，并规范空白字符。"""
    s = str(raw if raw is not None else "")
    s = re.sub(r'data-e2e="[^"]*"\s*class="[^"]*">\s*', "", s)
    return s.strip()


def pick_field(obj: Dict[str, Any], candidates: Tuple[str, ...], default: str = "") -> str:
    """按候选字段顺序返回首个非空字符串值。"""
    for k in candidates:
        if k in obj and obj[k] is not None:
            return str(obj[k])
    return default


def parse_dt(ts: str) -> Optional[datetime]:
    """解析常见日期时间字符串或 Unix 时间戳（秒/毫秒）。"""
    ts = ts.strip()
    if not ts:
        return None
    if re.fullmatch(r"\d{10,13}", ts):
        val = int(ts)
        if len(ts) == 13:
            val = val / 1000.0
        try:
            return datetime.fromtimestamp(val)
        except Exception:
            return None
    cleaned = ts.split(".")[0].replace("T", " ").rstrip("Z")
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
    ):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


def _load_plain_text_messages(raw_text: str) -> List[Dict[str, Any]]:
    """解析常见纯文本聊天导出（单行或双行头+正文格式）。"""
    records: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None

    for line in raw_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m_inline = TXT_PATTERNS[0].match(stripped)
        if m_inline:
            if current is not None:
                records.append(current)
            ts_str, sender, body = m_inline.groups()
            current = {"time": ts_str, "sender": sender.strip(), "content": body.strip()}
            continue
        m_header = TXT_PATTERNS[1].match(stripped)
        if m_header and not stripped.startswith(("http://", "https://")):
            if current is not None:
                records.append(current)
            ts_str, sender = m_header.groups()
            current = {"time": ts_str, "sender": sender.strip(), "content": ""}
            continue
        if current is not None:
            current["content"] = (current["content"] + "\n" + stripped).strip()

    if current is not None:
        records.append(current)
    return records


def load_primary_messages(path: str) -> List[Dict[str, Any]]:
    """读取主聊天记录（自动适配 JSON 列表、包裹对象、JSONL 及常见纯文本 TXT）。"""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        raw_text = f.read().strip()

    if not raw_text:
        return []

    items: List[Dict[str, Any]] = []
    if raw_text.startswith("[") or raw_text.startswith("{"):
        try:
            data = json.loads(raw_text)
            if isinstance(data, list):
                items = [x for x in data if isinstance(x, dict)]
            elif isinstance(data, dict):
                for v in data.values():
                    if isinstance(v, list) and v and isinstance(v[0], dict):
                        items = v
                        break
        except json.JSONDecodeError:
            for line in raw_text.splitlines():
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if isinstance(obj, dict):
                    if isinstance(obj.get("messages"), list):
                        for msg in obj["messages"]:
                            if isinstance(msg, dict):
                                items.append(msg)
                    else:
                        items.append(obj)
    else:
        items = _load_plain_text_messages(raw_text)

    normalized: List[Dict[str, Any]] = []
    for idx, m in enumerate(items):
        raw_content = pick_field(m, CONTENT_KEYS, "")
        raw_time = pick_field(m, TIME_KEYS, "")
        dt = parse_dt(raw_time)
        sender = pick_field(m, SENDER_KEYS, "UNKNOWN").strip() or "UNKNOWN"
        normalized.append(
            {
                "idx": idx,
                "time": dt.strftime("%Y-%m-%d %H:%M:%S") if dt else raw_time,
                "dt": dt,
                "sender": sender,
                "raw_content": raw_content,
                "clean_content": clean_text(raw_content),
            }
        )

    if normalized and all(x["dt"] is not None for x in normalized):
        normalized.sort(key=lambda x: (x["dt"], x["idx"]))
    return normalized


def scan_forensics(messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """执行数据法证扫描：检测撤回/系统提示视角歧义与 HTML/DOM 残留伪影。"""
    recalls = []
    html_leaks = []
    recall_you_senders = Counter()
    html_by_date = Counter()

    for m in messages:
        rc = m["raw_content"]
        cc = m["clean_content"]
        if "撤回" in rc or "消息违规" in rc:
            recalls.append(
                {
                    "idx": m["idx"],
                    "time": m["time"],
                    "sender": m["sender"],
                    "preview": cc[:100],
                }
            )
            if "你撤回了一条消息" in rc or "消息违规，已被系统撤回" in rc:
                recall_you_senders[m["sender"]] += 1
        if "<div" in rc or "MessageBoxContent" in rc or 'style="' in rc:
            html_leaks.append(
                {
                    "idx": m["idx"],
                    "time": m["time"],
                    "sender": m["sender"],
                    "preview": rc[:100],
                }
            )
            if len(m["time"]) >= 10:
                html_by_date[m["time"][:10]] += 1

    warnings = []
    if recall_you_senders:
        warnings.append(
            f"检测到 '你撤回了一条消息 / 系统违规撤回' 共 {sum(recall_you_senders.values())} 条，"
            f"记录归属分布={dict(recall_you_senders)}。"
            "请结合上下文核验导出者视角：部分爬虫会将居中系统提示错误归入对方账号名下。"
        )
    if html_leaks:
        top_dates = html_by_date.most_common(5)
        warnings.append(
            f"检测到 HTML/DOM 残留行共 {len(html_leaks)} 条（集中日期: {top_dates}），"
            "局部区段可能存在说话人错标或内容截断，精读时须按引用上下文复核。"
        )

    return {
        "recall_count": len(recalls),
        "recall_samples": recalls[:15],
        "html_leak_count": len(html_leaks),
        "html_by_date": dict(html_by_date),
        "warnings": warnings,
    }


def align_extra_jsonl(
    primary: List[Dict[str, Any]],
    extra_path: str,
    target_label: str,
    other_label: str,
    out_path: str,
    match_threshold: float = 0.7,
) -> Dict[str, Any]:
    """对齐补充 JSONL 对话流，抽离主记录之外的补充 Session 并锚定推断时间窗口。"""
    line_times: Dict[str, List[str]] = defaultdict(list)
    for m in primary:
        ct = m["clean_content"]
        if len(ct) >= 8:
            line_times[ct].append(m["time"])
    unique_line_time = {k: v[0] for k, v in line_times.items() if len(v) == 1}

    sessions: List[Dict[str, Any]] = []
    with open(extra_path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if isinstance(obj, dict) and isinstance(obj.get("messages"), list):
                sessions.append(obj)

    anchors = []
    for s_idx, sess in enumerate(sessions):
        tot = 0
        matched = 0
        times = []
        for msg in sess["messages"]:
            for sub in str(msg.get("content", "")).split("\n"):
                sc = clean_text(sub)
                if len(sc) >= 8:
                    tot += 1
                    if sc in line_times:
                        matched += 1
                    if sc in unique_line_time:
                        times.append(unique_line_time[sc])
        ratio = matched / tot if tot else 0.0
        tmin = min(times) if times else None
        tmax = max(times) if times else None
        anchors.append((s_idx, ratio, tmin, tmax, len(sess["messages"])))

    extra_meta = []
    total_chars = 0
    with open(out_path, "w", encoding="utf-8") as out:
        for i, (s_idx, ratio, tmin, tmax, turns) in enumerate(anchors):
            if ratio < match_threshold:
                prev_t = next(
                    (
                        anchors[j][3]
                        for j in range(i - 1, -1, -1)
                        if anchors[j][1] >= match_threshold and anchors[j][3]
                    ),
                    "START",
                )
                next_t = next(
                    (
                        anchors[j][2]
                        for j in range(i + 1, len(anchors))
                        if anchors[j][1] >= match_threshold and anchors[j][2]
                    ),
                    "END",
                )
                hdr = (
                    f"\n================ SESSION {s_idx:03d} | turns={turns} | "
                    f"主记录重合率={ratio:.0%} | 推断时间窗口: {prev_t} ~ {next_t} ================\n"
                )
                out.write(hdr)
                total_chars += len(hdr)
                for msg in sessions[s_idx]["messages"]:
                    role = msg.get("role", "")
                    who = target_label if role == "assistant" else other_label
                    line = f"[{who}] {clean_text(msg.get('content', ''))}\n"
                    out.write(line)
                    total_chars += len(line)
                extra_meta.append(
                    {
                        "session_idx": s_idx,
                        "turns": turns,
                        "match_ratio": round(ratio, 3),
                        "window_start": prev_t,
                        "window_end": next_t,
                    }
                )

    return {
        "total_sessions": len(sessions),
        "extra_sessions_count": len(extra_meta),
        "extra_total_chars": total_chars,
        "extra_file": out_path,
        "sessions": extra_meta,
    }


def build_chunks(
    messages: List[Dict[str, Any]],
    target_sender: str,
    target_label: str,
    other_label: str,
    num_chunks: int,
    out_dir: str,
) -> List[Dict[str, Any]]:
    """按日期边界尽量均衡地将主时间线切分为 N 个可读文本切片。"""
    by_day: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for m in messages:
        day = m["time"][:10] if len(m["time"]) >= 10 else "UNKNOWN"
        by_day[day].append(m)

    days = sorted(by_day.keys())
    if not days:
        return []

    num_chunks = max(1, min(num_chunks, len(days)))
    total_chars = sum(len(m["clean_content"]) + 20 for m in messages)
    target_per_chunk = total_chars / num_chunks

    groups: List[List[str]] = []
    cur_group: List[str] = []
    cur_chars = 0
    for idx_d, d in enumerate(days):
        d_chars = sum(len(m["clean_content"]) + 20 for m in by_day[d])
        remaining_days = len(days) - idx_d
        remaining_slots = num_chunks - len(groups)
        if cur_group and (
            (cur_chars + d_chars > target_per_chunk * 1.15 and remaining_slots > 1)
            or remaining_days == remaining_slots - 1
        ):
            groups.append(cur_group)
            cur_group = [d]
            cur_chars = d_chars
        else:
            cur_group.append(d)
            cur_chars += d_chars
    if cur_group:
        groups.append(cur_group)

    chunk_infos = []
    for p_idx, g_days in enumerate(groups, start=1):
        start_d, end_d = g_days[0], g_days[-1]
        safe_s = re.sub(r"[^0-9A-Za-z]", "", start_d) or f"start{p_idx}"
        safe_e = re.sub(r"[^0-9A-Za-z]", "", end_d) or f"end{p_idx}"
        fname = f"phase{p_idx}_{safe_s}_{safe_e}.txt"
        fpath = os.path.join(out_dir, fname)
        subset = [m for d in g_days for m in by_day[d]]
        written_chars = 0
        with open(fpath, "w", encoding="utf-8") as out:
            prev_day = ""
            prev_dt = None
            for m in subset:
                day = m["time"][:10] if len(m["time"]) >= 10 else "UNKNOWN"
                dt = m["dt"]
                if day != prev_day:
                    out.write(f"\n========== {day} ==========\n")
                    prev_day = day
                elif prev_dt and dt and (dt - prev_dt).total_seconds() >= 3600:
                    gap_h = (dt - prev_dt).total_seconds() / 3600.0
                    out.write(f"--- [间隔 {gap_h:.1f} 小时] ---\n")
                prev_dt = dt
                who = target_label if m["sender"] == target_sender else other_label
                t_short = m["time"][11:16] if len(m["time"]) >= 16 else m["time"]
                line = f"{t_short} [{who}] {m['clean_content']}\n"
                out.write(line)
                written_chars += len(line)
        chunk_infos.append(
            {
                "phase": p_idx,
                "start_date": start_d,
                "end_date": end_d,
                "file": fpath,
                "msg_count": len(subset),
                "chars": written_chars,
                "days": g_days,
            }
        )
    return chunk_infos


def compute_metrics(
    messages: List[Dict[str, Any]],
    target_sender: str,
    chunk_infos: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """计算 24 小时作息、逐日互动曲线与各阶段语言学防御指纹。"""
    hourly_target = [0] * 24
    hourly_other = [0] * 24
    daily = defaultdict(
        lambda: {"t_n": 0, "o_n": 0, "t_c": 0, "o_c": 0, "t_late": 0, "replies": []}
    )

    prev_is_target: Optional[bool] = None
    prev_dt: Optional[datetime] = None

    for m in messages:
        is_t = m["sender"] == target_sender
        day = m["time"][:10] if len(m["time"]) >= 10 else "UNKNOWN"
        dt = m["dt"]
        clen = len(m["clean_content"])

        if is_t:
            daily[day]["t_n"] += 1
            daily[day]["t_c"] += clen
            if dt:
                hourly_target[dt.hour] += 1
                if 0 <= dt.hour < 5:
                    daily[day]["t_late"] += 1
                if prev_is_target is False and prev_dt:
                    diff = (dt - prev_dt).total_seconds()
                    if 0 <= diff <= 3600:
                        daily[day]["replies"].append(diff)
        else:
            daily[day]["o_n"] += 1
            daily[day]["o_c"] += clen
            if dt:
                hourly_other[dt.hour] += 1

        prev_is_target = is_t
        prev_dt = dt

    daily_series = []
    for d in sorted(daily.keys()):
        s = daily[d]
        rs = sorted(s["replies"])
        med_rep = round(rs[len(rs) // 2], 1) if rs else None
        char_ratio = round(s["t_c"] / s["o_c"], 3) if s["o_c"] > 0 else None
        daily_series.append(
            {
                "date": d,
                "target_msgs": s["t_n"],
                "other_msgs": s["o_n"],
                "target_avg_len": round(s["t_c"] / max(s["t_n"], 1), 1),
                "other_avg_len": round(s["o_c"] / max(s["o_n"], 1), 1),
                "char_ratio": char_ratio,
                "median_reply_sec": med_rep,
                "target_late_0_5": s["t_late"],
            }
        )

    phase_metrics = []
    for ci in chunk_infos:
        day_set = set(ci["days"])
        sub = [
            m
            for m in messages
            if (m["time"][:10] if len(m["time"]) >= 10 else "UNKNOWN") in day_set
        ]
        t_msgs = [m for m in sub if m["sender"] == target_sender]
        o_msgs = [m for m in sub if m["sender"] != target_sender]
        t_n = len(t_msgs)
        t_c = sum(len(m["clean_content"]) for m in t_msgs)
        o_c = sum(len(m["clean_content"]) for m in o_msgs)
        late_t = sum(1 for m in t_msgs if m["dt"] and 0 <= m["dt"].hour < 5)

        ling_rates = {}
        for k, pat in LINGUISTIC_MARKERS.items():
            cnt = sum(1 for m in t_msgs if re.search(pat, m["clean_content"], re.IGNORECASE))
            ling_rates[k] = round(cnt / max(t_n, 1) * 100, 1)
        ling_rates["长消息(>=30字)"] = round(
            sum(1 for m in t_msgs if len(m["clean_content"]) >= 30) / max(t_n, 1) * 100, 1
        )

        theme_counts = {}
        for k, pat in PSYCH_THEMES.items():
            cnt = sum(1 for m in t_msgs if re.search(pat, m["clean_content"], re.IGNORECASE))
            theme_counts[k] = cnt

        phase_metrics.append(
            {
                "phase": ci["phase"],
                "range": f"{ci['start_date']} ~ {ci['end_date']}",
                "target_msgs": t_n,
                "other_msgs": len(o_msgs),
                "target_avg_len": round(t_c / max(t_n, 1), 1),
                "other_avg_len": round(o_c / max(len(o_msgs), 1), 1),
                "char_ratio": round(t_c / max(o_c, 1), 3),
                "late_night_0_5_pct": round(late_t / max(t_n, 1) * 100, 1),
                "linguistic_pct": ling_rates,
                "theme_counts": theme_counts,
            }
        )

    return {
        "hourly_target": hourly_target,
        "hourly_other": hourly_other,
        "daily_series": daily_series,
        "phase_metrics": phase_metrics,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="聊天记录双源对齐、法证勘误、分阶段切片与临床心理量化工具"
    )
    parser.add_argument("--primary", required=True, help="主聊天记录文件路径（JSON/JSONL/TXT）")
    parser.add_argument("--extra", default="", help="可选：补充多渠道对话流文件（messages 格式 JSONL）")
    parser.add_argument(
        "--target-sender",
        default="",
        help="重点分析对象在主记录中的 sender 原名（留空则自动选消息数第 2 位）",
    )
    parser.add_argument("--target-label", default="对象A", help="切片输出中目标对象的显示标签")
    parser.add_argument("--other-label", default="对象B", help="切片输出中互动另一方的显示标签")
    parser.add_argument("--chunks", type=int, default=6, help="主时间线切分的阶段数量（默认 6）")
    parser.add_argument("--out-dir", required=True, help="输出切片与 summary.json 的目录路径")
    parser.add_argument("--json", action="store_true", help="仅向标准输出打印完整 summary JSON")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    messages = load_primary_messages(args.primary)
    if not messages:
        print("错误：主文件中未解析出任何有效消息。", file=sys.stderr)
        return 1

    sender_counts = Counter(m["sender"] for m in messages)
    ranked = [s for s, _ in sender_counts.most_common()]
    target_sender = args.target_sender or (ranked[1] if len(ranked) > 1 else ranked[0])

    forensics = scan_forensics(messages)
    chunk_infos = build_chunks(
        messages,
        target_sender=target_sender,
        target_label=args.target_label,
        other_label=args.other_label,
        num_chunks=args.chunks,
        out_dir=args.out_dir,
    )
    metrics = compute_metrics(messages, target_sender=target_sender, chunk_infos=chunk_infos)

    extra_info = None
    if args.extra:
        extra_out = os.path.join(args.out_dir, "extra_channel_sessions.txt")
        extra_info = align_extra_jsonl(
            primary=messages,
            extra_path=args.extra,
            target_label=args.target_label,
            other_label=args.other_label,
            out_path=extra_out,
        )

    valid_times = [m["time"] for m in messages if m["time"]]
    summary = {
        "primary_file": os.path.basename(args.primary),
        "total_messages": len(messages),
        "sender_counts": dict(sender_counts),
        "target_sender": target_sender,
        "time_range": [
            min(valid_times) if valid_times else "",
            max(valid_times) if valid_times else "",
        ],
        "active_days": len(metrics["daily_series"]),
        "forensics": forensics,
        "chunks": [{k: v for k, v in ci.items() if k != "days"} for ci in chunk_infos],
        "extra_alignment": extra_info,
        "metrics": metrics,
    }

    summary_path = os.path.join(args.out_dir, "summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    print("=== 预处理与法证扫描完成 ===")
    print(
        f"主记录消息总数: {len(messages)} | 活跃天数: {summary['active_days']} | "
        f"时间范围: {summary['time_range'][0]} ~ {summary['time_range'][1]}"
    )
    print(f"发送者分布: {dict(sender_counts)} | 目标分析对象: {target_sender} ({args.target_label})")
    if forensics["warnings"]:
        print("\n[!] 数据法证预警:")
        for w in forensics["warnings"]:
            print(f"  - {w}")
    else:
        print("\n[OK] 未检出明显撤回视角错归或 DOM 残留伪影。")

    print(f"\n=== 已生成 {len(chunk_infos)} 个时间线切片 ===")
    for ci in chunk_infos:
        print(
            f"  Phase {ci['phase']}: {ci['start_date']} ~ {ci['end_date']} | "
            f"{ci['msg_count']:4d} 条 | {ci['chars']:6d} 字 -> {ci['file']}"
        )
    if extra_info:
        print(
            f"  补充渠道对齐: 共 {extra_info['total_sessions']} 段，抽取非重合补充段 "
            f"{extra_info['extra_sessions_count']} 段 ({extra_info['extra_total_chars']} 字) "
            f"-> {extra_info['extra_file']}"
        )

    print("\n=== 目标对象分阶段核心心理与语言学指标 ===")
    for pm in metrics["phase_metrics"]:
        lp = pm["linguistic_pct"]
        print(
            f"  P{pm['phase']} ({pm['range']}): 目标={pm['target_msgs']}条(均{pm['target_avg_len']}字) / "
            f"对方={pm['other_msgs']}条(均{pm['other_avg_len']}字) | 字数比={pm['char_ratio']} | "
            f"深夜0-5点={pm['late_night_0_5_pct']}% | 缓冲={lp['幽默/轻松缓冲']}% | "
            f"自我'我'={lp['自我指代(我)']}% | 回避={lp['回避/抽离/缓冲']}% | "
            f"反击={lp['负面情绪/边界反击']}%"
        )
    print(f"\n完整结构化结果已写入: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
