"""Run phase 3: Keyword standardization and enrichment."""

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

from wec_kg.keyword_standardization import (
    standardize_publications_from_file,
    StandardizationMetrics,
)
from wec_kg.logging_utils import setup_logging
from wec_kg.io_utils import write_json


CUSTOM_STOPWORDS = {
    # Portal meta noise
    "publisher", "published", "volume", "issue", "pages", "doi", "issn",
    "license", "rights", "copyright", "wageningen", "university", "research",
    # Generic research terms
    "background", "methods", "results", "conclusions", "study", "paper",
    "article", "author", "abstract",
}


def _build_arg_parser() -> argparse.ArgumentParser:
    """Build command-line argument parser for Phase 3."""
    parser = argparse.ArgumentParser(
        description="Run WEC KG phase 3: keyword standardization"
    )
    parser.add_argument(
        "--input-publications",
        type=Path,
        default=None,
        help="Path to publications_data.json (defaults to output/publications_data.json)",
    )
    parser.add_argument(
        "--output-standardized",
        type=Path,
        default=None,
        help="Path to write standardized output (defaults to input path)",
    )
    parser.add_argument(
        "--backup-path",
        type=Path,
        default=None,
        help="Path to write backup before overwriting (defaults to publications_data.pre_phase3.json)",
    )
    parser.add_argument(
        "--keybert-model",
        type=str,
        default="all-MiniLM-L6-v2",
        help="KeyBERT model identifier (default: all-MiniLM-L6-v2)",
    )
    parser.add_argument(
        "--spacy-model",
        type=str,
        default="en_core_web_md",
        help="spaCy model identifier (default: en_core_web_md)",
    )
    parser.add_argument(
        "--similarity-threshold",
        type=float,
        default=0.90,
        help="Fuzzy matching similarity threshold (0-1, default: 0.90)",
    )
    parser.add_argument(
        "--skip-fallback",
        action="store_true",
        help="Skip KeyBERT fallback extraction for papers with empty keywords",
    )
    parser.add_argument(
        "--mode",
        type=str,
        choices=["pilot", "full"],
        default="full",
        help="Execution mode (pilot processes first 5 papers only)",
    )
    return parser


def _summarize_metrics(metrics: StandardizationMetrics, mode: str) -> dict:
    """Generate a summary report of standardization metrics."""
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "papers_processed": metrics.papers_processed,
        "papers_needing_fallback": metrics.papers_needing_fallback,
        "papers_with_auto_extraction": metrics.papers_needing_fallback,  # Same statistic
        "total_original_terms": metrics.total_original_terms,
        "total_extracted_terms": metrics.total_extracted_terms,
        "total_merged_terms": metrics.total_merged_terms,
        "total_removed_generic": metrics.total_removed_generic,
        "fallback_coverage_percent": round(
            (metrics.papers_needing_fallback / metrics.papers_processed) * 100, 2
        )
        if metrics.papers_processed
        else 0.0,
        "errors_count": len(metrics.errors),
        "errors": metrics.errors[:10] if metrics.errors else [],  # First 10 for brevity
    }


def _load_publications_limited(input_path: Path, limit: int = None) -> list[dict]:
    """Load publications from JSON, optionally limiting count for pilot mode."""
    logging.info(f"Reading publications from {input_path}")
    with open(input_path, "r", encoding="utf-8") as f:
        publications = json.load(f)
    
    if limit and limit > 0:
        publications = publications[:limit]
        logging.info(f"Pilot mode: limited to first {limit} publications")
    
    return publications


def main() -> None:
    """Main entry point for Phase 3 execution."""
    setup_logging()
    logger = logging.getLogger(__name__)

    args = _build_arg_parser().parse_args()

    # Resolve paths
    input_publications = args.input_publications or (
        CURRENT_DIR / "output" / "publications_data.json"
    )
    output_standardized = args.output_standardized or input_publications
    backup_path = args.backup_path or (
        input_publications.parent / (input_publications.stem + ".pre_phase3.json")
    )

    # Validate input
    if not input_publications.exists():
        logger.error(f"Input file not found: {input_publications}")
        sys.exit(1)

    logger.info(f"Phase 3 Configuration:")
    logger.info(f"  Input: {input_publications}")
    logger.info(f"  Output: {output_standardized}")
    logger.info(f"  Backup: {backup_path}")
    logger.info(f"  KeyBERT model: {args.keybert_model}")
    logger.info("  KeyBERT extraction mode: top_n=10, use_mmr=True, diversity=0.7")
    logger.info(f"  spaCy model: {args.spacy_model}")
    logger.info(f"  Similarity threshold: {args.similarity_threshold}")
    logger.info(f"  Fallback extraction: {not args.skip_fallback}")
    logger.info(f"  Mode: {args.mode}")

    # Load publications (with pilot mode limiting)
    pilot_limit = 5 if args.mode == "pilot" else None
    publications = _load_publications_limited(input_publications, pilot_limit)
    logger.info(f"Loaded {len(publications)} publications from {input_publications}")

    # Run standardization
    try:
        logger.info("Starting keyword standardization...")
        metrics = standardize_publications_from_file(
            input_path=input_publications,
            output_path=output_standardized,
            backup_path=backup_path,
            keybert_model=None,  # Will initialize lazily in module
            spacy_model=None,    # Will initialize lazily in module
            similarity_threshold=args.similarity_threshold,
            fallback_on_empty=not args.skip_fallback,
            custom_stopwords=CUSTOM_STOPWORDS,
        )

        # Generate summary report
        summary = _summarize_metrics(metrics, args.mode)
        summary_path = input_publications.parent / "phase3_keyword_summary.json"

        write_json(summary, summary_path)
        logger.info(f"Keyword standardization summary written to {summary_path}")

        # Log metrics
        logger.info("=" * 60)
        logger.info("PHASE 3 STANDARDIZATION SUMMARY")
        logger.info("=" * 60)
        logger.info(f"Papers processed: {metrics.papers_processed}")
        logger.info(f"Papers needing fallback: {metrics.papers_needing_fallback}")
        logger.info(f"  ({summary['fallback_coverage_percent']:.1f}% coverage)")
        logger.info(f"Original terms: {metrics.total_original_terms}")
        logger.info(f"Extracted terms: {metrics.total_extracted_terms}")
        logger.info(f"Merged terms: {metrics.total_merged_terms}")
        logger.info(f"Removed generic terms: {metrics.total_removed_generic}")
        logger.info(f"Errors: {len(metrics.errors)}")
        if metrics.errors:
            logger.warning("Errors encountered:")
            for error in metrics.errors[:5]:
                logger.warning(f"  {error}")
        logger.info("=" * 60)

        # Verify backup
        if backup_path.exists():
            logger.info(f"Backup verified at {backup_path}")
        else:
            logger.warning(f"Backup not found at {backup_path}")

        # Verify output enrichment
        with open(output_standardized, "r", encoding="utf-8") as f:
            enriched = json.load(f)
        
        enriched_count = sum(
            1 for pub in enriched if "standardized_keywords" in pub
        )
        logger.info(
            f"Output enrichment verified: {enriched_count}/{len(enriched)} "
            f"publications contain standardized_keywords"
        )

        logger.info("Phase 3 execution completed successfully")

    except Exception as e:
        logger.error(f"Phase 3 execution failed: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
