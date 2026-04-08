# codex-history-report

`codex-history-report` 是一个用于分析 Codex 历史对话记录的 skill。

它会读取当前用户本机的 Codex transcript，识别常见任务类型、工具使用方式、重复工作流、稳定偏好和自动化机会，并生成结构化的 JSON 报告与 HTML 页面。

## 功能

- 扫描 `~/.codex/sessions/**/*.jsonl` 和 `~/.codex/archived_sessions/*.jsonl`
- 提取会话中的 tools、MCP、skills、apps/connectors、委派、自动化等信号
- 归纳高频工作流、重复工具链和长期使用习惯
- 生成报告 JSON
- 生成可阅读、可分享的 HTML 报告

HTML 报告包含这些章节：

- `一眼看完`
- `你在做什么`
- `你如何使用 Codex`
- `令人印象深刻的事`
- `新的使用方式`
- `需要改进的地方`
- `更适合你的用法`
- `未来展望`

## 结构

```text
.
├── SKILL.md
├── README.md
├── agents/openai.yaml
├── scripts/
│   ├── run_full_report.py       # 推荐入口，生成 evidence、分析任务包、HTML
│   ├── extract_session_facts.py # 提取 transcript 证据
│   ├── render_report.py         # 根据报告 JSON 渲染 HTML
│   └── build_usage_report.py    # HTML 模板与渲染函数
└── references/
    ├── analysis-prompt.md       # 分析提示词
    ├── report-playbook.md       # 报告写作规则
    └── report-schema.md         # 报告 JSON 字段说明
```

## 使用

### 快速开始

推荐直接运行：

```bash
python3 scripts/run_full_report.py
```

默认会在 `reports/` 下生成：

- `codex-history-evidence.json`
- `codex-history-analysis-request.md`
- `codex-history-report.html`（当 `codex-history-report.json` 已存在时）

### 生成完整报告

1. 运行：

```bash
python3 scripts/run_full_report.py
```

2. 让 Codex 读取以下文件，并写出 `reports/codex-history-report.json`：

- `references/analysis-prompt.md`
- `references/report-playbook.md`
- `references/report-schema.md`
- `reports/codex-history-evidence.json`

3. 再次运行：

```bash
python3 scripts/run_full_report.py --skip-extract
```

或者直接渲染：

```bash
python3 scripts/render_report.py --input reports/codex-history-report.json --output reports/codex-history-report.html
```

### 自定义路径

如果 transcript 不在默认位置：

```bash
python3 scripts/run_full_report.py \
  --source-root ~/.codex/sessions \
  --source-root ~/.codex/archived_sessions
```

如果要指定输出目录：

```bash
python3 scripts/run_full_report.py --output-dir ./reports
```

### 数据范围

- 默认只读取当前用户本机的 Codex transcript
- 默认只在本地生成 evidence、report JSON 和 HTML
- 不会自动把 transcript 上传到外部服务
