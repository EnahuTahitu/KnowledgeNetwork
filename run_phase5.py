"""Run phase 5: centrality analysis and gap identification."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
SRC_DIR = CURRENT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from wec_kg.analysis import build_analysis_payload, load_graphml, render_report_markdown, write_report
from wec_kg.io_utils import write_json
from wec_kg.logging_utils import setup_logging


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run WEC KG phase 5 analysis")
    parser.add_argument(
        "--input-graphml",
        type=Path,
        default=CURRENT_DIR / "output" / "research_graph.graphml",
        help="Path to phase 4 GraphML file",
    )
    parser.add_argument(
        "--output-report",
        type=Path,
        default=CURRENT_DIR / "output" / "report.md",
        help="Path to phase 5 markdown report",
    )
    parser.add_argument(
        "--output-summary",
        type=Path,
        default=CURRENT_DIR / "output" / "phase5_analysis_summary.json",
        help="Path to phase 5 JSON summary",
    )
    return parser


def _build_summary(payload: dict, report_path: Path, graph_path: Path) -> dict:
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_graphml": str(graph_path),
        "output_report": str(report_path),
        "node_count": payload["graph"]["node_count"],
        "edge_count": payload["graph"]["edge_count"],
        "central_topics_count": len(payload["top_central_topics"]),
        "pillar_count": len(payload["research_pillars"]),
        "leaf_topics_count": len(payload["niche_topics"]["leaf_topics"]),
        "isolated_topics_count": len(payload["niche_topics"]["isolated_topics"]),
        "knowledge_gaps_count": len(payload["knowledge_gaps"]),
    }


def main() -> None:
    setup_logging()
    logger = logging.getLogger(__name__)
    args = _build_arg_parser().parse_args()

    if not args.input_graphml.exists():
        logger.error("Input graph not found: %s", args.input_graphml)
        sys.exit(1)

    logger.info("Loading graph: %s", args.input_graphml)
    graph = load_graphml(args.input_graphml)

    payload = build_analysis_payload(graph)
    report_markdown = render_report_markdown(payload)
    write_report(args.output_report, report_markdown)
    logger.info("Wrote report: %s", args.output_report)

    summary = _build_summary(payload, args.output_report, args.input_graphml)
    write_json(summary, args.output_summary)
    logger.info("Wrote summary: %s", args.output_summary)

    logger.info(
        "Phase 5 completed: nodes=%s edges=%s central_topics=%s pillars=%s",
        summary["node_count"],
        summary["edge_count"],
        summary["central_topics_count"],
        summary["pillar_count"],
    )


if __name__ == "__main__":
    main()
