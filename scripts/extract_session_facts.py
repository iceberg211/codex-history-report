#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


HOME = Path.home()
CODEX_ROOT = HOME / ".codex"
DEFAULT_SESSION_ROOTS = [
    CODEX_ROOT / "sessions",
    CODEX_ROOT / "archived_sessions",
]
DEFAULT_METADATA_FILES = [
    CODEX_ROOT / "session_index.jsonl",
    CODEX_ROOT / "history.jsonl",
]
DEFAULT_OUTPUT = "codex-history-evidence.json"
PROMPT_PREVIEW_LENGTH = 280
COMMAND_PREVIEW_LENGTH = 160

BOILERPLATE_MARKERS = [
    "# AGENTS.md instructions",
    "<environment_context>",
    "<user_instructions>",
    "<INSTRUCTIONS>",
    "## Skills",
    "<permissions instructions>",
    "<app-context>",
    "<collaboration_mode>",
    "<apps_instructions>",
    "<skills_instructions>",
    "You are Codex",
]

SHELL_TOOLS = {"shell", "exec_command", "shell_command"}
DELEGATION_TOOLS = {"spawn_agent", "send_input", "wait_agent", "resume_agent", "close_agent"}
SKILL_RE = re.compile(r"/skills/([A-Za-z0-9._:-]+)/")
MCP_RE = re.compile(r"mcp__([A-Za-z0-9._-]+?)__")
CONNECTOR_RE = re.compile(r"^mcp__codex_apps__([A-Za-z0-9_]+)")
TOKEN_RE = re.compile(r"\b(?:btc|eth|sol)\b", re.I)
PR_RE = re.compile(r"\bpr\b", re.I)
SKILL_WORD_RE = re.compile(r"\bskill\b", re.I)


@dataclass
class SessionFacts:
    session_id: str
    timestamp: datetime
    cwd: str
    repo: str
    prompt: str
    tools: set[str]
    tool_trace: list[str]
    commands: list[str]
    mcp_servers: set[str]
    connectors: set[str]
    skills: set[str]
    flags: dict[str, bool]
    task_types: list[str]
    complexity: str
    proposed_workflow: str


def iter_session_paths(session_roots: list[Path]) -> list[Path]:
    paths: list[Path] = []
    for root in session_roots:
        if not root.exists():
            continue
        if root.is_file() and root.suffix == ".jsonl":
            paths.append(root)
        elif root.name == "sessions":
            paths.extend(sorted(root.rglob("*.jsonl")))
        elif root.name == "archived_sessions":
            paths.extend(sorted(root.glob("*.jsonl")))
        else:
            paths.extend(sorted(root.rglob("*.jsonl")))
    return paths


def parse_timestamp(value: str) -> datetime:
    if value.endswith("Z"):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return datetime.fromisoformat(value)


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def dedupe_keep_order(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def preview_text(value: str, limit: int) -> str:
    value = normalize_text(value)
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def extract_shell_command(args: str | dict | None) -> str | None:
    if isinstance(args, dict):
        data = args
    elif isinstance(args, str) and args[:1] in "{[":
        try:
            data = json.loads(args)
        except json.JSONDecodeError:
            return None
    else:
        return None

    cmd = data.get("cmd") or data.get("command")
    if isinstance(cmd, list):
        if len(cmd) >= 3 and cmd[1] in ("-lc", "-c"):
            return str(cmd[2])
        return " ".join(map(str, cmd))
    if isinstance(cmd, str):
        return cmd
    return None


def safe_repo_name(cwd: str | None) -> str:
    if not cwd:
        return "unknown"
    return Path(cwd).name or "unknown"


def infer_task_types(
    prompt_lower: str,
    commands_lower: str,
    repo: str,
    skills: set[str],
    mcp_servers: set[str],
    flags: dict[str, bool],
) -> list[str]:
    task_types: list[str] = []

    if flags["edit"]:
        task_types.append("code editing")
    if (
        "debug" in prompt_lower
        or "bug" in prompt_lower
        or "root cause" in prompt_lower
        or "排查" in prompt_lower
        or "报错" in prompt_lower
        or "错误" in prompt_lower
        or "异常" in prompt_lower
        or flags["sentry"]
    ):
        task_types.append("debugging")
    if flags["explore"]:
        task_types.append("repo exploration")
    if flags["review"]:
        task_types.append("code review")
    if flags["doc"]:
        task_types.append("documentation generation")
    if flags["release"]:
        task_types.append("release/deploy work")
    if (
        flags["data_analysis"]
        or "sql" in commands_lower
        or "query" in prompt_lower
        or "dashboard" in prompt_lower
    ):
        task_types.append("data analysis")
    if flags["planning"] or flags["delegation"] or flags["automation"]:
        task_types.append("workflow orchestration")
    if flags["automation"]:
        task_types.append("automation/scheduled tasks")

    if not task_types:
        if repo == "unknown" and (skills or mcp_servers):
            task_types.append("workflow orchestration")
        else:
            task_types.append("repo exploration")

    return dedupe_keep_order(task_types)


def infer_complexity(tool_trace: list[str], commands: list[str], flags: dict[str, bool], mcp_servers: set[str]) -> str:
    score = len(tool_trace)
    score += min(len(commands), 6) * 0.35
    score += 1 if flags["planning"] else 0
    score += 1 if flags["delegation"] else 0
    score += 1 if flags["automation"] else 0
    score += min(len(mcp_servers), 3) * 0.5

    if score <= 1.6:
        return "single-step"
    if score <= 4.2:
        return "short multi-step"
    return "deep multi-step"


def infer_workflow_name(task_types: list[str], flags: dict[str, bool]) -> str:
    task_set = set(task_types)
    if flags["automation"]:
        return "自动化 / 定时任务"
    if "code review" in task_set:
        return "代码审查"
    if "release/deploy work" in task_set:
        return "发布 / Git 协作"
    if "documentation generation" in task_set and "data analysis" in task_set:
        return "文档 / 洞察报告"
    if "documentation generation" in task_set:
        return "文档 / 知识沉淀"
    if "data analysis" in task_set:
        return "数据 / 市场分析"
    if "debugging" in task_set:
        return "调试 / 根因定位"
    if "code editing" in task_set and "repo exploration" in task_set:
        return "仓库调查后实现"
    if "code editing" in task_set:
        return "代码修改 / 实现"
    if "workflow orchestration" in task_set:
        return "工作流编排"
    return "仓库探索 / 调查"


def read_optional_metadata() -> list[dict[str, object]]:
    metadata_entries: list[dict[str, object]] = []
    for path in DEFAULT_METADATA_FILES:
        exists = path.exists()
        entry_count = 0
        if exists:
            try:
                with path.open() as handle:
                    for line in handle:
                        if line.strip():
                            entry_count += 1
            except OSError:
                entry_count = 0
        metadata_entries.append(
            {
                "path": str(path),
                "exists": exists,
                "entry_count": entry_count,
            }
        )
    return metadata_entries


def load_session(path: Path) -> SessionFacts:
    raw_lines = path.read_text().splitlines()
    parsed_lines = []
    for raw_line in raw_lines:
        try:
            parsed_lines.append(json.loads(raw_line))
        except json.JSONDecodeError:
            continue

    if not parsed_lines:
        raise ValueError(f"No valid JSON objects in {path}")

    first = parsed_lines[0]

    if first.get("type") == "session_meta":
        meta = first.get("payload", {})
        session_id = meta.get("id") or path.stem
        timestamp = parse_timestamp(meta.get("timestamp") or first.get("timestamp"))
        cwd = meta.get("cwd") or ""
    else:
        session_id = first.get("id") or path.stem
        timestamp = parse_timestamp(first.get("timestamp"))
        cwd = first.get("cwd") or ""

    repo = safe_repo_name(cwd)
    user_messages: list[str] = []
    tools: set[str] = set()
    tool_trace: list[str] = []
    commands: list[str] = []
    mcp_servers: set[str] = set()
    connectors: set[str] = set()
    skills: set[str] = set()
    web_used = False
    edit_used = False
    planning_used = False
    delegation_used = False
    automation_used = False

    for obj in parsed_lines[1:]:
        outer_type = obj.get("type")
        payload = obj.get("payload", {}) if isinstance(obj.get("payload", {}), dict) else {}
        event = payload if outer_type == "response_item" else obj
        event_type = event.get("type", outer_type)

        if event_type == "message" and event.get("role") == "user":
            texts = []
            for item in event.get("content", []):
                if not isinstance(item, dict):
                    continue
                text = item.get("text")
                if not text:
                    continue
                if any(marker in text for marker in BOILERPLATE_MARKERS):
                    continue
                texts.append(text)
            if texts:
                user_messages.append("\n".join(texts))
        elif outer_type == "event_msg" and payload.get("type") == "user_message":
            text = payload.get("message", "")
            if text and not any(marker in text for marker in BOILERPLATE_MARKERS):
                user_messages.append(text)

        if event_type not in {"function_call", "custom_tool_call", "web_search_call", "tool_search_call"}:
            continue

        name = event.get("name") or event_type
        args = event.get("arguments") or event.get("input") or ""
        tools.add(name)

        trace_label = None
        if name in SHELL_TOOLS:
            trace_label = "shell"
        elif name == "apply_patch":
            trace_label = "patch"
        elif name == "update_plan":
            trace_label = "plan"
        elif name in DELEGATION_TOOLS:
            trace_label = "delegate"
        elif name == "tool_search_tool" or event_type == "tool_search_call":
            trace_label = "app-discovery"
        elif event_type == "web_search_call":
            trace_label = "web"
        elif isinstance(name, str) and (name.startswith("mcp__") or name.startswith("sentry__")):
            trace_label = "mcp"
        if trace_label and (not tool_trace or tool_trace[-1] != trace_label):
            tool_trace.append(trace_label)

        if event_type == "web_search_call":
            web_used = True
        if name == "apply_patch":
            edit_used = True
        if name == "update_plan":
            planning_used = True
        if name in DELEGATION_TOOLS:
            delegation_used = True

        if isinstance(name, str):
            match = MCP_RE.match(name)
            if match:
                mcp_servers.add(match.group(1).replace("_", "-"))
            elif name.startswith("sentry__"):
                mcp_servers.add("sentry")

            connector_match = CONNECTOR_RE.match(name)
            if connector_match:
                connectors.add(connector_match.group(1).split("_")[0].lower())

        if isinstance(args, str):
            for match in SKILL_RE.finditer(args):
                skill = match.group(1)
                if skill == ".system":
                    continue
                skills.add(skill)
            if "/automations/" in args or "automation.toml" in args or "::automation-update" in args:
                automation_used = True

        shell_command = extract_shell_command(args)
        if shell_command:
            commands.append(shell_command)
            if "/automations/" in shell_command or "automation.toml" in shell_command or "::automation-update" in shell_command:
                automation_used = True

    prompt = " ".join(
        dedupe_keep_order(normalize_text(msg) for msg in user_messages if normalize_text(msg))
    )
    prompt_lower = prompt.lower()
    commands_lower = "\n".join(commands).lower()

    flags = {
        "shell": any(tool in SHELL_TOOLS for tool in tools),
        "explore": any(
            token in commands_lower
            for token in ["rg ", "sed ", "nl ", "cat ", "ls ", "find ", "grep ", "git diff", "git show", "git status"]
        ),
        "edit": edit_used,
        "test": any(
            token in commands_lower
            for token in ["npm test", "pnpm test", "vitest", "jest", "pytest", "forge test", "cargo test", "go test"]
        )
        or any(token in prompt_lower for token in ["vitest", "jest", "rtl", "coverage", "typecheck", "lint"]),
        "web": web_used or "http://" in prompt_lower or "https://" in prompt_lower or "curl " in commands_lower,
        "mcp": bool(mcp_servers),
        "skills": bool(skills),
        "connectors": bool(connectors),
        "delegation": delegation_used,
        "planning": planning_used,
        "automation": automation_used or any(
            token in prompt_lower for token in ["automation", "自动化", "定时", "schedule", "rrule", "recurring"]
        ),
        "review": ("<action>review</action>" in prompt_lower)
        or ("review the code changes" in prompt_lower)
        or ("review the current code changes" in prompt_lower)
        or ("provide prioritized findings" in prompt_lower)
        or ("代码审查" in prompt_lower),
        "sentry": ("sentry" in prompt_lower) or ("sentry" in mcp_servers),
        "doc": ("notion" in prompt_lower)
        or any(token in prompt_lower for token in ["文档", "documentation", "spec", "总结", "报告", "方案"])
        or ("notion" in mcp_servers),
        "data_analysis": bool(TOKEN_RE.search(prompt_lower))
        or any(token in prompt_lower for token in ["k线", "技术分析", "股票", "期货", "加密货币", "币安", "sql", "指标", "分析"])
        or ("crypto-com" in mcp_servers)
        or repo in {"trading", "stock", "stock-technical-analysis", "market-breadth", "daily_stock_analysis"},
        "release": ("pull request" in prompt_lower)
        or bool(PR_RE.search(prompt_lower))
        or any(token in prompt_lower for token in ["push", "commit", "tag", "deploy", "release", "branch", "上线"])
        or any(
            token in commands_lower
            for token in ["git push", "git tag", "git commit", "gh pr", "git fetch", "git revert", "git stash", "git checkout", "git switch"]
        ),
        "skill_meta": bool(skills)
        or bool(SKILL_WORD_RE.search(prompt_lower))
        or ("skill.md" in prompt_lower)
        or ("技能" in prompt_lower)
        or ("plugin" in prompt_lower)
        or ("mcp server" in prompt_lower),
    }

    task_types = infer_task_types(
        prompt_lower=prompt_lower,
        commands_lower=commands_lower,
        repo=repo,
        skills=skills,
        mcp_servers=mcp_servers,
        flags=flags,
    )
    complexity = infer_complexity(tool_trace, commands, flags, mcp_servers)
    proposed_workflow = infer_workflow_name(task_types, flags)

    return SessionFacts(
        session_id=session_id,
        timestamp=timestamp,
        cwd=cwd,
        repo=repo,
        prompt=prompt,
        tools=tools,
        tool_trace=tool_trace,
        commands=commands,
        mcp_servers=mcp_servers,
        connectors=connectors,
        skills=skills,
        flags=flags,
        task_types=task_types,
        complexity=complexity,
        proposed_workflow=proposed_workflow,
    )


def summarize_pattern_signals(sessions: list[SessionFacts]) -> list[dict[str, object]]:
    total_sessions = len(sessions)
    counts = Counter()
    for session in sessions:
        if session.flags["shell"]:
            counts["shell_first"] += 1
        if session.flags["explore"]:
            counts["repo_explore"] += 1
        if session.flags["edit"]:
            counts["code_edit"] += 1
        if session.flags["planning"]:
            counts["planning"] += 1
        if session.flags["review"]:
            counts["review"] += 1
        if session.flags["mcp"]:
            counts["mcp"] += 1
        if session.flags["delegation"]:
            counts["delegation"] += 1
        if session.flags["automation"]:
            counts["automation"] += 1
        if session.flags["test"]:
            counts["test"] += 1

    patterns: list[dict[str, object]] = []

    if counts["shell_first"]:
        patterns.append(
            {
                "pattern": "优先使用 shell / 本地工具建立上下文",
                "evidence": f"{counts['shell_first']} / {total_sessions} 个 session 使用了 shell 或本地工具。",
                "signal_key": "shell_first",
            }
        )
    if counts["repo_explore"] > counts["code_edit"]:
        patterns.append(
            {
                "pattern": "倾向先探索仓库，再决定是否修改文件",
                "evidence": f"repo exploration 信号 {counts['repo_explore']} 个，高于 code editing 信号 {counts['code_edit']} 个。",
                "signal_key": "explore_before_edit",
            }
        )
    if counts["planning"]:
        patterns.append(
            {
                "pattern": "复杂任务会显式规划",
                "evidence": f"发现 {counts['planning']} 个带 planning 信号的 session。",
                "signal_key": "planning",
            }
        )
    if counts["review"]:
        patterns.append(
            {
                "pattern": "代码审查与 finding 风格提示词稳定出现",
                "evidence": f"发现 {counts['review']} 个 code review 信号。",
                "signal_key": "review",
            }
        )
    if counts["mcp"]:
        patterns.append(
            {
                "pattern": "会把 Codex 拉进外部系统与真实集成",
                "evidence": f"发现 {counts['mcp']} 个 MCP 信号 session。",
                "signal_key": "mcp",
            }
        )
    if counts["delegation"]:
        patterns.append(
            {
                "pattern": "开始使用子代理进行选择性委派",
                "evidence": f"发现 {counts['delegation']} 个 delegation 信号 session。",
                "signal_key": "delegation",
            }
        )
    if counts["automation"]:
        patterns.append(
            {
                "pattern": "已经出现自动化或定时任务痕迹",
                "evidence": f"发现 {counts['automation']} 个 automation 信号 session。",
                "signal_key": "automation",
            }
        )
    if counts["code_edit"] and counts["test"] < counts["code_edit"]:
        patterns.append(
            {
                "pattern": "实现后验证信号相对偏少",
                "evidence": f"code editing 信号 {counts['code_edit']} 个，带 test 信号的只有 {counts['test']} 个。",
                "signal_key": "validation_gap",
            }
        )

    return patterns


def build_workflow_candidates(sessions: list[SessionFacts]) -> list[dict[str, object]]:
    grouped: dict[str, list[SessionFacts]] = defaultdict(list)
    for session in sessions:
        grouped[session.proposed_workflow].append(session)

    candidates: list[dict[str, object]] = []
    for workflow_name, items in grouped.items():
        complexity_counts = Counter(session.complexity for session in items)
        chain_counts = Counter(" > ".join(session.tool_trace) or "无显式工具链" for session in items)
        repo_counts = Counter(session.repo for session in items if session.repo != "unknown")
        dependency_counts = Counter()
        task_type_counts = Counter()

        for session in items:
            if session.flags["mcp"] or session.flags["connectors"]:
                dependency_counts["external services/APIs"] += 1
            if session.flags["web"]:
                dependency_counts["browser/web access"] += 1
            if session.flags["shell"]:
                dependency_counts["local shell/file access"] += 1
            if session.flags["delegation"]:
                dependency_counts["sub-agent delegation"] += 1
            if session.flags["automation"]:
                dependency_counts["recurring automation"] += 1
            for task_type in session.task_types:
                task_type_counts[task_type] += 1

        representative_sessions = []
        for session in sorted(items, key=lambda item: item.timestamp, reverse=True)[:3]:
            representative_sessions.append(
                {
                    "session_id": session.session_id,
                    "timestamp": session.timestamp.isoformat(),
                    "repo": session.repo,
                    "prompt_preview": preview_text(session.prompt, PROMPT_PREVIEW_LENGTH),
                    "tool_chain": session.tool_trace,
                }
            )

        candidates.append(
            {
                "name": workflow_name,
                "frequency": len(items),
                "complexity": complexity_counts.most_common(1)[0][0],
                "top_task_types": [
                    {"name": name, "count": count}
                    for name, count in task_type_counts.most_common(5)
                ],
                "top_tool_chains": [
                    {"name": name, "count": count}
                    for name, count in chain_counts.most_common(5)
                ],
                "top_repos": [
                    {"name": name, "count": count}
                    for name, count in repo_counts.most_common(5)
                ],
                "dependency_signals": [
                    {"name": name, "count": count}
                    for name, count in dependency_counts.most_common()
                ],
                "representative_sessions": representative_sessions,
            }
        )

    candidates.sort(key=lambda item: item["frequency"], reverse=True)
    return candidates


def build_evidence(sessions: list[SessionFacts], source_roots: list[Path]) -> dict[str, object]:
    timestamps = sorted(session.timestamp for session in sessions)
    start = timestamps[0]
    end = timestamps[-1]

    task_type_counts = Counter()
    workflow_counts = Counter()
    tool_surface_counts = Counter()
    raw_tool_counts = Counter()
    mcp_counts = Counter()
    connector_counts = Counter()
    skill_counts = Counter()
    tool_chain_counts = Counter()
    complexity_counts = Counter()
    dependency_counts = Counter()

    for session in sessions:
        for task_type in session.task_types:
            task_type_counts[task_type] += 1
        workflow_counts[session.proposed_workflow] += 1
        complexity_counts[session.complexity] += 1

        if session.flags["shell"]:
            tool_surface_counts["shell/tool execution"] += 1
            dependency_counts["local shell/file access"] += 1
        if session.flags["web"]:
            tool_surface_counts["web access"] += 1
            dependency_counts["browser/web access"] += 1
        if session.flags["mcp"]:
            tool_surface_counts["MCP tools"] += 1
            dependency_counts["external APIs/services"] += 1
        if session.flags["skills"]:
            tool_surface_counts["skills"] += 1
        if session.flags["connectors"]:
            tool_surface_counts["apps/connectors"] += 1
            dependency_counts["external APIs/services"] += 1
        if session.flags["delegation"]:
            tool_surface_counts["sub-agent delegation"] += 1
            dependency_counts["sub-agent delegation"] += 1
        if session.flags["automation"]:
            tool_surface_counts["automations"] += 1
            dependency_counts["recurring automation"] += 1

        for tool in session.tools:
            raw_tool_counts[tool] += 1
        for server in session.mcp_servers:
            mcp_counts[server] += 1
        for connector in session.connectors:
            connector_counts[connector] += 1
        for skill in session.skills:
            skill_counts[skill] += 1
        if session.tool_trace:
            tool_chain_counts[" > ".join(session.tool_trace)] += 1

    serialized_sessions = []
    for session in sorted(sessions, key=lambda item: item.timestamp):
        serialized_sessions.append(
            {
                "session_id": session.session_id,
                "timestamp": session.timestamp.isoformat(),
                "cwd": session.cwd,
                "repo": session.repo,
                "prompt_preview": preview_text(session.prompt, PROMPT_PREVIEW_LENGTH),
                "tools": sorted(session.tools),
                "tool_chain": session.tool_trace,
                "commands_preview": [
                    preview_text(command, COMMAND_PREVIEW_LENGTH)
                    for command in dedupe_keep_order(session.commands)[:6]
                ],
                "mcp_servers": sorted(session.mcp_servers),
                "apps_connectors": sorted(session.connectors),
                "skills": sorted(session.skills),
                "task_types": session.task_types,
                "dependency_signals": [
                    name
                    for name, enabled in [
                        ("external APIs/services", session.flags["mcp"] or session.flags["connectors"]),
                        ("browser/web access", session.flags["web"]),
                        ("local shell/file access", session.flags["shell"]),
                        ("sub-agent delegation", session.flags["delegation"]),
                        ("recurring automation", session.flags["automation"]),
                    ]
                    if enabled
                ],
                "complexity": session.complexity,
                "proposed_workflow": session.proposed_workflow,
                "flags": session.flags,
            }
        )

    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).astimezone().isoformat(),
            "total_sessions": len(sessions),
            "date_range": f"{start.date().isoformat()} to {end.date().isoformat()}",
            "source_roots": [str(path) for path in source_roots],
            "supporting_metadata": read_optional_metadata(),
        },
        "summary": {
            "top_task_types": [{"name": name, "count": count} for name, count in task_type_counts.most_common(5)],
            "top_workflow_candidates": [{"name": name, "count": count} for name, count in workflow_counts.most_common(8)],
            "top_tool_surfaces": [{"name": name, "count": count} for name, count in tool_surface_counts.most_common()],
            "top_raw_tools": [{"name": name, "count": count} for name, count in raw_tool_counts.most_common(12)],
            "top_mcp_servers": [{"name": name, "count": count} for name, count in mcp_counts.most_common(8)],
            "top_apps_connectors": [{"name": name, "count": count} for name, count in connector_counts.most_common(8)],
            "top_skills": [{"name": name, "count": count} for name, count in skill_counts.most_common(8)],
            "repeated_tool_chains": [{"name": name, "count": count} for name, count in tool_chain_counts.most_common(8)],
            "workflow_depth_distribution": [{"name": name, "count": count} for name, count in complexity_counts.most_common()],
            "dependency_signals": [{"name": name, "count": count} for name, count in dependency_counts.most_common()],
        },
        "workflow_candidates": build_workflow_candidates(sessions),
        "persistent_pattern_signals": summarize_pattern_signals(sessions),
        "sessions": serialized_sessions,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract structured evidence from Codex session transcripts.",
    )
    parser.add_argument(
        "--source-root",
        action="append",
        default=[],
        help="Session source directory or JSONL file. Repeat this flag to add multiple roots. Defaults to ~/.codex/sessions and ~/.codex/archived_sessions.",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        help="Output JSON path. Defaults to ./codex-history-evidence.json",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    source_roots = [Path(path).expanduser() for path in args.source_root] or list(DEFAULT_SESSION_ROOTS)
    output_path = Path(args.output).expanduser()

    session_paths = iter_session_paths(source_roots)
    if not session_paths:
        raise SystemExit(
            "No session transcripts found. Check --source-root or confirm that ~/.codex history exists.",
        )

    sessions = [load_session(path) for path in session_paths]
    evidence = build_evidence(sessions, source_roots)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
