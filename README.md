# chat-psych-timeline

一个零第三方依赖、完全脱敏、跨平台兼容（原生适配 **豆包 PC/网页版**、Antigravity、Claude Code、Codex 等 AI Agent）的 **临床心理学与心理动力学聊天记录时间线分析 Skill**。

它不只是让大模型“泛泛读几句聊天气氛”，而是把专业临床评估与数据法证工程结合为一套可复现的六步流水线：

- **数据法证先行**：自动扫描导出视角导致的“撤回/违规提示错归”、网页抓取 HTML/DOM 残留错标，以及多平台聊天记录的空白日跨渠道补全，避免把技术伪影错当成心理动摇或冷战。
- **量化心理与行为指纹**：纯 Python 标准库一键提取 24 小时昼夜活跃节律、逐日消息量、双方字数比（话语权受压/反转）、中位回复延迟，以及各阶段语言学防御指标（幽默缓冲、自我指代“我”、回避抽离、边界反击）。
- **分阶段全量精读**：按时间线均衡切分文本块，杜绝大模型长文抽样幻觉；有子代理环境时并行精读，单会话环境（如豆包）自动切换顺序精读。
- **双向对称心理动力学建模**：整合生物-心理-社会建档、依恋模式“伪标签”纠偏（防止盲目乱贴“回避型/操控狂”标签）、防御机制阶梯、双重束缚剖析，支持对对话双方做同等客观的对称评估。
- **临床风险分层与危机护航**：严格核实发言主体、分层预警躯体/情绪/安全风险，并内置针对当事人深夜复盘的去羞耻化危机护航协议。

> **免责声明**：本技能输出的所有内容均属于基于对话文本的心理学观察与动力学分析，**不构成任何正式的精神科临床诊断或医疗处方**。如遇急性情绪或安全危机，请第一时间寻求正规医疗机构或专业心理援助热线（如中国大陆 24 小时心理援助热线 **12356**）帮助。

---

## 目录结构

```text
chat-psych-timeline/
├── SKILL.md                             # 标准 Agent Skill 主入口
├── DOUBAO.md                            # 豆包 PC 版 / 网页版导入与使用指南
├── README.md                            # 项目说明
├── LICENSE                              # MIT License
├── .gitignore                           # 忽略真实聊天记录、切片与分析输出
├── fixtures/
│   ├── sample_chat.json                 # 全虚构脱敏主时间线测试样例
│   └── sample_extra.jsonl               # 全虚构脱敏补充渠道测试样例
├── references/
│   ├── clinical_frameworks.md           # 临床建档、依恋纠偏、防御分级与危机护航手册
│   └── workflow_templates.md            # 分阶段精读 Prompt 模板与零外链 HTML 仪表盘规范
├── scripts/
│   ├── analyze_chat_metrics.py          # 零依赖预处理、法证扫描、双源对齐与量化脚本
│   └── audit_skill_release.py           # 发布前三遍脱密与合规自检脚本
└── tests/
    └── test_analyze_chat_metrics.py     # 全虚构数据自动化单元测试
```

---

## 快速开始

### 1. 环境要求
- 脚本模式：Python 3.9+（纯标准库，无需 `pip install` 任何包），兼容 Windows / macOS / Linux。
- 纯对话模式（如豆包网页版/移动端）：无需安装任何本地环境，详见 [DOUBAO.md](./DOUBAO.md)。

### 2. 命令行离线运行示例（使用虚构测试样例）

```bash
python scripts/analyze_chat_metrics.py \
  --primary fixtures/sample_chat.json \
  --extra fixtures/sample_extra.jsonl \
  --target-sender "林小禾" \
  --target-label "对象A" \
  --other-label "对象B" \
  --chunks 2 \
  --out-dir ./output/demo
```

支持主记录格式：
- 标准 JSON 数组（自动识别常见字段 `time`/`timestamp`、`sender`/`author`/`role`、`content`/`text`/`message`）；
- 逐行 JSONL；
- 微信/QQ 等常见纯文本聊天导出（`.txt`）。

### 3. 运行测试与发布前三遍脱密自检

```bash
python -m unittest discover -s tests -v
python scripts/audit_skill_release.py
```

---

## 安装到主流 AI 客户端

- **豆包（PC 版 / 网页版）**：详见 [DOUBAO.md](./DOUBAO.md)（支持下载 ZIP 直接上传至「我的技能」）。
- **Antigravity / Claude Code / Codex / OpenClaw**：将本仓库克隆至本地技能目录（如 `~/.agents/skills/chat-psych-timeline` 或 `~/.claude/skills/chat-psych-timeline`）即可自动发现并加载。

## License

MIT
