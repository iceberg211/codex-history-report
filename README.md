# codex-history-report

`codex-history-report` 是一个用于分析 Codex 历史对话记录的 skill。

它会读取当前用户本机的 Codex transcript，归纳常见任务类型、工具使用方式、重复工作流、长期偏好和自动化机会，并生成结构化 JSON 报告与 HTML 页面。

## 功能

- 扫描 `~/.codex/sessions/**/*.jsonl` 和 `~/.codex/archived_sessions/*.jsonl`
- 提取 tools、MCP、skills、apps/connectors、委派、自动化等信号
- 识别高频工作流、重复工具链和稳定使用习惯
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
│   ├── extract_session_facts.py # 提取 transcript 证据
│   ├── render_report.py         # 根据报告 JSON 渲染 HTML
│   ├── run_full_report.py       # 本地辅助脚本
│   └── build_usage_report.py    # HTML 模板与渲染函数
└── references/
    ├── analysis-prompt.md       # 分析提示词
    ├── report-playbook.md       # 报告写作规则
    └── report-schema.md         # 报告 JSON 字段说明
```

## 使用

### 在 Codex 中使用

直接调用这个 skill。Codex 会完成这几个步骤：

1. 读取本机 transcript
2. 归纳使用模式和工作流
3. 生成报告 JSON
4. 渲染 HTML 报告

### 命令行使用

如果你需要单独提取证据：

```bash
python3 scripts/extract_session_facts.py
python3 scripts/extract_session_facts.py --output ./reports/codex-history-evidence.json
```

如果你已经有报告 JSON，直接渲染 HTML：

```bash
python3 scripts/render_report.py --input ./reports/codex-history-report.json --output ./reports/codex-history-report.html
```

如果你想在本地先准备 evidence，或者在已有报告 JSON 时顺手渲染 HTML：

```bash
python3 scripts/run_full_report.py
python3 scripts/run_full_report.py --skip-extract
```

如果 transcript 不在默认位置：

```bash
python3 scripts/extract_session_facts.py \
  --source-root ~/.codex/sessions \
  --source-root ~/.codex/archived_sessions
```

## 数据范围

- 默认只读取当前用户本机的 Codex transcript
- 默认只在本地生成 evidence、report JSON 和 HTML
- 不会自动把 transcript 上传到外部服务
