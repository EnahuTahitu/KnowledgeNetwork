"""Metadata aggregation helpers for temporal graph enrichments."""

from __future__ import annotations

from collections import Counter
from typing import Any

ROLE_WEIGHT_MAP: dict[str, float] = {
    "first": 1.5,
    "middle": 1.0,
    "last": 1.3,
}


def _clean_keyword_list(publication: dict[str, Any]) -> list[str]:
    raw_keywords = publication.get("standardized_keywords", [])
    if not isinstance(raw_keywords, list):
        return []

    keywords = sorted({str(keyword).strip() for keyword in raw_keywords if str(keyword).strip()})
    return keywords


def _publication_year(publication: dict[str, Any]) -> int | None:
    raw_year = publication.get("publication_year")
    if isinstance(raw_year, int) and 1900 <= raw_year <= 2100:
        return raw_year
    if isinstance(raw_year, str) and raw_year.isdigit():
        year = int(raw_year)
        if 1900 <= year <= 2100:
            return year
    return None


def _publication_sources(publication: dict[str, Any]) -> list[str]:
    sources: list[str] = []
    seen: set[str] = set()

    for value in publication.get("source_urls", []):
        if not isinstance(value, str):
            continue
        cleaned = value.strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        sources.append(cleaned)

    publication_url = publication.get("publication_url")
    if isinstance(publication_url, str):
        cleaned_publication_url = publication_url.strip()
        if cleaned_publication_url and cleaned_publication_url not in seen:
            sources.append(cleaned_publication_url)

    return sources


def _role_weighted_contribution(publication: dict[str, Any]) -> float:
    positions = publication.get("group_author_positions", [])
    if not isinstance(positions, list) or not positions:
        return 1.0

    contribution = 0.0
    for item in positions:
        if not isinstance(item, dict):
            continue
        role = str(item.get("position", "middle")).strip().lower()
        contribution += ROLE_WEIGHT_MAP.get(role, ROLE_WEIGHT_MAP["middle"])

    return contribution if contribution > 0 else 1.0


def _edge_key(source: str, target: str) -> tuple[str, str]:
    if source <= target:
        return source, target
    return target, source


def aggregate_publication_metadata(publications: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate node/edge/source/year metadata from publication records."""

    node_metadata: dict[str, dict[str, Any]] = {}
    edge_metadata: dict[str, dict[str, Any]] = {}

    yearly_counts: Counter[int] = Counter()
    years_seen: set[int] = set()

    for publication in publications:
        keywords = _clean_keyword_list(publication)
        if not keywords:
            continue

        publication_year = _publication_year(publication)
        if publication_year is not None:
            yearly_counts[publication_year] += 1
            years_seen.add(publication_year)

        sources = _publication_sources(publication)
        weighted_contribution = _role_weighted_contribution(publication)

        for keyword in keywords:
            if keyword not in node_metadata:
                node_metadata[keyword] = {
                    "publication_count": 0,
                    "role_weighted_score": 0.0,
                    "first_year": None,
                    "last_year": None,
                    "years": [],
                    "sources": [],
                }

            entry = node_metadata[keyword]
            entry["publication_count"] += 1
            entry["role_weighted_score"] += weighted_contribution

            if publication_year is not None:
                if entry["first_year"] is None or publication_year < entry["first_year"]:
                    entry["first_year"] = publication_year
                if entry["last_year"] is None or publication_year > entry["last_year"]:
                    entry["last_year"] = publication_year
                if publication_year not in entry["years"]:
                    entry["years"].append(publication_year)

            for source in sources:
                if source not in entry["sources"]:
                    entry["sources"].append(source)

        for index, source_keyword in enumerate(keywords):
            for target_keyword in keywords[index + 1 :]:
                source, target = _edge_key(source_keyword, target_keyword)
                edge_id = f"{source}|||{target}"
                if edge_id not in edge_metadata:
                    edge_metadata[edge_id] = {
                        "source": source,
                        "target": target,
                        "cooccurrence_count": 0,
                        "role_weighted_score": 0.0,
                        "first_year_cooccurrence": None,
                        "last_year_cooccurrence": None,
                        "years": [],
                        "sources": [],
                    }

                edge_entry = edge_metadata[edge_id]
                edge_entry["cooccurrence_count"] += 1
                edge_entry["role_weighted_score"] += weighted_contribution

                if publication_year is not None:
                    if (
                        edge_entry["first_year_cooccurrence"] is None
                        or publication_year < edge_entry["first_year_cooccurrence"]
                    ):
                        edge_entry["first_year_cooccurrence"] = publication_year
                    if (
                        edge_entry["last_year_cooccurrence"] is None
                        or publication_year > edge_entry["last_year_cooccurrence"]
                    ):
                        edge_entry["last_year_cooccurrence"] = publication_year
                    if publication_year not in edge_entry["years"]:
                        edge_entry["years"].append(publication_year)

                for source_url in sources:
                    if source_url not in edge_entry["sources"]:
                        edge_entry["sources"].append(source_url)

    for entry in node_metadata.values():
        entry["years"].sort()
        entry["sources"].sort()
        entry["role_weighted_score"] = round(float(entry["role_weighted_score"]), 4)

    for entry in edge_metadata.values():
        entry["years"].sort()
        entry["sources"].sort()
        entry["role_weighted_score"] = round(float(entry["role_weighted_score"]), 4)

    year_range: list[int] = []
    if years_seen:
        year_range = [min(years_seen), max(years_seen)]

    trend_data = [
        {
            "year": year,
            "publication_count": yearly_counts[year],
        }
        for year in sorted(yearly_counts)
    ]

    return {
        "node_metadata": node_metadata,
        "edge_metadata": edge_metadata,
        "year_range": year_range,
        "trend_data": trend_data,
    }
