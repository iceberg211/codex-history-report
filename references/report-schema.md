# Report Schema

## 目标

这个 schema 是给旧版洞察页面使用的输入格式，直接对应 [scripts/build_usage_report.py](/Users/hewei/Documents/GitHub/codex-history-report/scripts/build_usage_report.py) 里的 HTML 模板和 [scripts/render_report.py](/Users/hewei/Documents/GitHub/codex-history-report/scripts/render_report.py) 的渲染行为。

重点不是做一个极简摘要页，而是保留原来的完整章节结构：

- 一眼看完
- 你在做什么
- 你如何使用 Codex
- 令人印象深刻的事
- 新的使用方式
- 需要改进的地方
- 更适合你的用法
- 未来展望

## 顶层结构

报告 JSON 需要包含以下字段：

```json
{
  "profile": "usage-insights",
  "title": "Codex 使用洞察",
  "meta": {
    "total_sessions": 318,
    "date_range": "2025-08-10 to 2026-04-08",
    "days_span": 243,
    "report_generated_at": "2026-04-09 00:40",
    "source_roots": [
      "/Users/hewei/.codex/sessions",
      "/Users/hewei/.codex/archived_sessions"
    ]
  },
  "glance_sections": [],
  "nav": [],
  "stats": [],
  "charts": {},
  "work_areas": [],
  "usage_paragraphs": [],
  "key_insight": "",
  "wins_intro": "",
  "wins": [],
  "patterns_intro": "",
  "patterns": [],
  "frictions_intro": "",
  "friction_notes_title": "",
  "friction_notes": [],
  "frictions": [],
  "features_intro": "",
  "features": [],
  "horizon_intro": "",
  "horizon": []
}
```

## 字段说明

### `profile`

- 固定写 `usage-insights`

### `meta`

- `total_sessions`: number
- `date_range`: string
- `days_span`: number
- `report_generated_at`: string
- `source_roots`: string[]

### `glance_sections`

用于渲染“一眼看完”区域。每项包含：

```json
{
  "lead": "你主要在做什么：",
  "body": "一句到两句浓缩总结。",
  "href": "#section-work",
  "cta": "你在做什么 ->"
}
```

建议保留 4 到 5 项。

### `nav`

用于顶部导航，每项包含：

```json
{
  "href": "#section-work",
  "label": "你在做什么"
}
```

### `stats`

用于顶部统计条，每项包含：

```json
{
  "value": 318,
  "label": "会话数"
}
```

### `charts`

必须包含下面这些键：

- `top_workflows`
- `top_repos`
- `top_tools`
- `top_sequences`
- `top_skills`
- `top_mcp`
- `friction_signals`

每个 chart 对象格式如下：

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

### `work_areas`

用于“你在做什么”板块。每项包含：

```json
{
  "name": "市场与技术分析工作流",
  "count": 53,
  "desc": "这一类工作的大意与代表性描述。"
}
```

### `usage_paragraphs`

- string[]
- 建议 2 到 4 段
- 用于“你如何使用 Codex”

### `key_insight`

- string
- 用于“关键模式”高亮框

### `wins_intro`

- string
- 用于“令人印象深刻的事”引导段

### `wins`

每项包含：

```json
{
  "title": "你已经不只是把 Codex 用在本地改代码",
  "desc": "一段具体、基于证据的说明。"
}
```

### `patterns_intro`

- string

### `patterns`

每项包含：

```json
{
  "title": "从读代码到操作代码库",
  "summary": "一句高度概括。",
  "detail": "进一步解释这个新模式意味着什么。"
}
```

### `frictions_intro`

- string

### `friction_notes_title`

- string

### `friction_notes`

- string[]
- 用于摩擦图旁边的说明列表

### `frictions`

每项包含：

```json
{
  "title": "探索停在调查阶段（42）",
  "summary": "解释为什么这是问题。",
  "bullets": [
    "一个改进建议",
    "另一个改进建议"
  ]
}
```

### `features_intro`

- string

### `features`

每项包含：

```json
{
  "title": "调查型会话要带着终点开始",
  "summary": "适合什么场景。",
  "why": "为什么适合你。",
  "impact": "这样做会改变什么。",
  "prompt": "可以直接复制给 Codex 的 prompt。"
}
```

### `horizon_intro`

- string

### `horizon`

每项包含：

```json
{
  "title": "发布与上线前检查可以变成自治 operator",
  "possible": "这个方向为什么成立。",
  "tip": "怎么开始。",
  "prompt": "可复制 prompt。"
}
```

## 渲染约束

- [scripts/render_report.py](/Users/hewei/Documents/GitHub/codex-history-report/scripts/render_report.py) 直接调用旧模板渲染器，所以字段名必须完全对齐。
- 这份 schema 不是极简摘要版；它本来就要求更完整的 narrative 和章节数据。
- 如果某个章节没有内容，也建议保留字段，并给出空数组或空字符串，避免渲染时报错。

## 生成建议

- `glance_sections` 先概括，再通过 `href` 指向下方章节
- `work_areas` 保留 3 到 5 个主工作域
- `usage_paragraphs` 聚焦“你怎么用 Codex”，不要和 `wins` 混写
- `wins` 写强项
- `patterns` 写正在形成的新模式
- `frictions` 写真实摩擦
- `features` 写“更适合你的 prompt / workflow”
- `horizon` 写下一阶段 operator 化机会
