# Analysis Prompt

当你已经拿到 `scripts/extract_session_facts.py` 产出的 evidence JSON 后，用下面这套思路生成最终报告数据。

目标不是输出一个极简摘要，而是输出一份**符合旧版洞察页面章节结构**的完整报告 JSON。

## 分析步骤

### Step 1 — 读取证据

- 把 evidence JSON 当作主来源
- 优先看：
  - `meta`
  - `summary`
  - `workflow_candidates`
  - `persistent_pattern_signals`
  - `sessions`

### Step 2 — 找高信号模式

你要从 evidence 里识别：

- 高频工作流
- 重复出现的工具链
- 稳定偏好
- 外部依赖模式
- delegation / automation 信号
- 哪些东西更像 Skill
- 哪些东西更像 Plugin / MCP
- 哪些东西更像 Agent / Automation
- 哪些东西其实应该沉淀进 `AGENTS.md`

### Step 3 — 产出旧版页面 schema

不要输出简化版 schema。  
必须输出符合 `references/report-schema.md` 的完整对象，也就是旧版页面需要的那一整套字段：

- `glance_sections`
- `nav`
- `stats`
- `charts`
- `work_areas`
- `usage_paragraphs`
- `key_insight`
- `wins_intro`
- `wins`
- `patterns_intro`
- `patterns`
- `frictions_intro`
- `friction_notes_title`
- `friction_notes`
- `frictions`
- `features_intro`
- `features`
- `horizon_intro`
- `horizon`

## 写作要求

- 所有判断都必须能回到 transcript 行为
- 优先高信号 workflow，不要堆小类目
- 区分顶层用户工作流和子代理探索
- `wins` 写强项，不要写成泛泛夸奖
- `patterns` 写“正在形成的新工作方式”
- `frictions` 写真实存在的摩擦和浪费点
- `features` 必须给出可复制 prompt
- `horizon` 写下一阶段值得 operator 化的机会

## 图表要求

`charts` 里至少要填这些图：

- `top_workflows`
- `top_repos`
- `top_tools`
- `top_sequences`
- `top_skills`
- `top_mcp`
- `friction_signals`

每个 chart 都用：

```json
{
  "title": "主要工作流",
  "color": "#2563eb",
  "items": [
    {
      "label": "仓库探索 / 调查",
      "value": 95
    }
  ]
}
```

## 可直接复用的提示词

```text
基于我提供的 Codex history evidence JSON，生成一份符合旧版 Codex 洞察页面结构的报告 JSON。

要求：
1. 只依据 evidence JSON 中的 transcript 行为信号做判断
2. 识别高频 workflow、稳定偏好、外部依赖模式和潜在自动化机会
3. 区分 Skill / Plugin / MCP server / Agent / Automation / AGENTS.md 各自更适合承载什么
4. 输出必须符合 report-schema.md 定义的完整旧版 schema
5. 不要输出极简版 summary-only schema

质量标准：
- 具体，不要空泛
- 优先高信号模式
- 不要把子代理默认当成独立顶层 workflow
- 每个结论都尽量能回溯到 transcript 行为
- features 和 horizon 都要给出可复制 prompt
```
