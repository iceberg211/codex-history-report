# Report Playbook

## 目标

这个 skill 的主线不是“脚本直接写完所有洞察”，而是：

1. 先抽 transcript 证据
2. 再由 Codex 做分析归纳
3. 最后渲染成 HTML

这样做的好处是：

- 证据层稳定
- 分析层可迭代
- 展示层可替换

## 证据优先级

- 把 `~/.codex/sessions/**/*.jsonl` 和 `~/.codex/archived_sessions/*.jsonl` 当作主来源
- `session_index.jsonl` 和 `history.jsonl` 只作为辅助元数据
- 忽略重复出现的 system / developer boilerplate，除非它们确实反映长期偏好或稳定约束

## 抽取重点

从 transcript 中优先提取这些高信号信息：

- tools 使用痕迹
- ordered tool chain，例如 `shell > patch > shell`
- MCP / apps / connectors
- skills
- delegation / sub-agent
- automation / recurring workflow
- repo 与 cwd
- prompt 中稳定重复出现的任务意图

## 聚类原则

- 先找高频、重复出现的 workflow
- 不要被零散关键词带偏
- 区分顶层用户工作流与内部子代理探索
- 子代理更适合作为“自治模式信号”，不是默认单独算一个工作流

## 推荐分类原则

### `Skill`

适用于：

- 重复出现
- 多步执行
- 有稳定 playbook
- 需要固定输出格式、模板、脚本或工具顺序

### `Plugin / MCP server`

适用于：

- 核心价值来自外部系统连接
- 如果没有该集成，工作流就不成立
- 重点问题不是步骤，而是“怎么稳定连上并执行”

### `Agent / Automation`

适用于：

- 需要定期重复
- 适合自治运行
- 适合带 sidecar 或 delegation

### `AGENTS.md`

适用于：

- 这不是 workflow，而是长期偏好、规则或表达习惯
- 例如：先读后改、优先 shell、review 风格、验证要求、输出格式要求

## 写作规则

- 必须基于 transcript 行为，而不是泛泛猜测
- 要写“你反复做了什么”，不要写空泛评价
- 如果某个判断来自启发式推断，要说清楚
- `Workflow Inventory` 只保留高信号条目
- `Recommended Next Steps` 只保留最值得先做的 3 项

## HTML 目标

HTML 不负责分析，只负责展示：

- `Summary`
- `Workflow Inventory`
- `Persistent Patterns`
- `Recommended Next Steps`

如果用户只是想快速看结果，也可以直接先给 markdown 结论；当用户要求可分享结果时，再生成报告 JSON 并渲染成 HTML。
