---
name: codex-history-report
description: 分析 Codex 历史对话记录，识别高频工作流、工具使用方式、长期偏好与自动化机会，并生成结构化 JSON 报告和 HTML 页面。适用于需要扫描 `~/.codex/sessions/**/*.jsonl` 与 `~/.codex/archived_sessions/*.jsonl`、总结实际使用模式并输出可视化结果的场景。
---

# Codex History Report

## Overview

这个 skill 用来分析当前用户本机的 Codex 历史 transcript，并直接输出报告 JSON 与 HTML 页面。

当触发这个 skill 时，Codex 应该自己完成分析，不要停在中间产物，也不要把用户再交回去做第二次提示词拼装。

## When To Use

当用户提出类似需求时使用这个 skill：

- 分析我的 Codex 历史对话
- 看看我平时都在用 Codex 做什么
- 总结我的工作流、技能使用方式、MCP 使用情况
- 生成我的 Codex 使用报告
- 做一个 Codex 使用画像或 HTML 报告

## Workflow

1. 读取 `~/.codex/sessions/**/*.jsonl` 和 `~/.codex/archived_sessions/*.jsonl`。
2. 如果 transcript 数量较多，先运行 `scripts/extract_session_facts.py` 提取 evidence JSON。
3. 读取以下参考文件：
   - `references/analysis-prompt.md`
   - `references/report-playbook.md`
   - `references/report-schema.md`
4. 由 Codex 直接基于 transcript 或 evidence JSON 完成分析，生成报告 JSON。
5. 运行 `scripts/render_report.py` 输出 HTML。
6. 检查 HTML 中的章节、统计和结论是否与 evidence 对齐。

## Commands

常用命令：

```bash
# 提取 evidence
python3 scripts/extract_session_facts.py
python3 scripts/extract_session_facts.py --output /tmp/codex-history-evidence.json

# 渲染 HTML
python3 scripts/render_report.py --input /tmp/codex-history-report.json
python3 scripts/render_report.py --input /tmp/codex-history-report.json --output ./reports/codex-history-report.html
```

如果 transcript 不在默认位置：

```bash
python3 scripts/extract_session_facts.py \
  --source-root ~/.codex/sessions \
  --source-root ~/.codex/archived_sessions
```

如果只想在本地先准备 evidence，或者在已有报告 JSON 时顺手渲染 HTML：

```bash
python3 scripts/run_full_report.py
python3 scripts/run_full_report.py --skip-extract
```

## Output Expectations

- 结论必须来自 transcript 行为证据
- 要区分顶层用户工作流与子代理探索
- 工作流优先聚焦高频、可复用、信号明确的模式
- 不要把流程停在 evidence 提取或中间说明文件
- HTML 页面至少包含这些章节：
  - 一眼看完
  - 你在做什么
  - 你如何使用 Codex
  - 令人印象深刻的事
  - 新的使用方式
  - 需要改进的地方
  - 更适合你的用法
  - 未来展望
- `features` 和 `horizon` 需要给出可直接使用的 prompt
- 输出文件默认保留在本地，不要默认发送到外部服务

## References

- `references/analysis-prompt.md`
- `references/report-playbook.md`
- `references/report-schema.md`
