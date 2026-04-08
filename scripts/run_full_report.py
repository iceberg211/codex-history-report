#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from build_usage_report import render_usage_html
from extract_session_facts import (
    DEFAULT_SESSION_ROOTS,
    build_evidence,
    iter_session_paths,
    load_session,
)

DEFAULT_OUTPUT_DIR = "reports"
DEFAULT_TITLE = "Codex 使用洞察"
REQUIRED_REPORT_KEYS = {
    "profile",
    "title",
    "meta",
    "glance_sections",
    "nav",
    "stats",
    "charts",
    "work_areas",
    "usage_paragraphs",
    "key_insight",
    "wins_intro",
    "wins",
    "patterns_intro",
    "patterns",
    "frictions_intro",
    "friction_notes_title",
    "friction_notes",
    "frictions",
    "features_intro",
    "features",
    "horizon_intro",
    "horizon",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the local Codex history reporting workflow: extract evidence, prepare an analysis handoff, and render HTML when report JSON is available.",
    )
    parser.add_argument(
        "--source-root",
        action="append",
        default=[],
        help="Session source directory or JSONL file. Repeat this flag to add multiple roots. Defaults to ~/.codex/sessions and ~/.codex/archived_sessions.",
    )
    parser.add_argument(
        "--output-dir",
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for generated files. Defaults to ./reports",
    )
    parser.add_argument(
        "--evidence-output",
        help="Optional evidence JSON path. Defaults to <output-dir>/codex-history-evidence.json",
    )
    parser.add_argument(
        "--report-output",
        help="Optional report JSON path. Defaults to <output-dir>/codex-history-report.json",
    )
    parser.add_argument(
        "--html-output",
        help="Optional HTML output path. Defaults to <output-dir>/codex-history-report.html",
    )
    parser.add_argument(
        "--prompt-output",
        help="Optional analysis handoff markdown path. Defaults to <output-dir>/codex-history-analysis-request.md",
    )
    parser.add_argument(
        "--title",
        default=DEFAULT_TITLE,
        help="Optional report title used when rendering HTML.",
    )
    parser.add_argument(
        "--skip-extract",
        action="store_true",
        help="Skip transcript extraction and reuse the existing evidence JSON.",
    )
    return parser.parse_args()



def ensure_report_shape(report: dict[str, object]) -> None:
    missing = sorted(REQUIRED_REPORT_KEYS.difference(report.keys()))
    if missing:
        raise SystemExit(
            "Report JSON is missing required keys: " + ", ".join(missing),
        )



def write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")



def format_top_list(items: list[dict[str, object]], limit: int = 5) -> str:
    if not items:
        return "- 无"
    lines = []
    for item in items[:limit]:
        lines.append(f"- {item['name']}: {item['count']}")
    return "\n".join(lines)



def build_analysis_request(
    evidence: dict[str, object],
    evidence_path: Path,
    report_path: Path,
    html_path: Path,
    title: str,
    repo_root: Path,
) -> str:
    meta = evidence.get("meta", {})
    summary = evidence.get("summary", {})
    analysis_prompt = (repo_root / "references" / "analysis-prompt.md").resolve()
    report_playbook = (repo_root / "references" / "report-playbook.md").resolve()
    report_schema = (repo_root / "references" / "report-schema.md").resolve()
    evidence_path = evidence_path.resolve()
    report_path = report_path.resolve()
    html_path = html_path.resolve()

    top_workflows = format_top_list(summary.get("top_workflow_candidates", []))
    top_tools = format_top_list(summary.get("top_tool_surfaces", []))
    top_skills = format_top_list(summary.get("top_skills", []))
    top_mcp = format_top_list(summary.get("top_mcp_servers", []))

    return (
        f"# Codex History Report Analysis Request\n\n"
        "这是一份给 Codex 的本地分析任务包。\n"
        "transcript 证据已经提取完成，下一步是基于 evidence JSON 生成洞察页面需要的报告 JSON，然后渲染成 HTML。\n\n"
        "## 本次运行概览\n\n"
        f"- 会话总数：{meta.get('total_sessions', 'unknown')}\n"
        f"- 日期范围：{meta.get('date_range', 'unknown')}\n"
        f"- evidence JSON：`{evidence_path}`\n"
        f"- 目标报告 JSON：`{report_path}`\n"
        f"- 目标 HTML：`{html_path}`\n"
        f"- 报告标题：`{title}`\n\n"
        "## 读取这些文件\n\n"
        f"- `{analysis_prompt}`\n"
        f"- `{report_playbook}`\n"
        f"- `{report_schema}`\n"
        f"- `{evidence_path}`\n\n"
        "## evidence 快照\n\n"
        "### 主要工作流\n"
        f"{top_workflows}\n\n"
        "### 主要工具面\n"
        f"{top_tools}\n\n"
        "### 主要 skills\n"
        f"{top_skills}\n\n"
        "### 主要 MCP\n"
        f"{top_mcp}\n\n"
        "## 分析约束\n\n"
        "- transcript 文件是主来源，不要依赖猜测补全关键结论\n"
        "- 忽略重复 system / developer boilerplate，除非它们揭示长期偏好\n"
        "- 区分顶层用户工作流与子代理探索，不要默认双重计数\n"
        "- 输出必须符合报告页面结构，而不是极简摘要\n"
        "- 分析和生成尽量在本地完成，不要把 transcript 上传到外部服务\n\n"
        "## 直接交给 Codex 的任务\n\n"
        "```text\n"
        "请读取以下文件：\n"
        f"1. {analysis_prompt}\n"
        f"2. {report_playbook}\n"
        f"3. {report_schema}\n"
        f"4. {evidence_path}\n\n"
        "基于 evidence JSON 生成一份符合 report-schema.md 的完整报告 JSON。\n\n"
        "要求：\n"
        "- 所有结论必须来自 transcript 行为证据\n"
        "- 保留洞察 HTML 的章节结构和叙事密度\n"
        "- 区分 Skill / Plugin / MCP server / Agent / Automation / AGENTS.md 的适用边界\n"
        "- 不要输出 markdown 解释，只写 JSON 文件内容\n\n"
        f"把最终 JSON 写到：{report_path}\n"
        "完成后，再运行：\n"
        f'python3 scripts/render_report.py --input "{report_path}" --output "{html_path}" --title "{title}"\n'
        "```\n"
    )



def extract_evidence(source_roots: list[Path], output_path: Path) -> dict[str, object]:
    session_paths = iter_session_paths(source_roots)
    if not session_paths:
        raise SystemExit(
            "No session transcripts found. Check --source-root or confirm that ~/.codex history exists.",
        )

    sessions = [load_session(path) for path in session_paths]
    evidence = build_evidence(sessions, source_roots)
    write_json(output_path, evidence)
    return evidence



def render_report(report_path: Path, html_path: Path, title: str) -> None:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    ensure_report_shape(report)
    if title:
        report["title"] = title
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(render_usage_html(report), encoding="utf-8")



def main() -> None:
    args = parse_args()
    repo_root = Path(__file__).resolve().parent.parent
    output_dir = Path(args.output_dir).expanduser()
    evidence_path = Path(args.evidence_output).expanduser() if args.evidence_output else output_dir / "codex-history-evidence.json"
    report_path = Path(args.report_output).expanduser() if args.report_output else output_dir / "codex-history-report.json"
    html_path = Path(args.html_output).expanduser() if args.html_output else output_dir / "codex-history-report.html"
    prompt_path = Path(args.prompt_output).expanduser() if args.prompt_output else output_dir / "codex-history-analysis-request.md"
    source_roots = [Path(path).expanduser() for path in args.source_root] or list(DEFAULT_SESSION_ROOTS)

    if args.skip_extract:
        if not evidence_path.exists():
            raise SystemExit(f"Evidence JSON not found: {evidence_path}")
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        print(f"Reused evidence: {evidence_path}")
    else:
        evidence = extract_evidence(source_roots, evidence_path)
        print(f"Wrote evidence: {evidence_path}")

    prompt_path.parent.mkdir(parents=True, exist_ok=True)
    prompt_path.write_text(
        build_analysis_request(
            evidence=evidence,
            evidence_path=evidence_path,
            report_path=report_path,
            html_path=html_path,
            title=args.title,
            repo_root=repo_root,
        ),
        encoding="utf-8",
    )
    print(f"Wrote analysis request: {prompt_path}")

    if report_path.exists():
        render_report(report_path, html_path, args.title)
        print(f"Wrote HTML: {html_path}")
    else:
        print(f"Report JSON not found yet: {report_path}")
        print("Next step: ask Codex to read the generated analysis request and write the report JSON.")


if __name__ == "__main__":
    main()
