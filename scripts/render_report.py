#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from build_usage_report import render_usage_html


DEFAULT_OUTPUT = "codex-history-report.html"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render a Codex history report JSON file into the legacy insights HTML layout.",
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Input report JSON path.",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        help="Output HTML path. Defaults to ./codex-history-report.html",
    )
    parser.add_argument(
        "--title",
        help="Optional title override for the rendered report.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input).expanduser()
    output_path = Path(args.output).expanduser()

    report = json.loads(input_path.read_text())
    if args.title:
        report["title"] = args.title

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_usage_html(report))
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
