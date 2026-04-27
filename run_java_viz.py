"""Open the generated research graph in the Java interactive 3D viewer."""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from collections import defaultdict

CURRENT_DIR = Path(__file__).resolve().parent
SRC_DIR = CURRENT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from wec_kg.logging_utils import setup_logging


def _generate_people_index(publications_data_path: Path, output_dir: Path) -> Path:
    """Build a keyword-to-authors mapping from publications data and save as JSON.
    
    Args:
        publications_data_path: Path to publications_data.json
        output_dir: Directory where people_index.json will be saved
        
    Returns:
        Path to the generated people_index.json file
    """
    logger = logging.getLogger(__name__)
    
    if not publications_data_path.exists():
        logger.warning("publications_data.json not found at %s; skipping people index generation", publications_data_path)
        return None
    
    try:
        with open(publications_data_path, 'r', encoding='utf-8') as f:
            publications = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not load publications_data.json: %s; skipping people index", exc)
        return None
    
    # Build keyword -> Set[authors] mapping
    keyword_to_authors = defaultdict(set)
    
    for pub in publications:
        author = pub.get('author', '')
        standardized_keywords = pub.get('standardized_keywords', [])
        
        if author and standardized_keywords:
            for keyword in standardized_keywords:
                keyword_to_authors[keyword].add(author)
    
    # Convert sets to sorted lists for JSON serialization
    people_index = {
        keyword: sorted(list(authors))
        for keyword, authors in keyword_to_authors.items()
    }
    
    # Write people_index.json
    output_dir.mkdir(parents=True, exist_ok=True)
    people_index_path = output_dir / "people_index.json"
    
    with open(people_index_path, 'w', encoding='utf-8') as f:
        json.dump(people_index, f, indent=2, ensure_ascii=False)
    
    logger.info("Generated people_index.json with %d keywords and %d unique authors", 
                len(people_index), len(set().union(*keyword_to_authors.values())))
    
    return people_index_path


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open research_graph.graphml in the Java interactive 3D viewer"
    )
    parser.add_argument(
        "--graphml",
        type=Path,
        default=CURRENT_DIR / "output" / "research_graph.graphml",
        help="Path to GraphML file (default: output/research_graph.graphml)",
    )
    parser.add_argument(
        "--maven-path",
        type=Path,
        default=None,
        help="Optional explicit path to Maven executable (mvn or mvn.cmd)",
    )
    parser.add_argument(
        "--java-viewer-dir",
        type=Path,
        default=CURRENT_DIR / "java_viewer",
        help="Path to Java viewer project directory (default: java_viewer)",
    )
    parser.add_argument(
        "--java-home",
        type=Path,
        default=None,
        help="Optional explicit JAVA_HOME directory (JDK root)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only print the resolved launch command without opening the Java viewer",
    )
    return parser


def _resolve_maven_executable(explicit_path: Path | None) -> Path:
    if explicit_path is not None:
        resolved = explicit_path.expanduser().resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Maven executable not found: {resolved}")
        if resolved.is_file():
            return resolved

        # Support passing either MAVEN_HOME or a parent extraction folder.
        directory_candidates = [
            resolved / "bin" / "mvn.cmd",
            resolved / "bin" / "mvn",
        ]
        for child in resolved.glob("apache-maven-*/bin"):
            directory_candidates.extend([child / "mvn.cmd", child / "mvn"])

        for candidate in directory_candidates:
            if candidate.exists():
                return candidate.resolve()

        raise FileNotFoundError(
            f"Maven executable not found inside directory: {resolved}"
        )

    from_path = shutil.which("mvn.cmd") or shutil.which("mvn")
    if from_path:
        return Path(from_path).resolve()

    candidates = [
        Path("C:/Program Files/Apache/Maven/bin/mvn.cmd"),
        Path("C:/Program Files/Maven/bin/mvn.cmd"),
        Path("C:/Users/tahit002/Downloads/apache-maven-3.9.15-bin/apache-maven-3.9.15/bin/mvn.cmd"),
    ]

    downloads_root = Path("C:/Users/tahit002/Downloads")
    if downloads_root.exists():
        for candidate in sorted(downloads_root.glob("apache-maven-*/apache-maven-*/bin/mvn.cmd"), reverse=True):
            candidates.append(candidate)
        for candidate in sorted(downloads_root.glob("apache-maven-*/bin/mvn.cmd"), reverse=True):
            candidates.append(candidate)

    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()

    raise FileNotFoundError(
        "Could not find Maven executable. Install Maven or pass --maven-path."
    )


def _build_command(
    maven_exe: Path,
    viewer_dir: Path,
    graphml: Path,
    people_index_path: Path | None = None,
    metadata_path: Path | None = None,
    report_path: Path | None = None,
) -> list[str]:
    output_html = graphml.with_suffix(".html")
    graphml_arg = Path(os.path.relpath(graphml, viewer_dir)).as_posix()
    output_arg = Path(os.path.relpath(output_html, viewer_dir)).as_posix()
    
    args = [graphml_arg, output_arg]
    if people_index_path and people_index_path.exists():
        people_arg = Path(os.path.relpath(people_index_path, viewer_dir)).as_posix()
        args.extend(["--people-index", people_arg])
    if metadata_path and metadata_path.exists():
        metadata_arg = Path(os.path.relpath(metadata_path, viewer_dir)).as_posix()
        args.extend(["--metadata", metadata_arg])
    if report_path and report_path.exists():
        report_arg = Path(os.path.relpath(report_path, viewer_dir)).as_posix()
        args.extend(["--report", report_arg])
    
    return [
        str(maven_exe),
        "-q",
        "-f",
        str(viewer_dir / "pom.xml"),
        "clean",
        "compile",
        "exec:java",
        "-Dexec.mainClass=org.weckg.GraphViewerApp",
        f"-Dexec.args={' '.join(args)}",
    ]


def _build_fallback_hint(graphml: Path) -> str:
    return (
        "Could not resolve Maven executable from PATH/common locations. "
        "Install Maven or launch with: "
        f'python run_java_viz.py --graphml "{graphml}" '
        '--maven-path "C:/Program Files/Apache/Maven/bin/mvn.cmd"'
    )


def _resolve_java_home(explicit_path: Path | None) -> Path:
    def _is_valid_java_home(candidate: Path) -> bool:
        return (candidate / "bin" / "java.exe").exists() or (candidate / "bin" / "java").exists()

    if explicit_path is not None:
        resolved = explicit_path.expanduser().resolve()
        if _is_valid_java_home(resolved):
            return resolved
        raise FileNotFoundError(f"Invalid JAVA_HOME directory: {resolved}")

    env_java_home = os.environ.get("JAVA_HOME")
    if env_java_home:
        candidate = Path(env_java_home).expanduser().resolve()
        if _is_valid_java_home(candidate):
            return candidate

    candidates = [
        Path("C:/Users/tahit002/AppData/Local/Programs/Eclipse Adoptium/jdk-21.0.10.7-hotspot"),
        Path("C:/Program Files/Java/jdk-21"),
        Path("C:/Program Files/Eclipse Adoptium/jdk-21"),
    ]

    # Discover versioned JDK directories under common roots.
    roots = [
        Path("C:/Users/tahit002/AppData/Local/Programs/Eclipse Adoptium"),
        Path("C:/Program Files/Java"),
        Path("C:/Program Files/Eclipse Adoptium"),
    ]
    for root in roots:
        if not root.exists():
            continue
        for child in sorted(root.glob("jdk*"), reverse=True):
            candidates.append(child)

    for candidate in candidates:
        if _is_valid_java_home(candidate):
            return candidate.resolve()

    raise FileNotFoundError(
        "Could not resolve JAVA_HOME. Install JDK 17+ or pass --java-home."
    )


def main() -> None:
    setup_logging()
    logger = logging.getLogger(__name__)
    args = _build_arg_parser().parse_args()

    graphml = args.graphml.expanduser().resolve()
    if not graphml.exists():
        logger.error("GraphML file not found: %s", graphml)
        sys.exit(1)

    output_html = graphml.with_suffix(".html")
    output_dir = graphml.parent

    viewer_dir = args.java_viewer_dir.expanduser().resolve()
    pom_path = viewer_dir / "pom.xml"
    if not pom_path.exists():
        logger.error("Java viewer pom.xml not found: %s", pom_path)
        sys.exit(1)

    # Generate people index from publications data
    publications_data_path = output_dir / "publications_data.json"
    people_index_path = _generate_people_index(publications_data_path, output_dir)
    metadata_path = output_dir / "graph_metadata.json"
    if not metadata_path.exists():
        metadata_path = None
    report_path = output_dir / "report.md"
    if not report_path.exists():
        report_path = None

    if args.dry_run:
        logger.info("GraphML file: %s", graphml)
        logger.info("Java viewer project: %s", viewer_dir)
        if people_index_path:
            logger.info("People index: %s", people_index_path)
        if metadata_path:
            logger.info("Graph metadata: %s", metadata_path)
        if report_path:
            logger.info("Analysis report: %s", report_path)
        try:
            maven_exe = _resolve_maven_executable(args.maven_path)
            java_home = _resolve_java_home(args.java_home)
            command = _build_command(maven_exe, viewer_dir, graphml, people_index_path, metadata_path, report_path)
            logger.info("Resolved JAVA_HOME: %s", java_home)
            logger.info("HTML output: %s", output_html)
            logger.info("Dry run command: %s", command)
        except FileNotFoundError as exc:
            logger.warning("%s", exc)
            logger.warning("%s", _build_fallback_hint(graphml))
        return

    try:
        maven_exe = _resolve_maven_executable(args.maven_path)
        java_home = _resolve_java_home(args.java_home)
    except FileNotFoundError as exc:
        logger.error("%s", exc)
        logger.info(
            "Tip: pass --maven-path and/or --java-home, for example: --maven-path \"C:/Program Files/Apache/Maven/bin/mvn.cmd\" --java-home \"C:/Program Files/Java/jdk-21\""
        )
        sys.exit(1)

    command = _build_command(maven_exe, viewer_dir, graphml, people_index_path, metadata_path, report_path)
    env = os.environ.copy()
    env["JAVA_HOME"] = str(java_home)
    env["Path"] = str(java_home / "bin") + os.pathsep + env.get("Path", "")

    logger.info("Resolved Maven executable: %s", maven_exe)
    logger.info("Resolved JAVA_HOME: %s", java_home)
    logger.info("GraphML file: %s", graphml)
    if people_index_path:
        logger.info("People index: %s", people_index_path)
    if metadata_path:
        logger.info("Graph metadata: %s", metadata_path)
    if report_path:
        logger.info("Analysis report: %s", report_path)
    logger.info("HTML output: %s", output_html)
    logger.info("Launching Java viewer from: %s", viewer_dir)

    subprocess.run(command, cwd=str(viewer_dir), env=env, check=True)

    if output_html.exists():
        opened = webbrowser.open(output_html.resolve().as_uri())
        if opened:
            logger.info("Opened HTML graph in the default browser: %s", output_html)
        else:
            logger.warning("Generated HTML graph but could not open a browser automatically: %s", output_html)
    else:
        logger.warning("Java exporter finished but the HTML output was not found: %s", output_html)

    logger.info("Java exporter completed for graph: %s", graphml)


if __name__ == "__main__":
    main()
