"""Phase 5 analysis utilities for centrality and knowledge-gap reporting."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import sqrt
from pathlib import Path
from typing import Any

import igraph as ig


@dataclass(frozen=True)
class ClusterSummary:
    """Summary view of one Leiden cluster."""

    cluster_id: int
    node_count: int
    top_keywords: list[str]


def load_graphml(path: Path) -> ig.Graph:
    """Load a GraphML file as an igraph graph."""

    return ig.Graph.Read_GraphML(str(path))


def _vertex_name(graph: ig.Graph, index: int) -> str:
    name = graph.vs[index]["name"] if "name" in graph.vs.attribute_names() else None
    if name:
        return str(name)
    return f"node_{index}"


def compute_central_topics(graph: ig.Graph, top_n: int = 10) -> list[dict[str, Any]]:
    """Compute top central topics using betweenness and degree centrality."""

    if graph.vcount() == 0:
        return []

    weights = "weight" if "weight" in graph.es.attribute_names() and graph.ecount() > 0 else None
    betweenness = graph.betweenness(weights=weights)
    degree = graph.degree()

    denominator = max(graph.vcount() - 1, 1)
    degree_centrality = [value / denominator for value in degree]

    rows: list[dict[str, Any]] = []
    for index in range(graph.vcount()):
        rows.append(
            {
                "keyword": _vertex_name(graph, index),
                "betweenness": float(betweenness[index]),
                "degree": int(degree[index]),
                "degree_centrality": float(degree_centrality[index]),
                "size": int(graph.vs[index]["size"]) if "size" in graph.vs.attribute_names() else 0,
            }
        )

    rows.sort(
        key=lambda item: (
            -item["betweenness"],
            -item["degree_centrality"],
            -item["size"],
            item["keyword"],
        )
    )
    return rows[:top_n]


def summarize_thematic_pillars(
    graph: ig.Graph,
    max_clusters: int = 5,
    top_keywords_per_cluster: int = 5,
) -> list[ClusterSummary]:
    """Summarize the largest clusters and label with top-frequency keywords."""

    if graph.vcount() == 0:
        return []

    if "cluster" not in graph.vs.attribute_names():
        cluster_ids = [0 for _ in range(graph.vcount())]
    else:
        cluster_ids = [int(value) for value in graph.vs["cluster"]]

    bucket: dict[int, list[int]] = {}
    for index, cluster_id in enumerate(cluster_ids):
        bucket.setdefault(cluster_id, []).append(index)

    cluster_order = sorted(bucket.keys(), key=lambda cid: (-len(bucket[cid]), cid))[:max_clusters]
    summaries: list[ClusterSummary] = []

    for cluster_id in cluster_order:
        vertex_ids = bucket[cluster_id]
        keywords = []
        for vid in vertex_ids:
            keyword = _vertex_name(graph, vid)
            size = int(graph.vs[vid]["size"]) if "size" in graph.vs.attribute_names() else 0
            keywords.append((keyword, size))

        keywords.sort(key=lambda pair: (-pair[1], pair[0]))
        summaries.append(
            ClusterSummary(
                cluster_id=cluster_id,
                node_count=len(vertex_ids),
                top_keywords=[keyword for keyword, _ in keywords[:top_keywords_per_cluster]],
            )
        )

    return summaries


def identify_niche_topics(graph: ig.Graph) -> dict[str, list[str]]:
    """Identify niche leaf topics and fully isolated topics."""

    if graph.vcount() == 0:
        return {"leaf_topics": [], "isolated_topics": []}

    degrees = graph.degree()
    leaf_topics = sorted(
        [_vertex_name(graph, index) for index, degree in enumerate(degrees) if degree == 1]
    )
    isolated_topics = sorted(
        [_vertex_name(graph, index) for index, degree in enumerate(degrees) if degree == 0]
    )
    return {"leaf_topics": leaf_topics, "isolated_topics": isolated_topics}


def identify_cluster_gaps(
    graph: ig.Graph,
    max_clusters: int = 5,
    max_pairs: int = 5,
) -> list[dict[str, Any]]:
    """Find major cluster pairs without inter-cluster edges using DrL coordinates."""

    if graph.vcount() == 0 or "cluster" not in graph.vs.attribute_names():
        return []
    if "x" not in graph.vs.attribute_names() or "y" not in graph.vs.attribute_names():
        return []

    cluster_ids = [int(value) for value in graph.vs["cluster"]]
    cluster_vertices: dict[int, list[int]] = {}
    for index, cluster_id in enumerate(cluster_ids):
        cluster_vertices.setdefault(cluster_id, []).append(index)

    major_clusters = sorted(cluster_vertices.keys(), key=lambda cid: (-len(cluster_vertices[cid]), cid))[:max_clusters]
    if len(major_clusters) < 2:
        return []

    centroids: dict[int, tuple[float, float]] = {}
    for cluster_id in major_clusters:
        xs = [float(graph.vs[index]["x"]) for index in cluster_vertices[cluster_id]]
        ys = [float(graph.vs[index]["y"]) for index in cluster_vertices[cluster_id]]
        centroids[cluster_id] = (sum(xs) / len(xs), sum(ys) / len(ys))

    cross_weights: dict[tuple[int, int], float] = {}
    for edge in graph.es:
        source = edge.source
        target = edge.target
        c1 = cluster_ids[source]
        c2 = cluster_ids[target]
        if c1 == c2:
            continue
        pair = (c1, c2) if c1 < c2 else (c2, c1)
        cross_weights[pair] = cross_weights.get(pair, 0.0) + float(edge["weight"] if "weight" in edge.attribute_names() else 1.0)

    gaps: list[dict[str, Any]] = []
    for c1, c2 in combinations(sorted(major_clusters), 2):
        pair = (c1, c2) if c1 < c2 else (c2, c1)
        if cross_weights.get(pair, 0.0) > 0.0:
            continue
        x1, y1 = centroids[c1]
        x2, y2 = centroids[c2]
        distance = sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)
        gaps.append(
            {
                "cluster_a": c1,
                "cluster_b": c2,
                "distance": float(distance),
            }
        )

    gaps.sort(key=lambda row: (-row["distance"], row["cluster_a"], row["cluster_b"]))
    return gaps[:max_pairs]


def build_analysis_payload(graph: ig.Graph) -> dict[str, Any]:
    """Compute all Phase 5 analysis outputs in one payload."""

    central_topics = compute_central_topics(graph, top_n=10)
    pillars = summarize_thematic_pillars(graph, max_clusters=5, top_keywords_per_cluster=5)
    niche = identify_niche_topics(graph)
    gaps = identify_cluster_gaps(graph, max_clusters=5, max_pairs=5)

    return {
        "graph": {
            "node_count": graph.vcount(),
            "edge_count": graph.ecount(),
        },
        "top_central_topics": central_topics,
        "research_pillars": [
            {
                "cluster_id": item.cluster_id,
                "node_count": item.node_count,
                "top_keywords": item.top_keywords,
            }
            for item in pillars
        ],
        "niche_topics": niche,
        "knowledge_gaps": gaps,
    }


def render_report_markdown(payload: dict[str, Any]) -> str:
    """Render analysis results to report markdown."""

    lines: list[str] = []
    lines.append("# WEC KG Phase 5 Report")
    lines.append("")
    lines.append(
        f"Graph size: {payload['graph']['node_count']} nodes, {payload['graph']['edge_count']} edges"
    )
    lines.append("")

    lines.append("## Top 10 Central Topics")
    central = payload["top_central_topics"]
    if not central:
        lines.append("No central topics available (graph is empty).")
    else:
        lines.append("| Rank | Topic | Betweenness | Degree | Degree Centrality |")
        lines.append("|---:|---|---:|---:|---:|")
        for rank, row in enumerate(central, start=1):
            lines.append(
                f"| {rank} | {row['keyword']} | {row['betweenness']:.4f} | {row['degree']} | {row['degree_centrality']:.4f} |"
            )
    lines.append("")

    lines.append("## Five Largest Research Pillars (Clusters)")
    pillars = payload["research_pillars"]
    if not pillars:
        lines.append("No cluster pillars available.")
    else:
        for pillar in pillars:
            labels = ", ".join(pillar["top_keywords"]) if pillar["top_keywords"] else "(no keywords)"
            lines.append(
                f"- Cluster {pillar['cluster_id']} ({pillar['node_count']} topics): {labels}"
            )
    lines.append("")

    lines.append("## Isolated or Niche Research Topics")
    niche = payload["niche_topics"]
    leaf = niche["leaf_topics"]
    isolated = niche["isolated_topics"]
    if not leaf and not isolated:
        lines.append("No niche topics identified.")
    else:
        lines.append(f"- Leaf topics (degree = 1): {', '.join(leaf) if leaf else 'none'}")
        lines.append(f"- Isolated topics (degree = 0): {', '.join(isolated) if isolated else 'none'}")
    lines.append("")

    lines.append("## Knowledge Gaps (White Space Between Major Clusters)")
    gaps = payload["knowledge_gaps"]
    if not gaps:
        lines.append("No high-confidence cluster gaps identified.")
    else:
        for gap in gaps:
            lines.append(
                f"- Cluster {gap['cluster_a']} vs Cluster {gap['cluster_b']} (DrL distance: {gap['distance']:.4f})"
            )

    lines.append("")
    return "\n".join(lines)


def write_report(path: Path, report_markdown: str) -> None:
    """Write report markdown to disk."""

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report_markdown, encoding="utf-8")
