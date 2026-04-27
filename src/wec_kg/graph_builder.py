"""Graph construction and clustering utilities for Phase 4."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import igraph as ig
import leidenalg as la

from .graph_metadata import ROLE_WEIGHT_MAP


@dataclass(frozen=True)
class GraphBuildSummary:
    """Summary metadata for graph construction runs."""

    publications_processed: int
    publications_with_keywords: int
    unique_keywords: int
    node_count: int
    edge_count: int
    singleton_nodes_pruned: int
    cluster_count: int


def load_publications(input_path: Path) -> list[dict[str, Any]]:
    """Load publication records from JSON."""

    import json

    with Path(input_path).open("r", encoding="utf-8") as handle:
        data = json.load(handle)

    if not isinstance(data, list):
        raise ValueError("publications input must be a JSON list")

    return data


def extract_standardized_keyword_lists(publications: list[dict[str, Any]]) -> list[list[str]]:
    """Return sorted standardized keyword lists from the publications."""

    keyword_lists: list[list[str]] = []
    for publication in publications:
        raw_keywords = publication.get("standardized_keywords", [])
        if not isinstance(raw_keywords, list):
            continue
        cleaned = sorted({str(keyword).strip() for keyword in raw_keywords if str(keyword).strip()})
        if cleaned:
            keyword_lists.append(cleaned)
    return keyword_lists


def _extract_keywords_from_publication(publication: dict[str, Any]) -> list[str]:
    raw_keywords = publication.get("standardized_keywords", [])
    if not isinstance(raw_keywords, list):
        return []

    return sorted({str(keyword).strip() for keyword in raw_keywords if str(keyword).strip()})


def _role_weighted_publication_contribution(publication: dict[str, Any]) -> float:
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


def count_keyword_frequencies(keyword_lists: list[list[str]]) -> Counter[str]:
    """Count corpus-wide keyword frequency."""

    frequency: Counter[str] = Counter()
    for keywords in keyword_lists:
        frequency.update(keywords)
    return frequency


def _iter_keyword_pairs(keywords: list[str]) -> list[tuple[str, str]]:
    """Yield sorted keyword pairs for clique expansion."""

    pairs: list[tuple[str, str]] = []
    ordered = sorted(dict.fromkeys(keywords))
    for index, source in enumerate(ordered):
        for target in ordered[index + 1 :]:
            pairs.append((source, target))
    return pairs


def build_keyword_graph(
    publications: list[dict[str, Any]],
    prune_singletons: bool = False,
    min_frequency: int = 1,
) -> tuple[ig.Graph, GraphBuildSummary]:
    """Build an undirected weighted keyword graph from publication records."""

    keyword_lists = extract_standardized_keyword_lists(publications)
    frequency = count_keyword_frequencies(keyword_lists)

    graph = ig.Graph(directed=False)
    if not frequency:
        summary = GraphBuildSummary(
            publications_processed=len(publications),
            publications_with_keywords=0,
            unique_keywords=0,
            node_count=0,
            edge_count=0,
            singleton_nodes_pruned=0,
            cluster_count=0,
        )
        return graph, summary

    if min_frequency < 1:
        min_frequency = 1

    allowed_keywords = [
        keyword
        for keyword, count in sorted(frequency.items(), key=lambda item: (-item[1], item[0]))
        if count >= min_frequency
    ]
    allowed_set = set(allowed_keywords)
    weighted_frequency: dict[str, float] = defaultdict(float)

    graph.add_vertices(len(allowed_keywords))
    graph.vs["name"] = allowed_keywords
    graph.vs["label"] = allowed_keywords
    graph.vs["raw_size"] = [frequency[keyword] for keyword in allowed_keywords]

    raw_edges: dict[tuple[str, str], int] = defaultdict(int)
    weighted_edges: dict[tuple[str, str], float] = defaultdict(float)
    publications_with_keywords = 0
    for publication in publications:
        keywords = _extract_keywords_from_publication(publication)
        filtered = [keyword for keyword in keywords if keyword in allowed_set]
        if len(filtered) < 2:
            if filtered:
                publications_with_keywords += 1
                contribution = _role_weighted_publication_contribution(publication)
                for keyword in filtered:
                    weighted_frequency[keyword] += contribution
            continue

        publications_with_keywords += 1
        contribution = _role_weighted_publication_contribution(publication)
        for keyword in filtered:
            weighted_frequency[keyword] += contribution
        for source, target in _iter_keyword_pairs(filtered):
            raw_edges[(source, target)] += 1
            weighted_edges[(source, target)] += contribution

    graph.vs["size"] = [round(float(weighted_frequency.get(keyword, 0.0)), 4) for keyword in allowed_keywords]

    if raw_edges:
        edge_tuples = sorted(raw_edges.keys())
        graph.add_edges(edge_tuples)
        graph.es["raw_weight"] = [raw_edges[edge] for edge in edge_tuples]
        graph.es["weight"] = [round(float(weighted_edges[edge]), 4) for edge in edge_tuples]

    singleton_nodes_pruned = 0
    if prune_singletons:
        to_delete = [vertex.index for vertex in graph.vs if int(vertex["raw_size"]) <= 1]
        singleton_nodes_pruned = len(to_delete)
        if to_delete:
            graph.delete_vertices(to_delete)

    summary = GraphBuildSummary(
        publications_processed=len(publications),
        publications_with_keywords=publications_with_keywords,
        unique_keywords=len(frequency),
        node_count=graph.vcount(),
        edge_count=graph.ecount(),
        singleton_nodes_pruned=singleton_nodes_pruned,
        cluster_count=0,
    )
    return graph, summary


def apply_leiden_clustering(graph: ig.Graph) -> list[int]:
    """Run Leiden clustering and write the cluster assignment to the graph."""

    if graph.vcount() == 0:
        graph.vs["cluster"] = []
        return []

    if graph.ecount() == 0:
        clusters = list(range(graph.vcount()))
        graph.vs["cluster"] = clusters
        return clusters

    partition = la.find_partition(
        graph,
        la.ModularityVertexPartition,
        weights="weight" if "weight" in graph.es.attribute_names() else None,
    )
    clusters = list(partition.membership)
    graph.vs["cluster"] = clusters
    return clusters


def apply_drl_layout(graph: ig.Graph) -> list[tuple[float, float]]:
    """Apply DrL layout and write x/y coordinates to graph vertices."""

    if graph.vcount() == 0:
        graph.vs["x"] = []
        graph.vs["y"] = []
        return []

    layout = graph.layout_drl(weights="weight" if graph.ecount() else None)
    coordinates = [(float(point[0]), float(point[1])) for point in layout]
    graph.vs["x"] = [point[0] for point in coordinates]
    graph.vs["y"] = [point[1] for point in coordinates]
    return coordinates


def build_clustered_keyword_graph(
    publications: list[dict[str, Any]],
    prune_singletons: bool = False,
    min_frequency: int = 1,
) -> tuple[ig.Graph, GraphBuildSummary]:
    """Build the graph and attach Leiden cluster IDs and DrL coordinates."""

    graph, summary = build_keyword_graph(
        publications,
        prune_singletons=prune_singletons,
        min_frequency=min_frequency,
    )
    clusters = apply_leiden_clustering(graph)
    apply_drl_layout(graph)
    summary = GraphBuildSummary(
        publications_processed=summary.publications_processed,
        publications_with_keywords=summary.publications_with_keywords,
        unique_keywords=summary.unique_keywords,
        node_count=graph.vcount(),
        edge_count=graph.ecount(),
        singleton_nodes_pruned=summary.singleton_nodes_pruned,
        cluster_count=len(set(clusters)) if clusters else 0,
    )
    return graph, summary


def write_graphml(graph: ig.Graph, output_path: Path) -> None:
    """Write the graph to GraphML."""

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    graph.write_graphml(str(output_path))
