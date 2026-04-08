# codex-history-report

`codex-history-report` 是一个用于分析 Codex 历史 transcript 的 skill。

它的目标很明确：

1. 收集 Codex 历史会话数据
2. 识别重复工作流和稳定使用习惯
3. 输出结构化报告
4. 渲染成更适合阅读和分享的 HTML

这个仓库现在采用的是“三层分离”方案：

- 证据提取层：只负责扫描 transcript，输出 evidence JSON
- 分析层：由 Codex 基于 evidence JSON 做归纳
- 展示层：只负责把报告 JSON 渲染成旧版洞察 HTML

## 目录结构

```text
.
├── SKILL.md
├── agents/openai.yaml
├── scripts/
│   ├── build_usage_report.py        # 旧的 heuristic 基线脚本
│   ├── extract_session_facts.py     # 新的 transcript 证据提取脚本
│   └── render_report.py             # 新的 HTML 渲染脚本
└── references/
    ├── analysis-prompt.md           # Codex 分析提示词
    ├── report-playbook.md           # 聚类与归类规则
    └── report-schema.md             # 报告 JSON schema
```

## 推荐工作流

### Step 1: 抽 transcript 证据

```bash
python3 scripts/extract_session_facts.py
```

默认输出：

- `./codex-history-evidence.json`

默认扫描：

- `~/.codex/sessions/**/*.jsonl`
- `~/.codex/archived_sessions/*.jsonl`

### Step 2: 用 Codex 分析 evidence JSON

读取：

- `references/analysis-prompt.md`
- `references/report-playbook.md`
- `references/report-schema.md`

然后让 Codex 基于 `codex-history-evidence.json` 产出一份符合 `report-schema.md` 的报告 JSON。

### Step 3: 渲染 HTML

```bash
python3 scripts/render_report.py --input /path/to/report.json
python3 scripts/render_report.py --input /path/to/report.json --output ./reports/codex-history-report.html
```

## 这个 skill 会分析什么

- tools 使用情况
- MCP servers 和外部集成
- skills 与 apps/connectors
- sub-agent / delegation
- automation / recurring workflow
- task types
- repeated tool chains
- workflow complexity
- 长期偏好、约束和工作方式

## 报告输出结构

HTML 展示保留旧版页面结构，对应这些章节：

- `一眼看完`
- `你在做什么`
- `你如何使用 Codex`
- `令人印象深刻的事`
- `新的使用方式`
- `需要改进的地方`
- `更适合你的用法`
- `未来展望`

## 适用场景

- 想系统复盘自己是怎么使用 Codex 的
- 想找出高频 workflow，判断该沉淀成 Skill 还是 Automation
- 想识别哪些长期偏好应该写进 `AGENTS.md`
- 想把分析结果做成结构化 HTML 报告

## 兼容路径

仓库里保留了旧脚本：

```bash
python3 scripts/build_usage_report.py
```

这个脚本仍然能快速产出一份 heuristic-only 报告。当前 `scripts/render_report.py` 直接复用它的旧版 HTML 模板，因此最终页面风格会和原来的 `codex-insights-report.html` 保持一致。
