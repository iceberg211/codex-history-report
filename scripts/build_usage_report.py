#!/usr/bin/env python3

from __future__ import annotations

import argparse
import html
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


HOME = Path.home()
DEFAULT_OUTPUT_NAME = "codex-insights-report.html"
DEFAULT_TITLE = "Codex 使用洞察"
DEFAULT_PROFILE = "usage-insights"
CODEX_ROOT = HOME / ".codex"
DEFAULT_SESSION_ROOTS = [
    CODEX_ROOT / "sessions",
    CODEX_ROOT / "archived_sessions",
]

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
TOKEN_RE = re.compile(r"\b(?:btc|eth|sol)\b", re.I)
PR_RE = re.compile(r"\bpr\b", re.I)
SKILL_WORD_RE = re.compile(r"\bskill\b", re.I)


@dataclass
class Session:
    session_id: str
    timestamp: datetime
    cwd: str
    repo: str
    prompt: str
    tools: set[str]
    tool_trace: list[str]
    commands: list[str]
    mcp_servers: set[str]
    skills: set[str]
    flags: dict[str, bool]
    cluster: str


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


def load_session(path: Path) -> Session:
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
        if name == "tool_search_tool" or event_type == "tool_search_call":
            tools.add("tool_search_call")

        if isinstance(name, str):
            match = MCP_RE.match(name)
            if match:
                mcp_servers.add(match.group(1).replace("_", "-"))
            elif name.startswith("sentry__"):
                mcp_servers.add("sentry")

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
        "explore": any(token in commands_lower for token in ["rg ", "sed ", "nl ", "cat ", "ls ", "find ", "grep ", "git diff", "git show", "git status"]),
        "edit": edit_used,
        "test": any(token in commands_lower for token in ["npm test", "pnpm test", "vitest", "jest", "pytest", "forge test", "cargo test", "go test"]) or any(token in prompt_lower for token in ["vitest", "jest", "rtl", "coverage"]),
        "web": web_used or "http://" in prompt_lower or "https://" in prompt_lower or "curl " in commands_lower,
        "mcp": bool(mcp_servers),
        "skills": bool(skills),
        "delegation": delegation_used,
        "planning": planning_used,
        "automation": automation_used or any(token in prompt_lower for token in ["automation", "自动化", "定时", "schedule", "rrule", "recurring"]),
        "review": ("<action>review</action>" in prompt_lower) or ("review the code changes" in prompt_lower) or ("review the current code changes" in prompt_lower) or ("provide prioritized findings" in prompt_lower) or ("代码审查" in prompt_lower),
        "sentry": ("sentry" in prompt_lower) or ("sentry" in mcp_servers),
        "browser": ("playwright" in prompt_lower) or ("screenshot" in prompt_lower) or ("截图" in prompt_lower) or ("浏览器自动化" in prompt_lower) or ("playwright" in skills) or ("chrome-devtools" in mcp_servers),
        "crypto": bool(TOKEN_RE.search(prompt_lower)) or any(token in prompt_lower for token in ["k线", "技术分析", "股票", "期货", "加密货币", "币安"]) or ("crypto-com" in mcp_servers) or ("stock-technical-analysis" in skills) or repo in {"trading", "stock", "stock-technical-analysis", "market-breadth", "daily_stock_analysis"},
        "notion_doc": ("notion" in prompt_lower) or any(token in prompt_lower for token in ["文档", "report", "总结", "implementation plan", "documentation"]) or ("notion" in mcp_servers) or any(skill in skills for skill in ["notion-spec-to-implementation", "notion-knowledge-capture"]) or repo == "document",
        "skill_meta": bool(skills) or bool(SKILL_WORD_RE.search(prompt_lower)) or ("skill.md" in prompt_lower) or ("技能" in prompt_lower) or ("plugin" in prompt_lower) or ("mcp server" in prompt_lower) or repo in {"ai-agent-course-code", "safe-cast", "gemini-cli"},
        "git_release": ("pull request" in prompt_lower) or bool(PR_RE.search(prompt_lower)) or any(token in prompt_lower for token in ["push", "commit", "tag", "deploy", "release", "sdk", "branch"]) or any(token in commands_lower for token in ["git push", "git tag", "git commit", "gh pr", "git fetch", "git revert", "git stash", "git checkout", "git switch"]),
    }

    if flags["crypto"]:
        cluster = "市场 / 技术分析"
    elif flags["sentry"]:
        cluster = "Sentry 线上问题排查"
    elif flags["review"]:
        cluster = "代码审查"
    elif flags["browser"]:
        cluster = "浏览器 / UI 自动化"
    elif flags["notion_doc"]:
        cluster = "文档 / 知识沉淀"
    elif flags["skill_meta"]:
        cluster = "Codex 技能 / 工具链"
    elif flags["git_release"]:
        cluster = "Git / 发布协作"
    elif flags["edit"]:
        cluster = "代码修改 / 实现"
    else:
        cluster = "代码库探索 / 根因定位"

    return Session(
        session_id=session_id,
        timestamp=timestamp,
        cwd=cwd,
        repo=repo,
        prompt=prompt,
        tools=tools,
        tool_trace=tool_trace,
        commands=commands,
        mcp_servers=mcp_servers,
        skills=skills,
        flags=flags,
        cluster=cluster,
    )


def bar_rows(items: list[tuple[str, int]] | list[dict[str, int | str]], color: str) -> str:
    if not items:
        return '<div class="empty">No data</div>'
    normalized = [
        (str(item["label"]), int(item["value"])) if isinstance(item, dict) else (item[0], item[1])
        for item in items
    ]
    max_value = max(value for _, value in normalized) or 1
    rows = []
    for label, value in normalized:
        width = (value / max_value) * 100
        rows.append(
            f"""
      <div class="bar-row">
        <div class="bar-label">{html.escape(label)}</div>
        <div class="bar-track"><div class="bar-fill" style="width:{width:.2f}%;background:{color}"></div></div>
        <div class="bar-value">{value}</div>
      </div>"""
        )
    return "\n".join(rows)


def copyable_prompt_block(prompt: str, label: str = "贴到 Codex：") -> str:
    return f"""
      <div class="copyable-prompt-section">
        <div class="prompt-label">{html.escape(label)}</div>
        <div class="copyable-prompt-row">
          <code class="copyable-prompt">{html.escape(prompt)}</code>
          <button class="copy-btn" onclick="copyText(this)">复制</button>
        </div>
      </div>"""


def chart_items(items: list[tuple[str, int]]) -> list[dict[str, int | str]]:
    return [{"label": label, "value": value} for label, value in items]


def summarize_sessions(sessions: list[Session]) -> dict:
    total_sessions = len(sessions)
    timestamps = sorted(session.timestamp for session in sessions)
    start = timestamps[0]
    end = timestamps[-1]
    date_range = f"{start.date().isoformat()} to {end.date().isoformat()}"
    days_span = max((end.date() - start.date()).days + 1, 1)

    repo_counts = Counter(session.repo for session in sessions)
    cluster_counts = Counter(session.cluster for session in sessions)
    tool_session_counts = Counter()
    skill_counts = Counter()
    mcp_counts = Counter()
    sequence_counts = Counter()
    flag_counts = Counter()

    for session in sessions:
        actual_web_used = ("web_search_call" in session.tools) or any("curl " in command.lower() for command in session.commands)
        actual_automation_used = any(
            marker in command
            for command in session.commands
            for marker in ("/automations/", "automation.toml", "::automation-update")
        )
        if session.flags["shell"]:
            tool_session_counts["Shell / 本地工具"] += 1
        if "apply_patch" in session.tools:
            tool_session_counts["apply_patch 修改"] += 1
        if session.flags["planning"]:
            tool_session_counts["显式规划"] += 1
        if actual_web_used:
            tool_session_counts["Web 访问"] += 1
        if session.flags["mcp"]:
            tool_session_counts["MCP 工具"] += 1
        if session.flags["delegation"]:
            tool_session_counts["子代理委派"] += 1
        if actual_automation_used:
            tool_session_counts["自动化 / 定时"] += 1
        for skill in session.skills:
            skill_counts[skill] += 1
        for server in session.mcp_servers:
            mcp_counts[server] += 1
        for key, value in session.flags.items():
            if value:
                flag_counts[key] += 1

        if session.tool_trace:
            sequence_counts[" > ".join(session.tool_trace)] += 1

    klook_repos = {
        "klook-experiences-admin-common",
        "ttdnodewebsrv",
        "klook-agent-web",
        "experiences",
        "klook-admin-web-platform",
        "klook-voucher-web",
        "klook-admin",
        "klook-admin-entertainment",
        "ssr-event",
        "klook-new-web",
        "design-system",
    }
    market_repos = {"trading", "stock", "stock-technical-analysis", "market-breadth", "daily_stock_analysis"}
    codex_meta_repos = {"ai-agent-course-code", "safe-cast", "gemini-cli", "document"}

    klook_sessions = sum(repo_counts[repo] for repo in klook_repos)
    market_sessions = sum(repo_counts[repo] for repo in market_repos)
    codex_meta_sessions = sum(repo_counts[repo] for repo in codex_meta_repos)
    docs_sessions = cluster_counts["文档 / 知识沉淀"]

    top_repos = [(repo, count) for repo, count in repo_counts.most_common() if repo != "unknown"][:6]
    top_workflows = cluster_counts.most_common(6)
    top_tools = tool_session_counts.most_common(7)
    top_skills = skill_counts.most_common(6)
    top_mcp = mcp_counts.most_common(6)
    top_sequences = sequence_counts.most_common(5)

    shell_sessions = tool_session_counts["Shell / 本地工具"]
    patch_sessions = tool_session_counts["apply_patch 修改"]
    plan_sessions = tool_session_counts["显式规划"]
    mcp_sessions = tool_session_counts["MCP 工具"]
    delegation_sessions = tool_session_counts["子代理委派"]
    automation_sessions = tool_session_counts["自动化 / 定时"]
    test_sessions = flag_counts["test"]
    complex_clusters = {
        "Git / 发布协作",
        "市场 / 技术分析",
        "Sentry 线上问题排查",
        "代码修改 / 实现",
        "文档 / 知识沉淀",
    }

    exploration_only_sessions = sum(
        1 for session in sessions if session.flags["explore"] and not session.flags["edit"] and not session.flags["review"]
    )
    unverified_edit_sessions = sum(
        1 for session in sessions if session.flags["edit"] and not session.flags["test"]
    )
    integration_risk_sessions = sum(
        1 for session in sessions if session.flags["mcp"] or session.flags["web"]
    )
    complex_without_plan_sessions = sum(
        1 for session in sessions if session.cluster in complex_clusters and not session.flags["planning"]
    )
    complex_without_delegate_sessions = sum(
        1 for session in sessions if session.cluster in complex_clusters and not session.flags["delegation"]
    )
    friction_signals = sorted(
        [
            ("探索未转交付", exploration_only_sessions),
            ("复杂任务仍是单线程", complex_without_delegate_sessions),
            ("复杂任务未先规划", complex_without_plan_sessions),
            ("修改缺少验证", unverified_edit_sessions),
            ("外部依赖需要 preflight", integration_risk_sessions),
        ],
        key=lambda item: item[1],
        reverse=True,
    )

    return {
        "meta": {
            "total_sessions": total_sessions,
            "date_range": date_range,
            "days_span": days_span,
        },
        "counts": {
            "klook_sessions": klook_sessions,
            "market_sessions": market_sessions,
            "codex_meta_sessions": codex_meta_sessions,
            "docs_sessions": docs_sessions,
            "shell_sessions": shell_sessions,
            "patch_sessions": patch_sessions,
            "plan_sessions": plan_sessions,
            "mcp_sessions": mcp_sessions,
            "delegation_sessions": delegation_sessions,
            "automation_sessions": automation_sessions,
            "test_sessions": test_sessions,
            "web_sessions": tool_session_counts["Web 访问"],
            "exploration_only_sessions": exploration_only_sessions,
            "unverified_edit_sessions": unverified_edit_sessions,
            "integration_risk_sessions": integration_risk_sessions,
            "complex_without_plan_sessions": complex_without_plan_sessions,
            "complex_without_delegate_sessions": complex_without_delegate_sessions,
        },
        "named_counts": {
            "skills": dict(skill_counts),
            "mcp": dict(mcp_counts),
            "clusters": dict(cluster_counts),
            "tool_sessions": dict(tool_session_counts),
        },
        "top": {
            "repos": chart_items(top_repos),
            "workflows": chart_items(top_workflows),
            "tools": chart_items(top_tools),
            "skills": chart_items(top_skills or [("无", 0)]),
            "mcp": chart_items(top_mcp or [("无", 0)]),
            "sequences": chart_items(top_sequences or [("无", 0)]),
            "friction_signals": chart_items(friction_signals),
        },
    }


def build_usage_report_data(summary: dict, title: str, source_roots: list[Path]) -> dict:
    counts = summary["counts"]
    named_counts = summary["named_counts"]
    skills = named_counts["skills"]
    mcp = named_counts["mcp"]
    clusters = named_counts["clusters"]
    top = summary["top"]
    top_repos = top["repos"]

    work_areas = [
        {
            "name": "Klook 前端与生产工程",
            "count": counts["klook_sessions"],
            "desc": "你的重心仍然是 Klook 产品与工程问题：组件重构、支付和预订链路、rate-plan 表单、voucher 跳转、购物车逻辑，以及多个主力前端仓库之间的联动排查。",
        },
        {
            "name": "市场与技术分析工作流",
            "count": counts["market_sessions"],
            "desc": "你不是把 Codex 拿来做玩具分析，而是在跑真实分析 playbook：BTC / ETH / SOL 多周期读取、交易机器人构思、项目整理，以及围绕自定义技术分析 skill 的领域报告。",
        },
        {
            "name": "Codex 工作流与技能工程",
            "count": counts["codex_meta_sessions"],
            "desc": "相当一部分 session 是元工作：创建 skill、打磨 AGENTS.md 规则、思考 MCP 形态、把 Codex 本身变成更可复用的工作环境。",
        },
        {
            "name": "文档与知识打包",
            "count": counts["docs_sessions"],
            "desc": "你也在用 Codex 把零散理解转成 spec、笔记、报告和实现计划。这说明你把它当成思考与打包工具，而不只是编辑器。",
        },
    ]

    usage_paragraphs = [
        f"你首先把 Codex 当成 <strong>本地工程控制台</strong>，而不是纯代码生成器。在 <strong>{summary['meta']['total_sessions']}</strong> 个 session 里，有 <strong>{counts['shell_sessions']}</strong> 个使用了 shell 或本地工具，但只有 <strong>{counts['patch_sessions']}</strong> 个真正进入 `apply_patch` 修改。这个比例说明你很重视先理解代码库、确认事实、梳理影响面，再决定要不要改文件。你最强的工作节奏仍然是仓库调查，其中最常见的循环是纯 shell 探索，其次才是 <code>shell -> patch -> shell</code>。",
        f"你还有很明显的 <strong>先规划再落地</strong> 倾向：有 <strong>{counts['plan_sessions']}</strong> 个 session 明确调用了 planning，而且你的 review 型 prompt 很强。相比模糊地说“帮我修一下”，你更常要求 merge-diff review、按优先级给 findings，或者先读后判的诊断方式。实际效果上，你几乎把 Codex 同时当成了代码审查搭子、架构解释器和根因定位协作者。",
        f"高级能力已经出现，但还不是默认工作方式。外部集成出现在 <strong>{counts['mcp_sessions']}</strong> 个 session，真实 Web 访问有 <strong>{counts['web_sessions']}</strong> 个，delegation 有 <strong>{counts['delegation_sessions']}</strong> 个，而真正带自动化痕迹的只有 <strong>{counts['automation_sessions']}</strong> 个。这说明你当前仍然是“高控制度的专家驾驶”模式，MCP、skills 和 agentic pattern 更像择优启用的增幅器，而不是默认底座。",
    ]
    top_repo_headline = ", ".join(
        f"{item['label']} ({item['value']})" for item in top_repos[:4]
    )

    impressive_cards = [
        {
            "title": "你已经不只是把 Codex 用在本地改代码",
            "desc": f"你的历史里已经有明显的多界面使用证据：shell / 工具执行 {counts['shell_sessions']} 个 session，真实 Web 访问 {counts['web_sessions']} 个，MCP {counts['mcp_sessions']} 个，delegation {counts['delegation_sessions']} 个。这更像 operator workflow，而不是普通聊天式使用。",
        },
        {
            "title": "你在构建领域化的 Codex 能力",
            "desc": f"Skill 的使用在你的历史里不是摆设。最明显的例子是 <strong>stock-technical-analysis ({skills.get('stock-technical-analysis', 0)})</strong>、<strong>playwright ({skills.get('playwright', 0)})</strong>、<strong>skill-creator ({skills.get('skill-creator', 0)})</strong> 和 <strong>skill-installer ({skills.get('skill-installer', 0)})</strong>。",
        },
        {
            "title": "你已经把真实生产信号接进了工作流",
            "desc": f"你的 session 里不只有静态源码，还有真实外部系统：<strong>Sentry ({mcp.get('sentry', 0)})</strong>、<strong>Crypto.com 行情 ({mcp.get('crypto-com', 0)})</strong>、<strong>Notion ({mcp.get('notion', 0)})</strong>，甚至还有 <strong>Chrome DevTools ({mcp.get('chrome-devtools', 0)})</strong>。",
        },
        {
            "title": "你能在多仓环境里持续保持上下文",
            "desc": f"只看头部仓库就很明显：{top_repo_headline}。你不是把 Codex 用在单一 sandbox，而是在生产仓、分析仓和元工具仓之间持续切换上下文。",
        },
    ]

    pattern_cards = [
        {
            "title": "从读代码到操作代码库",
            "summary": "你的基础模式已经不再是“解释一下这个文件”，而是“先读、再追、再判断、最后视情况修改”。这比一次性要代码更有杠杆。",
            "detail": "可以继续强化：让更多 session 从一开始就带明确终点，要么产出 patch，要么产出边界清晰的报告。",
        },
        {
            "title": "从 prompt 使用者到 skill 作者",
            "summary": "你已经开始把重复工作流包装成可复用资产，而不是每次从头提示。这是 Codex 使用成熟度提升最明显的信号之一。",
            "detail": "下一步最值得固化的是两个高频流：repo investigation 和 merge-diff review。",
        },
        {
            "title": "从本地源码走向外部信号工作流",
            "summary": "MCP session 虽然不多，但价值很高。只要你用了 Sentry、行情数据或 Notion，本质上就是在让 Codex 对真实系统做判断，而不是只看本地文件。",
            "detail": "这个方向很有前景，但需要更稳定的 preflight 习惯，不然外部集成会变成脆弱瓶颈。",
        },
        {
            "title": "从单线程协助走向选择性自治",
            "summary": "你已经碰到了 planning、delegation 和自动化痕迹。虽然还早，但方向已经很清楚：Codex 正在从线性助手变成 sidecar workflow 的操作系统。",
            "detail": "下一个最适合的小自治场景，是 release preflight 或定期市场简报。",
        },
    ]

    friction_cards = [
        {
            "title": f"探索停在调查阶段（{counts['exploration_only_sessions']}）",
            "summary": f"在按行为信号推断的问题里，最大的一类是“读完了、想清楚了，但没有沉淀成 patch、review memo 或下一步清单”。这解释了为什么你明明花了很多精力建立上下文，却还会在后续 session 里重新加载同一片代码。",
            "bullets": [
                "把探索型 prompt 的终点写死成 patch、review memo、风险清单三选一。",
                "哪怕当前不改代码，也要求 Codex 产出“最小改动面 + 下一步建议”，把理解变成可复用资产。",
            ],
        },
        {
            "title": f"复杂任务仍以单线程推进（{counts['complex_without_delegate_sessions']}）",
            "summary": f"你已经在做很多天然适合拆分的任务，但复杂工作流里绝大部分还是单线程推进。结果就是主线程既要保留全局判断，又要做事实查找、文档整理、测试修复，导致速度慢且上下文容易被挤爆。",
            "bullets": [
                "把 sidecar 只用在非关键路径子任务上，比如事实查找、测试修复、文档抽取。",
                "关键路径仍然留在主线程里，这样你既能保留判断力，又能释放并行收益。",
            ],
        },
        {
            "title": f"复杂任务经常少了先对齐一步（{counts['complex_without_plan_sessions']}）",
            "summary": f"你其实很会写 review 和诊断型 prompt，但不少复杂实现型 session 仍然是“边看边决定”。这会让 Codex 在范围控制、排除项和实现顺序上猜得太多，方向一偏就要回头修正。",
            "bullets": [
                "对非 trivial 任务先要求 3 步计划，并明确“不会做什么”。",
                "对高风险改动加 approval gate，让方向错误在写代码前暴露出来。",
            ],
        },
        {
            "title": f"修改发生了，但验证经常缺席（{counts['unverified_edit_sessions']}）",
            "summary": f"从会话信号看，你有不少实现型 session 做了改动，但没有明显测试或验证痕迹。短期看这能加快推进，长期看会让本来已经想清楚的问题又回到“要不要相信这次改动”的不确定状态。",
            "bullets": [
                "把验证要求写进 prompt 本体，而不是留到最后临时决定。",
                "即使跑不了完整测试，也让 Codex 执行最相关的 lint、typecheck、targeted test 或手工验证说明。",
            ],
        },
        {
            "title": f"外部依赖工作流还缺 preflight（{counts['integration_risk_sessions']}）",
            "summary": f"这不是说这 <strong>{counts['integration_risk_sessions']}</strong> 个依赖外部系统的 session 都失败了，而是它们都天然更脆弱：只要 MCP、鉴权、网络、环境其中一个没准备好，整个 workflow 就会在中途被打断。",
            "bullets": [
                "凡是依赖 MCP、Web 或外部 API 的任务，先列工具清单并验证真正依赖的那个。",
                "一旦 preflight 失败，就立刻停下来，不要先开始正文工作再回头补环境。",
            ],
        },
    ]

    feature_cards = [
        {
            "title": "调查型会话要带着终点开始",
            "summary": "适合你需要先读懂代码，但不想让理解停在理解本身的时候。",
            "why": f"你有 <strong>{counts['exploration_only_sessions']}</strong> 个探索型 session 没有转成 patch 或明确交付，这说明你最需要的不是更多阅读能力，而是把阅读结果压缩成一个可用结论。",
            "impact": "要求 Codex 在理解之后必须给出 patch、memo 或 checklist，可以显著减少未来重复加载同一片上下文的成本。",
            "prompt": "先扫描这个仓库。找出入口文件、主调用链，以及真正控制这个行为的最小文件集合。给我一个很短的架构总结。最后必须交付以下三者之一：1) 最小安全修改方案；2) review memo；3) 下一步 checklist。不要停在泛泛解释。",
        },
        {
            "title": "复杂实现先锁范围再动手",
            "summary": "适合范围不小、风险不低，或者你很在意不要走偏的实现任务。",
            "why": f"你有 <strong>{counts['complex_without_plan_sessions']}</strong> 个复杂工作流没有显式规划。对你来说，真正昂贵的不是写代码本身，而是写了之后发现方向偏了、范围扩了、或者改动面超预期。",
            "impact": "先让 Codex 说清楚要读什么、改什么、不改什么，你就能把方向错误拦在代码产生之前，而不是事后回滚。",
            "prompt": "在写代码之前，先给我一个 3 步计划：你会读哪些文件、预计改哪些文件、怎么验证结果，并明确你不会做什么。等我确认后，再只实现最小安全改动。",
        },
        {
            "title": "每次修改都自带验证",
            "summary": "适合真正要落 patch，又不想在“看起来改好了”上赌运气的时候。",
            "why": f"你有 <strong>{counts['unverified_edit_sessions']}</strong> 个做了改动却没有明显验证信号的 session。对你的工作方式来说，验证不是锦上添花，而是把判断力真正变成可信交付的最后一公里。",
            "impact": "只要把验证写进 prompt，Codex 就更难把它当成可省略步骤；即使不能跑完整测试，也会留下一个可追溯的可信度说明。",
            "prompt": "先读代码并给出最小修改方案。实现后必须执行你能做的最相关验证：优先跑 targeted test、typecheck、lint；如果这些都不可行，就明确写出你做了哪些手工验证、还有什么残余风险。",
        },
        {
            "title": "外部依赖工作流先做 preflight",
            "summary": "适合 Sentry、行情、Notion、MCP 或任何一旦断连就会整段卡住的 session。",
            "why": f"你有 <strong>{counts['integration_risk_sessions']}</strong> 个 session 进入了依赖外部系统的工作流。对这类任务，最浪费时间的不是能力不够，而是开始以后才发现连接、鉴权或环境不成立。",
            "impact": "先做 30 秒 preflight，能把“做到一半才发现工具不可用”的损耗几乎全部提前暴露出来。",
            "prompt": "在开始工作流之前先做 preflight check。列出当前可用的外部工具或 MCP，测试我们真正依赖的那个；如果依赖缺失、未鉴权或返回异常，立刻停下来告诉我，不要先开始正文工作。",
        },
        {
            "title": "把 sidecar 用在非关键路径",
            "summary": "适合一个任务里既有关键路径，又有一两个边界清晰的查事实子任务。",
            "why": f"在复杂工作流里，你有 <strong>{counts['complex_without_delegate_sessions']}</strong> 个 session 仍然是单线程推进，但真正的 delegation 只有 <strong>{counts['delegation_sessions']}</strong> 个。你其实很适合 sidecar，只是应该把它限定在不会阻塞下一步的小任务上。",
            "impact": "这样做的价值不是‘把工作甩出去’，而是让主线程保留判断和整合，把并行只用在那些可以明显加速但不改变决策权的子任务上。",
            "prompt": "主实现留在当前上下文里做；如果有不会阻塞下一步的事实查找、测试修复或文档抽取子任务，就起一个 sidecar agent 去做。不要把关键路径任务委派出去，等 sidecar 返回后再整合进主线程。",
        },
    ]

    horizon_cards = [
        {
            "title": "发布与上线前检查可以变成自治 operator",
            "possible": f"你已经有 <strong>{clusters.get('Git / 发布协作', 0)}</strong> 个 Git / 发布协作 session，但真正带自动化痕迹的只有 <strong>{counts['automation_sessions']}</strong> 个。这说明工作流知识已经有了，缺的是一个可反复执行的 preflight + execute 模板。",
            "tip": "先不要一口气做到全自动发布。先把分支状态、tag、remote、鉴权、CI 状态这些前置检查独立出来，让 agent 先做 preflight，再决定是否推进。",
            "prompt": "把我的发布流程改造成一个可自治的 preflight operator。第一阶段只负责检查分支、tag、remote、鉴权、CI 状态，并生成一份 go / no-go 报告；只有全部通过时，才提出下一步执行建议。不要直接发布。",
        },
        {
            "title": "市场分析适合升级成定时报告与条件提醒",
            "possible": f"你已经有 <strong>{counts['market_sessions']}</strong> 个市场 / 技术分析 session，也已经在用 skill 和外部行情数据。下一步不一定是更长的分析对话，而是把重复判断折叠成固定格式的观察哨与条件式提醒。",
            "tip": "先从一个很窄的版本开始，例如每周一次 BTC / ETH 多周期简报，只有关键结构变化或触发条件出现时才升级成深入分析。",
            "prompt": "为我的 BTC 和 ETH 建一个固定格式的周期报告工作流。默认输出周报：多时间框架结构、关键位、触发条件、失效条件、下周观察重点。只有当关键条件满足时，才升级成详细交易计划。",
        },
        {
            "title": "主线程实现 + sidecar 验证会成为更自然的工程模式",
            "possible": f"你的复杂任务里有 <strong>{counts['complex_without_delegate_sessions']}</strong> 个 session 仍是单线程，但很多子任务其实天然可以拆成“主实现”和“事实 / 测试 / 文档”两条线。随着你更习惯 delegation，这会是最符合你工作方式的增益点。",
            "tip": "选一个明显的多文件修复任务先试一次。让主线程保留设计和整合，sidecar 只负责不会改变决策权的事实查找、测试修复或补文档。",
            "prompt": "把这个实现任务改成双轨模式：主线程负责读代码、做设计、落关键改动；sidecar 只负责非阻塞的事实查找、测试修复或文档抽取。任何影响方案选择的决定，都必须回到主线程确认。",
        },
    ]

    return {
        "profile": "usage-insights",
        "title": title,
        "meta": {
            **summary["meta"],
            "report_generated_at": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M"),
            "source_roots": [str(path) for path in source_roots],
        },
        "glance_sections": [
            {
                "lead": "你主要在做什么：",
                "body": f"你的 Codex 工作大多集中在 Klook 前端与生产工程（约 {counts['klook_sessions']} 个 sessions），其次是市场 / 技术分析工作流（约 {counts['market_sessions']} 个）和 Codex skill / 工具链建设（约 {counts['codex_meta_sessions']} 个）。",
                "href": "#section-work",
                "cta": "你在做什么 ->",
            },
            {
                "lead": "你实际上怎么用 Codex：",
                "body": f"shell 优先、重调查、改动前很谨慎。你有 {counts['shell_sessions']} 个 session 使用 shell / 工具，{counts['plan_sessions']} 个显式规划，但真正 patch 的只有 {counts['patch_sessions']} 个。这说明 Codex 现在更像你的 repo investigator、reviewer 和 debugger。",
                "href": "#section-usage",
                "cta": "你如何使用 Codex ->",
            },
            {
                "lead": "令人印象深刻的地方：",
                "body": "你已经在本地代码、MCP 驱动的真实系统、自定义 skills 和少量 delegation 之间切换使用 Codex。这更像 operator workflow，而不是普通聊天。",
                "href": "#section-wins",
                "cta": "亮眼之处 ->",
            },
            {
                "lead": "接下来最该改进的地方：",
                "body": "探索仍然多于交付，验证偏少，而 delegation 和 automation 这类高杠杆能力还处在早期。",
                "href": "#section-friction",
                "cta": "待改进点 ->",
            },
            {
                "lead": "未来最值得押注的方向：",
                "body": "把发布前检查、市场简报和 sidecar 验证做成更自治的 workflow，让 Codex 从强协作者进一步变成稳定 operator。",
                "href": "#section-horizon",
                "cta": "未来展望 ->",
            },
        ],
        "nav": [
            {"href": "#section-work", "label": "你在做什么"},
            {"href": "#section-usage", "label": "你如何使用 Codex"},
            {"href": "#section-wins", "label": "令人印象深刻的事"},
            {"href": "#section-patterns", "label": "新的使用方式"},
            {"href": "#section-friction", "label": "需要改进的地方"},
            {"href": "#section-features", "label": "更适合你的用法"},
            {"href": "#section-horizon", "label": "未来展望"},
        ],
        "stats": [
            {"value": summary["meta"]["total_sessions"], "label": "会话数"},
            {"value": summary["meta"]["days_span"], "label": "跨度天数"},
            {"value": counts["shell_sessions"], "label": "Shell 会话"},
            {"value": counts["patch_sessions"], "label": "Patch 会话"},
            {"value": counts["mcp_sessions"], "label": "MCP 会话"},
            {"value": counts["delegation_sessions"], "label": "委派会话"},
        ],
        "charts": {
            "top_workflows": {"title": "主要工作流", "items": top["workflows"], "color": "#2563eb"},
            "top_repos": {"title": "最常工作的仓库", "items": top["repos"], "color": "#8b5cf6"},
            "top_tools": {"title": "按 Session 统计的常用工具", "items": top["tools"], "color": "#0891b2"},
            "top_sequences": {"title": "重复出现的工具链", "items": top["sequences"], "color": "#6366f1"},
            "top_skills": {"title": "真实使用过的 Skills", "items": top["skills"], "color": "#16a34a"},
            "top_mcp": {"title": "外部集成", "items": top["mcp"], "color": "#f59e0b"},
            "friction_signals": {"title": "问题分类（按会话信号推断）", "items": top["friction_signals"], "color": "#dc2626"},
        },
        "work_areas": work_areas,
        "usage_paragraphs": usage_paragraphs,
        "key_insight": "你使用 Codex 的方式，更像高信任度的 repo investigator 和 workflow synthesizer，而不是纯代码生成器。你的强项是判断力，短板是把这些判断更稳定地转成“经过验证的交付”。",
        "wins_intro": "你这段 Codex 历史里最有意思的地方，不只是“你会用它写代码”，而是你已经把它拉进了调试、review、领域分析、工具链设计和外部系统推理。",
        "wins": impressive_cards,
        "patterns_intro": "这些是你正在形成中的 Codex 使用方式，它们已经明显超出了“打开文件、问个问题、要段代码”的普通模式。",
        "patterns": pattern_cards,
        "frictions_intro": "你的历史已经显示出很强的杠杆，但也很清楚地暴露了当前操作方式还在浪费哪些价值。下面的图不是“报错日志”，而是按会话行为信号推断出来的高摩擦分类。",
        "friction_notes_title": "这张图最值得你关注什么",
        "friction_notes": [
            f"<strong>{counts['exploration_only_sessions']}</strong> 个探索型 session 没有沉淀成 patch 或明确交付，这是你当前最主要的隐性损耗。",
            f"<strong>{counts['unverified_edit_sessions']}</strong> 个实现型 session 缺少明显验证痕迹，说明“最后一公里”还不够稳定。",
            f"<strong>{counts['integration_risk_sessions']}</strong> 个外部依赖 session 提醒我们：preflight 不是仪式，而是节省整段工作流的保险丝。",
        ],
        "frictions": friction_cards,
        "features_intro": "如果你想把 Codex 用得更好，下面这些 prompt 和习惯更贴近你的真实行为模式，而不是泛泛建议。我把“为什么这对你有用”也单独写出来了，这样你能看清它解决的是哪一种摩擦。",
        "features": feature_cards,
        "horizon_intro": "如果继续沿着你现在的使用轨迹往前走，最自然的演化不是“让 Codex 更会聊天”，而是把你已经验证过的高价值 workflow 进一步做成半自治甚至自治的 operator。",
        "horizon": horizon_cards,
    }


def render_feature_card(card: dict) -> str:
    return f"""
      <div class="feature-card">
        <div class="feature-title">{html.escape(card['title'])}</div>
        <div class="feature-oneliner">{html.escape(card['summary'])}</div>
        <div class="feature-why"><strong>为什么适合你：</strong>{card['why']}</div>
        <div class="feature-impact"><strong>这样做会改变什么：</strong>{card['impact']}</div>
        {copyable_prompt_block(card['prompt'])}
      </div>"""


def render_horizon_card(card: dict) -> str:
    return f"""
      <div class="horizon-card">
        <div class="horizon-title">{html.escape(card['title'])}</div>
        <div class="horizon-possible">{card['possible']}</div>
        <div class="horizon-tip"><strong>怎么开始：</strong>{card['tip']}</div>
        {copyable_prompt_block(card['prompt'])}
      </div>"""


def render_usage_html(report: dict) -> str:
    charts = report["charts"]
    work_area_html = "\n".join(
        f"""
        <div class="project-area">
          <div class="area-header">
            <span class="area-name">{html.escape(area['name'])}</span>
            <span class="area-count">~{area['count']} sessions</span>
          </div>
          <div class="area-desc">{area['desc']}</div>
        </div>"""
        for area in report["work_areas"]
        if area["count"]
    )

    usage_html = "\n".join(f"<p>{paragraph}</p>" for paragraph in report["usage_paragraphs"])
    impressive_html = "\n".join(
        f"""
        <div class="big-win">
          <div class="big-win-title">{html.escape(card['title'])}</div>
          <div class="big-win-desc">{card['desc']}</div>
        </div>"""
        for card in report["wins"]
    )
    pattern_html = "\n".join(
        f"""
        <div class="pattern-card">
          <div class="pattern-title">{html.escape(card['title'])}</div>
          <div class="pattern-summary">{html.escape(card['summary'])}</div>
          <div class="pattern-detail">{card['detail']}</div>
        </div>"""
        for card in report["patterns"]
    )
    friction_html = "\n".join(
        f"""
        <div class="friction-category">
          <div class="friction-title">{html.escape(card['title'])}</div>
          <div class="friction-desc">{card['summary']}</div>
          <ul class="friction-examples">{''.join(f'<li>{html.escape(item)}</li>' for item in card['bullets'])}</ul>
        </div>"""
        for card in report["frictions"]
    )
    friction_notes_html = "\n".join(
        f'<div class="chart-note-item">{note}</div>'
        for note in report["friction_notes"]
    )
    features_html = "\n".join(render_feature_card(card) for card in report["features"])
    horizon_html = "\n".join(render_horizon_card(card) for card in report["horizon"])
    top_workflow_rows = bar_rows(charts["top_workflows"]["items"], charts["top_workflows"]["color"])
    top_tool_rows = bar_rows(charts["top_tools"]["items"], charts["top_tools"]["color"])
    top_repo_rows = bar_rows(charts["top_repos"]["items"], charts["top_repos"]["color"])
    top_skill_rows = bar_rows(charts["top_skills"]["items"], charts["top_skills"]["color"])
    top_mcp_rows = bar_rows(charts["top_mcp"]["items"], charts["top_mcp"]["color"])
    top_sequence_rows = bar_rows(charts["top_sequences"]["items"], charts["top_sequences"]["color"])
    friction_signal_rows = bar_rows(charts["friction_signals"]["items"], charts["friction_signals"]["color"])
    footer_sources = " 和 ".join(html.escape(path) for path in report["meta"]["source_roots"])
    report_title = html.escape(report["title"])

    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>{report_title}</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif; background: #f8fafc; color: #334155; line-height: 1.65; padding: 48px 24px; }}
    .container {{ max-width: 860px; margin: 0 auto; }}
    h1 {{ font-size: 32px; font-weight: 700; color: #0f172a; margin-bottom: 8px; }}
    h2 {{ font-size: 20px; font-weight: 600; color: #0f172a; margin-top: 48px; margin-bottom: 16px; }}
    .subtitle {{ color: #64748b; font-size: 15px; margin-bottom: 32px; }}
    .nav-toc {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 24px 0 32px 0; padding: 16px; background: white; border-radius: 8px; border: 1px solid #e2e8f0; }}
    .nav-toc a {{ font-size: 12px; color: #64748b; text-decoration: none; padding: 6px 12px; border-radius: 6px; background: #f1f5f9; transition: all 0.15s; }}
    .nav-toc a:hover {{ background: #e2e8f0; color: #334155; }}
    .stats-row {{ display: flex; gap: 24px; margin-bottom: 40px; padding: 20px 0; border-top: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; flex-wrap: wrap; }}
    .stat {{ text-align: center; }}
    .stat-value {{ font-size: 24px; font-weight: 700; color: #0f172a; }}
    .stat-label {{ font-size: 11px; color: #64748b; text-transform: uppercase; }}
    .at-a-glance {{ background: linear-gradient(135deg, #ecfeff 0%, #cffafe 100%); border: 1px solid #06b6d4; border-radius: 12px; padding: 20px 24px; margin-bottom: 32px; }}
    .glance-title {{ font-size: 16px; font-weight: 700; color: #155e75; margin-bottom: 16px; }}
    .glance-sections {{ display: flex; flex-direction: column; gap: 12px; }}
    .glance-section {{ font-size: 14px; color: #164e63; line-height: 1.6; }}
    .glance-section strong {{ color: #155e75; }}
    .see-more {{ color: #0f766e; text-decoration: none; font-size: 13px; white-space: nowrap; }}
    .see-more:hover {{ text-decoration: underline; }}
    .project-areas {{ display: flex; flex-direction: column; gap: 12px; margin-bottom: 32px; }}
    .project-area {{ background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; }}
    .area-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; gap: 12px; }}
    .area-name {{ font-weight: 600; font-size: 15px; color: #0f172a; }}
    .area-count {{ font-size: 12px; color: #64748b; background: #f1f5f9; padding: 2px 8px; border-radius: 4px; white-space: nowrap; }}
    .area-desc {{ font-size: 14px; color: #475569; line-height: 1.55; }}
    .narrative {{ background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 20px; margin-bottom: 24px; }}
    .narrative p {{ margin-bottom: 12px; font-size: 14px; color: #475569; line-height: 1.7; }}
    .key-insight {{ background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 12px 16px; margin-top: 12px; font-size: 14px; color: #166534; }}
    .section-intro {{ font-size: 14px; color: #64748b; margin-bottom: 16px; }}
    .charts-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin: 24px 0; }}
    .chart-card {{ background: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; }}
    .chart-title {{ font-size: 12px; font-weight: 600; color: #64748b; text-transform: uppercase; margin-bottom: 12px; }}
    .bar-row {{ display: flex; align-items: center; margin-bottom: 8px; }}
    .bar-label {{ width: 160px; font-size: 11px; color: #475569; flex-shrink: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
    .bar-track {{ flex: 1; height: 6px; background: #f1f5f9; border-radius: 3px; margin: 0 8px; }}
    .bar-fill {{ height: 100%; border-radius: 3px; }}
    .bar-value {{ width: 34px; font-size: 11px; font-weight: 500; color: #64748b; text-align: right; }}
    .big-wins, .patterns-section, .features-section, .friction-categories, .horizon-section {{ display: flex; flex-direction: column; gap: 12px; margin-bottom: 24px; }}
    .big-win {{ background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 16px; }}
    .big-win-title {{ font-weight: 600; font-size: 15px; color: #166534; margin-bottom: 8px; }}
    .big-win-desc {{ font-size: 14px; color: #15803d; line-height: 1.55; }}
    .pattern-card {{ background: #f0f9ff; border: 1px solid #7dd3fc; border-radius: 8px; padding: 16px; }}
    .pattern-title {{ font-weight: 600; font-size: 15px; color: #0f172a; margin-bottom: 6px; }}
    .pattern-summary {{ font-size: 14px; color: #475569; margin-bottom: 8px; }}
    .pattern-detail {{ font-size: 13px; color: #334155; line-height: 1.55; }}
    .friction-category {{ background: #fef2f2; border: 1px solid #fca5a5; border-radius: 8px; padding: 16px; }}
    .friction-title {{ font-weight: 600; font-size: 15px; color: #991b1b; margin-bottom: 6px; }}
    .friction-desc {{ font-size: 13px; color: #7f1d1d; margin-bottom: 10px; line-height: 1.55; }}
    .friction-examples {{ margin: 0 0 0 20px; font-size: 13px; color: #334155; }}
    .friction-examples li {{ margin-bottom: 4px; }}
    .chart-note-list {{ display: flex; flex-direction: column; gap: 10px; }}
    .chart-note-item {{ font-size: 13px; color: #475569; line-height: 1.6; }}
    .feature-card {{ background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; padding: 16px; }}
    .feature-title {{ font-weight: 600; font-size: 15px; color: #0f172a; margin-bottom: 6px; }}
    .feature-oneliner {{ font-size: 14px; color: #475569; margin-bottom: 10px; }}
    .feature-why, .feature-impact {{ font-size: 13px; color: #334155; line-height: 1.65; margin-bottom: 10px; }}
    .copyable-prompt-section {{ margin-top: 14px; padding-top: 14px; border-top: 1px solid #dbeafe; }}
    .prompt-label {{ font-size: 12px; font-weight: 600; color: #64748b; margin-bottom: 10px; }}
    .copyable-prompt-row {{ background: #f8fafc; padding: 12px; border-radius: 6px; border: 1px solid #e2e8f0; display: flex; align-items: flex-start; gap: 8px; }}
    .copyable-prompt {{ flex: 1; font-family: monospace; font-size: 12px; color: #334155; white-space: pre-wrap; }}
    .horizon-card {{ background: linear-gradient(135deg, #faf5ff 0%, #f5f3ff 100%); border: 1px solid #c4b5fd; border-radius: 8px; padding: 16px; }}
    .horizon-title {{ font-weight: 600; font-size: 15px; color: #5b21b6; margin-bottom: 8px; }}
    .horizon-possible {{ font-size: 14px; color: #334155; line-height: 1.6; margin-bottom: 10px; }}
    .horizon-tip {{ font-size: 13px; color: #6b21a8; background: rgba(255,255,255,0.7); padding: 10px 12px; border-radius: 6px; line-height: 1.6; }}
    .copy-btn {{ background: #e2e8f0; border: none; border-radius: 4px; padding: 4px 8px; font-size: 11px; cursor: pointer; color: #475569; flex-shrink: 0; }}
    .copy-btn:hover {{ background: #cbd5e1; }}
    .empty {{ color: #94a3b8; font-size: 13px; }}
    .footer-note {{ color: #94a3b8; font-size: 12px; margin-top: 24px; }}
    code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
    @media (max-width: 720px) {{
      .charts-row {{ grid-template-columns: 1fr; }}
      .stats-row {{ justify-content: center; }}
      .bar-label {{ width: 120px; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <h1>{report_title}</h1>
    <p class="subtitle">{report['meta']['total_sessions']} 个 sessions | {report['meta']['date_range']} | 生成时间 {report['meta']['report_generated_at']}</p>

    <div class="at-a-glance">
      <div class="glance-title">一眼看完</div>
      <div class="glance-sections">
        {''.join(f'<div class="glance-section"><strong>{html.escape(item["lead"])}</strong>{item["body"]} <a href="{item["href"]}" class="see-more">{item["cta"]}</a></div>' for item in report["glance_sections"])}
      </div>
    </div>

    <nav class="nav-toc">
      {''.join(f'<a href="{item["href"]}">{item["label"]}</a>' for item in report["nav"])}
    </nav>

    <div class="stats-row">
      {''.join(f'<div class="stat"><div class="stat-value">{item["value"]}</div><div class="stat-label">{item["label"]}</div></div>' for item in report["stats"])}
    </div>

    <h2 id="section-work">你在做什么</h2>
    <div class="project-areas">
      {work_area_html}
    </div>

    <div class="charts-row">
      <div class="chart-card">
        <div class="chart-title">{charts["top_workflows"]["title"]}</div>
        {top_workflow_rows}
      </div>
      <div class="chart-card">
        <div class="chart-title">{charts["top_repos"]["title"]}</div>
        {top_repo_rows}
      </div>
    </div>

    <h2 id="section-usage">你如何使用 Codex</h2>
    <div class="narrative">
      {usage_html}
      <div class="key-insight"><strong>关键模式：</strong>{report["key_insight"]}</div>
    </div>

    <div class="charts-row">
      <div class="chart-card">
        <div class="chart-title">{charts["top_tools"]["title"]}</div>
        {top_tool_rows}
      </div>
      <div class="chart-card">
        <div class="chart-title">{charts["top_sequences"]["title"]}</div>
        {top_sequence_rows}
      </div>
    </div>

    <div class="charts-row">
      <div class="chart-card">
        <div class="chart-title">{charts["top_skills"]["title"]}</div>
        {top_skill_rows}
      </div>
      <div class="chart-card">
        <div class="chart-title">{charts["top_mcp"]["title"]}</div>
        {top_mcp_rows}
      </div>
    </div>

    <h2 id="section-wins">令人印象深刻的事</h2>
    <p class="section-intro">{report["wins_intro"]}</p>
    <div class="big-wins">
      {impressive_html}
    </div>

    <h2 id="section-patterns">新的使用方式</h2>
    <p class="section-intro">{report["patterns_intro"]}</p>
    <div class="patterns-section">
      {pattern_html}
    </div>

    <h2 id="section-friction">需要改进的地方</h2>
    <p class="section-intro">{report["frictions_intro"]}</p>
    <div class="charts-row">
      <div class="chart-card">
        <div class="chart-title">{charts["friction_signals"]["title"]}</div>
        {friction_signal_rows}
      </div>
      <div class="chart-card">
        <div class="chart-title">{report["friction_notes_title"]}</div>
        <div class="chart-note-list">
          {friction_notes_html}
        </div>
      </div>
    </div>
    <div class="friction-categories">
      {friction_html}
    </div>

    <h2 id="section-features">更适合你的用法</h2>
    <p class="section-intro">{report["features_intro"]}</p>
    <div class="features-section">
      {features_html}
    </div>

    <h2 id="section-horizon">未来展望</h2>
    <p class="section-intro">{report["horizon_intro"]}</p>
    <div class="horizon-section">
      {horizon_html}
    </div>

    <p class="footer-note">数据主来源：{footer_sources}。这份报告有意忽略重复的 system / developer boilerplate，除非它们反映了稳定的使用习惯。</p>
  </div>
  <script>
    function copyText(btn) {{
      const code = btn.previousElementSibling;
      navigator.clipboard.writeText(code.textContent).then(() => {{
        btn.textContent = '已复制';
        setTimeout(() => {{ btn.textContent = '复制'; }}, 1600);
      }});
    }}
  </script>
</body>
</html>
"""


def render_report(report: dict, output_format: str) -> str:
    if output_format == "json":
        return json.dumps(report, ensure_ascii=False, indent=2)
    return render_usage_html(report)


def build_report(sessions: list[Session], title: str, source_roots: list[Path]) -> dict:
    summary = summarize_sessions(sessions)
    return build_usage_report_data(summary, title=title, source_roots=source_roots)


def infer_default_format(output_path: Path) -> str:
    if output_path.suffix.lower() == ".json":
        return "json"
    return "html"


def normalize_output_format(raw_format: str | None, output_path: Path) -> str:
    if raw_format:
        return raw_format
    return infer_default_format(output_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze Codex transcript history and generate a structured usage report.",
    )
    parser.add_argument(
        "--source-root",
        action="append",
        default=[],
        help="Session source directory or JSONL file. Repeat this flag to add multiple roots. Defaults to ~/.codex/sessions and ~/.codex/archived_sessions.",
    )
    parser.add_argument(
        "--profile",
        default=DEFAULT_PROFILE,
        choices=[DEFAULT_PROFILE],
        help="Report profile. Current built-in profile: usage-insights.",
    )
    parser.add_argument(
        "--format",
        choices=["html", "json"],
        help="Output format. Defaults to html unless --output ends with .json.",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT_NAME,
        help="Output report path. Defaults to ./codex-insights-report.html",
    )
    parser.add_argument(
        "--title",
        default=DEFAULT_TITLE,
        help="Report title shown in the output.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    source_roots = [Path(path).expanduser() for path in args.source_root] or list(DEFAULT_SESSION_ROOTS)
    output_path = Path(args.output).expanduser()
    output_format = normalize_output_format(args.format, output_path)

    session_paths = iter_session_paths(source_roots)
    if not session_paths:
        raise SystemExit(
            "No session transcripts found. Check --source-root or confirm that ~/.codex history exists.",
        )

    sessions = [load_session(path) for path in session_paths]
    report = build_report(sessions, title=args.title, source_roots=source_roots)
    if report.get("profile") != args.profile:
        raise SystemExit(f"Unsupported profile requested: {args.profile}")
    output_text = render_report(report, output_format)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(output_text)
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
