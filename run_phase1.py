"""Run phase 1: WEC staff discovery and profile resolution."""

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

from wec_kg.discovery import parse_wec_people_page, resolve_staff_profiles, staff_records_to_json
from wec_kg.http_client import HttpClient
from wec_kg.io_utils import write_json
from wec_kg.logging_utils import setup_logging
from wec_kg.publication import publications_to_json, scrape_publications_for_staff
from wec_kg.settings import AppConfig, load_config, validate_compliance


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run WEC KG phase 1 discovery")
    parser.add_argument("--config", type=Path, required=True, help="Path to INI config file")
    parser.add_argument(
        "--mode",
        type=str,
        choices=["pilot", "full"],
        default=None,
        help="Override run mode from config",
    )
    parser.add_argument(
        "--allow-crawl",
        action="store_true",
        help="Explicitly enable crawling for this run",
    )
    parser.add_argument(
        "--staff-limit",
        type=int,
        default=None,
        help="Limit the number of staff profiles processed",
    )
    parser.add_argument(
        "--publication-limit",
        type=int,
        default=None,
        help="Limit the number of publications per staff profile",
    )
    return parser


def _summarize(records: list[dict[str, str | None]], mode: str) -> dict:
    total = len(records)
    resolved = sum(1 for item in records if item["status"] == "resolved")
    unresolved = sum(1 for item in records if item["status"] == "unresolved")
    errors = sum(1 for item in records if item["status"] == "error")

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "total_records": total,
        "resolved": resolved,
        "unresolved": unresolved,
        "errors": errors,
        "resolution_rate": round((resolved / total) * 100, 2) if total else 0.0,
    }


def _apply_mode(
    config: AppConfig,
    people: list[dict[str, str]],
    staff_limit: int | None = None,
) -> list[dict[str, str]]:
    if staff_limit is not None:
        return people[:staff_limit]
    if config.mode != "pilot":
        return people
    return people[:5]


def main() -> None:
    setup_logging()

    args = _build_arg_parser().parse_args()
    config = load_config(args.config)

    if args.mode:
        config = AppConfig(
            project_name=config.project_name,
            mode=args.mode,
            output_dir=config.output_dir,
            compliance=config.compliance,
            crawl=config.crawl,
            sources=config.sources,
            scope=config.scope,
        )

    if args.allow_crawl:
        config = AppConfig(
            project_name=config.project_name,
            mode=config.mode,
            output_dir=config.output_dir,
            compliance=type(config.compliance)(
                allow_crawl=True,
                metadata_only=config.compliance.metadata_only,
                respect_robots=config.compliance.respect_robots,
            ),
            crawl=config.crawl,
            sources=config.sources,
            scope=config.scope,
        )

    validate_compliance(config)

    client = HttpClient(config.crawl)

    logging.info("Fetching WEC people page: %s", config.sources.wec_people_url)
    people_response = client.get(config.sources.wec_people_url)
    staff_entries = parse_wec_people_page(people_response.text)

    scoped_entries = _apply_mode(config, staff_entries, args.staff_limit)
    logging.info("Discovered %s staff entries (mode=%s)", len(scoped_entries), config.mode)

    records = resolve_staff_profiles(client, config, scoped_entries)
    records_json = staff_records_to_json(records)

    summary = _summarize(records_json, config.mode)

    staff_index_path = config.output_dir / "staff_index.json"
    summary_path = config.output_dir / "staff_resolution_summary.json"
    publications_path = config.output_dir / "publications_data.json"

    write_json(records_json, staff_index_path)
    write_json(summary, summary_path)

    publication_records = []
    group_member_names = {
        record.staff_name
        for record in records
        if record.status == "resolved" and record.research_profile_url
    }

    for record in records:
        if record.status != "resolved" or not record.research_profile_url:
            continue
        publication_records.extend(
            scrape_publications_for_staff(
                client,
                record.staff_name,
                record.research_profile_url,
                max_publications=args.publication_limit,
                group_member_names=group_member_names,
            )
        )

    write_json(publications_to_json(publication_records), publications_path)

    logging.info("Wrote staff index: %s", staff_index_path)
    logging.info("Wrote resolution summary: %s", summary_path)
    logging.info("Wrote publication data: %s (%s records)", publications_path, len(publication_records))
    logging.info("Summary: %s", summary)


if __name__ == "__main__":
    main()
