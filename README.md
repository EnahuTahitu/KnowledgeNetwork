<<<<<<< HEAD
# WEC Research Publication Knowledge Graph

Notebook-first pipeline for building a keyword co-occurrence knowledge graph from WEC publication metadata.

## Current implementation status

- [x] Phase 0: compliance guardrails and crawl policy wiring
- [x] Phase 1: WEC staff discovery + Research@WUR profile resolution
- [x] Phase 2: publication metadata ingestion
- [x] Phase 3: keyword normalization and extraction
- [x] Phase 4: graph build + Leiden + DrL
- [x] Phase 5: analysis and report generation

## Folder layout

- `config/wec_kg.ini`: runtime settings and crawl policy
- `src/wec_kg/`: reusable modules
- `notebooks/`: orchestration notebook(s)
- `output/`: generated JSON/GraphML/report artifacts

## Quick start

1. Create/activate your Python environment.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Review and edit `config/wec_kg.ini` if needed.

	The default config is set for a full WEC pass, including the secretariat, so this run covers the broadest staff scope.
4. Run phase 1 discovery and publication scrape (full WEC coverage):

```bash
python run_phase1.py --config config/wec_kg.ini --mode full --allow-crawl
```

This run processes all discovered WEC staff profiles and all publications found for each resolved profile.
It will take longer than the earlier pilot workflow because it no longer limits staff or publication counts.

5. Check outputs:

- `output/staff_index.json`
- `output/staff_resolution_summary.json`
- `output/publications_data.json`

6. Run phase 3 keyword standardization (enriches all publications with standardized keywords):

```bash
python run_phase3.py --mode full
```

For full execution:

```bash
python run_phase3.py --mode full
```

Options:
- `--input-publications`: Path to publications_data.json (defaults to output/publications_data.json)
- `--output-standardized`: Path for output (defaults to input path)
- `--backup-path`: Path for backup (defaults to publications_data.pre_phase3.json)
- `--similarity-threshold`: Fuzzy matching threshold (default: 0.90)
- `--skip-fallback`: Skip KeyBERT extraction for papers with empty keywords
- `--mode pilot`: Process only first 5 papers (for validation)
- `--mode full`: Process all papers

7. Check Phase 3 outputs:

- `output/publications_data.json`: Updated with `standardized_keywords` field
- `output/publications_data.pre_phase3.json`: Backup of original data
- `output/phase3_keyword_summary.json`: Processing metrics and coverage report

8. Run phase 4 graph construction and clustering on the full publication set:

```bash
python run_phase4.py --input-publications output/publications_data.json
```

For a smaller validation run, add:

```bash
python run_phase4.py --input-publications output/publications_data.json --pilot-limit 5
```

Optional graph controls:
- `--prune-singletons`: remove keywords that appear only once in the corpus
- `--min-frequency`: require a minimum corpus frequency before a keyword enters the graph

9. Check Phase 4 outputs:

- `output/research_graph.graphml`: weighted keyword graph with clusters and coordinates
- `output/phase4_graph_summary.json`: graph build summary and validation counts

10. Run phase 5 network analysis and report generation:

```bash
python run_phase5.py --input-graphml output/research_graph.graphml
```

11. Check Phase 5 outputs:

- `output/report.md`: final analysis report (central topics, pillars, niche topics, knowledge gaps)
- `output/phase5_analysis_summary.json`: machine-readable analysis summary

12. Open the graph in Gephi:

```bash
python run_gephi.py --graphml output/research_graph.graphml
```

If Gephi is not on your PATH, provide the executable directly:

```bash
python run_gephi.py --graphml output/research_graph.graphml --gephi-path "C:/Program Files/Gephi/bin/gephi64.exe"
```

13. Generate and open the Java HTML graph viewer:

```bash
python run_java_viz.py --graphml output/research_graph.graphml
```

This writes `output/research_graph.html` and opens it in your default browser.

If Maven is not on your PATH, provide it explicitly:

```bash
python run_java_viz.py --graphml output/research_graph.graphml --maven-path "C:/Program Files/Apache/Maven/bin/mvn.cmd"
```

If your shell does not have `JAVA_HOME` configured, provide it explicitly:

```bash
python run_java_viz.py --graphml output/research_graph.graphml --java-home "C:/Program Files/Java/jdk-21"
```

## Phase 3 Details

**Keyword Standardization Pipeline:**

1. **Cleaning**: Normalizes author keywords (lowercase, punctuation removal, whitespace normalization)
2. **Fallback Extraction**: Uses KeyBERT on title+abstract when author keywords are empty
3. **Lemmatization**: Standardizes word forms via spaCy (en_core_web_md)
4. **Fuzzy Merging**: Deduplicates similar variants (e.g., "studies" → "study") using RapidFuzz
5. **Generic Filtering**: Removes common research paper boilerplate terms

**Example usage with custom models:**

```bash
python run_phase3.py --keybert-model all-mpnet-base-v2 --spacy-model en_core_web_lg --mode pilot
```

## Phase 4 Details

**Graph Construction Pipeline:**

1. **Node creation**: one node per unique `standardized_keywords` term with a `size` attribute for corpus frequency
2. **Clique expansion**: create weighted keyword co-occurrence edges for every publication
3. **Clustering**: run Leiden modularity clustering and store the cluster ID on each node
4. **Layout**: apply DrL and store `x` / `y` coordinates for GraphML export
5. **Export**: write `output/research_graph.graphml` for Gephi or other network tools

## Phase 5 Details

**Analysis Pipeline:**

1. **Influential Topics**: rank by betweenness centrality and degree centrality
2. **Thematic Pillars**: summarize the 5 largest Leiden clusters using top-frequency keywords
3. **Niche Areas**: identify leaf topics (`degree = 1`) and isolated topics (`degree = 0`)
4. **Knowledge Gaps**: detect major-cluster pairs with no inter-cluster edges and large DrL separation
5. **Deliverable**: generate `output/report.md` and `output/phase5_analysis_summary.json`

## Gephi Visualization

Use `run_gephi.py` to launch Gephi with the pipeline graph output:

1. Generates/uses `output/research_graph.graphml` from Phase 4.
2. Resolves Gephi from PATH or common Windows install paths.
3. Opens Gephi with your GraphML file as startup input.

Use `--dry-run` to check path resolution without launching the app.

## Java Visualization (interactive 3D graph output)

Use `run_java_viz.py` to generate the browser-based 3D graph viewer from the pipeline output:

1. Reads `output/research_graph.graphml` from Phase 4.
2. Runs the in-repo Java exporter in `java_viewer/` through Maven.
3. Writes `output/research_graph.html` and opens a self-contained interactive 3D scene in your default browser.
4. The HTML viewer does not depend on external CDN assets, so it works offline once generated.
5. Use left-drag to rotate, right-drag to pan, and the mouse wheel to zoom.

Prerequisites:

- JDK 17+
- Maven 3.9+

Use `--dry-run` to validate the resolved Maven command before generating the HTML.

## Compliance notes

This pipeline is intentionally metadata-only and includes:

- User-agent identification
- Request retries with backoff
- Domain-specific rate limiting
- Blocking check that `allow_crawl` is set to `true`
- Explicit CLI opt-in for crawl runs with `--allow-crawl`

Before full runs, validate organizational permission for data collection and use.
=======
# KnowledgeNetwork
Repository to create a 3D network analysis visualization of the staff at the Wildlife and Ecology Group at Wageningen University &amp; Research
>>>>>>> c513b6cdd485270a388a5dc7634bc1216fd7c9eb
