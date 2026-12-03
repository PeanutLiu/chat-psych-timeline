# 豆包（Doubao）导入与使用指南

本技能（`chat-psych-timeline`）严格遵循开放 Agent Skill 规范，无第三方 Python 依赖、无平台专有工具硬绑定，可直接导入**豆包 PC 客户端**使用，也可在**豆包网页版 / 移动端**零代码运行。

---

## 方式一：豆包 PC 客户端导入整个 Skill（推荐）

1. 在 GitHub 仓库页面点击 **`Code` -> `Download ZIP`** 下载压缩包（或执行 `git clone`）。
2. 打开豆包 PC 客户端，进入 **「插件·技能·伙伴」 -> 「我的技能」**。
3. 点击 **「新建 / 上传技能」**，将包含 `SKILL.md`、`references/`、`scripts/` 的整个文件夹或 `.zip` 包直接上传导入。
4. 导入完成后，在对话中直接附上你的聊天记录文件（支持 `.json` / `.jsonl` / `.txt`），发送类似指令即可自动触发：
   > 请使用 `chat-psych-timeline` 技能，以临床心理医生视角按时间线分析这份聊天记录中【对象名】的心理状态演变，先做法证勘误再分阶段全量分析。

### 豆包联网直接拉取指令（如客户端支持自动拉取仓库）
```text
请从 GitHub 获取并安装技能 chat-psych-timeline：
仓库地址：https://github.com/<owner>/chat-psych-timeline
1. 读取根目录 SKILL.md 及 references/ 下的临床参考手册；
2. 检查 scripts/analyze_chat_metrics.py（仅依赖 Python 3.9+ 标准库）；
3. 安装后告诉我如何开始使用。
```

---

## 方式二：豆包网页版 / 移动端（无代码沙盒纯对话模式）

如果当前使用的豆包版本暂不支持上传技能目录或运行 Python 脚本：
1. 将本仓库中的 `SKILL.md` 与 `references/clinical_frameworks.md` 作为附件（或复制核心指令）发送给豆包；
2. 上传需要分析的聊天记录文本/JSON 文件，并告诉豆包：
   > 请严格按照上述技能规范的「模式 C（纯对话模式）」执行：先排查撤回视角与记录截断等法证问题，再按时间段顺序逐段精读（不要抽样跳过），最后给出完整的心理时间线分析、依恋与防御机制剖析及风险提示。

---

## 兼容性设计说明

- **零第三方依赖**：`scripts/analyze_chat_metrics.py` 仅使用 Python 标准库，在豆包代码沙盒或本机 Python 3.9+ 环境中开箱即用。
- **单会话顺序降级**：不依赖专有多 Agent 接口，在豆包单对话窗口下会自动切换为“按切片顺序逐段精读 + 汇总”，不卡壳、不报错。
- **多格式兼容**：同时支持社交平台 JSON 数组、OpenAI `messages` 格式 JSONL，以及微信/QQ 常见纯文本导出 `.txt`。
- **原生图表渲染**：报告默认使用 Markdown 表格与 Mermaid 时间线流程图，豆包客户端可直接渲染；如需交互式网页版，可要求生成零外链纯内联 HTML 文件离线打开。
