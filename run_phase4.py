"""Run phase 4: graph construction, clustering, and layout."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
SRC_DIR = CURRENT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from wec_kg.graph_builder import build_clustered_keyword_graph, load_publications, write_graphml
from wec_kg.graph_metadata import aggregate_publication_metadata
from wec_kg.io_utils import write_json
from wec_kg.logging_utils import setup_logging


def _build_arg_parser() -> argparse.ArgumentParser:
    """Build the command-line interface for Phase 4."""

    parser = argparse.ArgumentParser(description="Run WEC KG phase 4: graph construction")
    parser.add_argument(
        "--input-publications",
        type=Path,
        default=CURRENT_DIR / "output" / "publications_data.json",
        help="Path to publications_data.json",
    )
    parser.add_argument(
        "--output-graphml",
        type=Path,
        default=CURRENT_DIR / "output" / "research_graph.graphml",
        help="Path to write GraphML output",
    )
    parser.add_argument(
        "--output-summary",
        type=Path,
        default=CURRENT_DIR / "output" / "phase4_graph_summary.json",
        help="Path to write build summary JSON",
    )
    parser.add_argument(
        "--output-metadata",
        type=Path,
        default=CURRENT_DIR / "output" / "graph_metadata.json",
        help="Path to write aggregated temporal/source metadata JSON",
    )
    parser.add_argument(
        "--prune-singletons",
        action="store_true",
        help="Remove keywords that appear only once in the corpus",
    )
    parser.add_argument(
        "--min-frequency",
        type=int,
        default=1,
        help="Minimum corpus frequency for a keyword to be included",
    )
    parser.add_argument(
        "--pilot-limit",
        type=int,
        default=None,
        help="Limit the number of publications processed for pilot runs",
    )
    return parser


def _summarize(summary, graph_path: Path) -> dict:
    """Create a JSON serializable summary payload."""

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "publications_processed": summary.publications_processed,
        "publications_with_keywords": summary.publications_with_keywords,
        "unique_keywords": summary.unique_keywords,
        "node_count": summary.node_count,
        "edge_count": summary.edge_count,
        "singleton_nodes_pruned": summary.singleton_nodes_pruned,
        "cluster_count": summary.cluster_count,
        "graphml_path": str(graph_path),
    }


def main() -> None:
    """Main entry point for Phase 4."""

    setup_logging()
    logger = logging.getLogger(__name__)
    args = _build_arg_parser().parse_args()

    if not args.input_publications.exists():
        logger.error("Input file not found: %s", args.input_publications)
        sys.exit(1)

    publications = load_publications(args.input_publications)
    if args.pilot_limit is not None and args.pilot_limit > 0:
        publications = publications[: args.pilot_limit]
        logger.info("Pilot mode: limited to first %s publications", args.pilot_limit)

    logger.info("Loaded %s publication records", len(publications))
    graph, summary = build_clustered_keyword_graph(
        publications,
        prune_singletons=args.prune_singletons,
        min_frequency=args.min_frequency,
    )

    logger.info(
        "Built graph with %s nodes, %s edges, %s clusters",
        summary.node_count,
        summary.edge_count,
        summary.cluster_count,
    )

    write_graphml(graph, args.output_graphml)
    logger.info("Wrote GraphML to %s", args.output_graphml)

    payload = _summarize(summary, args.output_graphml)
    write_json(payload, args.output_summary)
    logger.info("Wrote summary to %s", args.output_summary)

    metadata_payload = aggregate_publication_metadata(publications)
    write_json(metadata_payload, args.output_metadata)
    logger.info("Wrote graph metadata to %s", args.output_metadata)

    if graph.vcount() > 0:
        with args.output_graphml.open("r", encoding="utf-8") as handle:
            graphml_header = handle.readline().strip()
        logger.info("GraphML header: %s", graphml_header)

    logger.info("Phase 4 execution completed successfully")


if __name__ == "__main__":
    main()
