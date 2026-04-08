---
name: codex-history-report
description: Analyze Codex transcript history, cluster recurring workflows, identify stable usage patterns, and turn the result into a structured HTML report. Use when Codex needs to scan `~/.codex/sessions/**/*.jsonl` and `~/.codex/archived_sessions/*.jsonl`, summarize how the user actually works, recommend which patterns belong in a Skill, Plugin / MCP server, Agent / Automation, or `AGENTS.md`, and render a shareable HTML report.
---

# Codex History Report

## Overview

这个 skill 的核心是三步：

1. 抽 transcript 证据
2. 用 Codex 做工作流分析
3. 把分析结果渲染成旧版洞察 HTML

脚本只负责“抽证据”和“渲染”，不负责把整份洞察写死在代码里。
最终 HTML 需要保留旧版页面的章节结构和样式，不走极简摘要页。

## Workflow

1. 先确认用户要的是：
   - 纯分析结论
   - 结构化 JSON
   - 可分享的 HTML 报告
2. 运行 `scripts/extract_session_facts.py`，从 `~/.codex/sessions/**/*.jsonl` 和 `~/.codex/archived_sessions/*.jsonl` 抽取 evidence JSON。
3. 把 transcript 文件当作主来源；`session_index.jsonl` 和 `history.jsonl` 只作为辅助元数据。
4. 忽略重复 system / developer boilerplate，除非它们揭示了稳定偏好或长期约束。
5. 读取以下参考文件：
   - `references/analysis-prompt.md`
   - `references/report-playbook.md`
   - `references/report-schema.md`
6. 基于 evidence JSON 进行分析，输出符合 `report-schema.md` 的旧版报告 JSON。
7. 如果用户需要 HTML，运行 `scripts/render_report.py` 把报告 JSON 渲染成旧版洞察页面。
8. 检查 HTML 是否和 evidence 对得上，必要时调整报告 JSON 再重渲染。

## Commands

常用命令：

```bash
# Step 1: 抽取 transcript 证据
python3 skills/codex-history-report/scripts/extract_session_facts.py
python3 skills/codex-history-report/scripts/extract_session_facts.py --output /tmp/codex-history-evidence.json

# Step 3: 把分析结果 JSON 渲染成 HTML
python3 skills/codex-history-report/scripts/render_report.py --input /tmp/codex-history-report.json
python3 skills/codex-history-report/scripts/render_report.py --input /tmp/codex-history-report.json --output ./reports/codex-history-report.html
```

如果 transcript 不在默认位置，再加 `--source-root`：

```bash
python3 skills/codex-history-report/scripts/extract_session_facts.py \
  --source-root ~/.codex/sessions \
  --source-root ~/.codex/archived_sessions
```

## Output Expectations

- 结论必须来自 transcript 行为，不是关键词拼贴
- 工作流聚类优先保留高信号模式
- 要区分顶层用户工作流与内部子代理探索
- 报告 JSON 必须能支撑旧版页面的完整章节：
  - 一眼看完
  - 你在做什么
  - 你如何使用 Codex
  - 令人印象深刻的事
  - 新的使用方式
  - 需要改进的地方
  - 更适合你的用法
  - 未来展望
- `features` 和 `horizon` 必须包含可复制 prompt
- `frictions` 需要同时提供说明文案和图表数据

## References

- `references/analysis-prompt.md`
  用于分析 evidence JSON 并产出报告 JSON
- `references/report-playbook.md`
  用于约束聚类、归类和写作方式
- `references/report-schema.md`
  用于定义渲染器吃的报告 JSON 结构

## Legacy

`scripts/build_usage_report.py` 仍然可以作为快速基线脚本使用。当前 `scripts/render_report.py` 直接复用它的旧版 HTML 模板，因此页面风格与章节结构会保持一致。
