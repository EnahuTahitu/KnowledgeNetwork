"""Open the generated research graph in Gephi."""

from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
from pathlib import Path

CURRENT_DIR = Path(__file__).resolve().parent
SRC_DIR = CURRENT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from wec_kg.logging_utils import setup_logging


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open research_graph.graphml in Gephi"
    )
    parser.add_argument(
        "--graphml",
        type=Path,
        default=CURRENT_DIR / "output" / "research_graph.graphml",
        help="Path to GraphML file (default: output/research_graph.graphml)",
    )
    parser.add_argument(
        "--gephi-path",
        type=Path,
        default=None,
        help="Optional explicit path to gephi executable (gephi64.exe/gephi.exe)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only print the resolved launch command without opening Gephi",
    )
    return parser


def _resolve_gephi_executable(explicit_path: Path | None) -> Path:
    if explicit_path is not None:
        resolved = explicit_path.expanduser().resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Gephi executable not found: {resolved}")
        return resolved

    from_path = shutil.which("gephi64.exe") or shutil.which("gephi.exe")
    if from_path:
        return Path(from_path).resolve()

    candidates = [
        Path("C:/Program Files/Gephi/bin/gephi64.exe"),
        Path("C:/Program Files/Gephi/bin/gephi.exe"),
        Path("C:/Program Files (x86)/Gephi/bin/gephi64.exe"),
        Path("C:/Program Files (x86)/Gephi/bin/gephi.exe"),
    ]

    # Handle versioned installs like C:/Program Files/Gephi-0.10.1/bin/gephi64.exe
    versioned_roots = [Path("C:/Program Files"), Path("C:/Program Files (x86)")]
    for root in versioned_roots:
        if not root.exists():
            continue
        for child in root.glob("Gephi-*/bin"):
            candidates.extend([child / "gephi64.exe", child / "gephi.exe"])

    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()

    raise FileNotFoundError(
        "Could not find Gephi executable. Install Gephi or pass --gephi-path."
    )


def _build_fallback_hint(graphml: Path) -> str:
    return (
        "Could not resolve Gephi executable from PATH/common locations. "
        "Install Gephi or launch with: "
        f'python run_gephi.py --graphml "{graphml}" '
        '--gephi-path "C:/Program Files/Gephi/bin/gephi64.exe"'
    )


def main() -> None:
    setup_logging()
    logger = logging.getLogger(__name__)
    args = _build_arg_parser().parse_args()

    graphml = args.graphml.expanduser().resolve()
    if not graphml.exists():
        logger.error("GraphML file not found: %s", graphml)
        sys.exit(1)

    if args.dry_run:
        logger.info("GraphML file: %s", graphml)
        try:
            gephi_exe = _resolve_gephi_executable(args.gephi_path)
            command = [str(gephi_exe), str(graphml)]
            logger.info("Dry run command: %s", command)
        except FileNotFoundError:
            logger.warning("%s", _build_fallback_hint(graphml))
        return

    try:
        gephi_exe = _resolve_gephi_executable(args.gephi_path)
    except FileNotFoundError as exc:
        logger.error("%s", exc)
        logger.info(
            "Tip: pass --gephi-path, for example: --gephi-path \"C:/Program Files/Gephi/bin/gephi64.exe\""
        )
        sys.exit(1)

    command = [str(gephi_exe), str(graphml)]
    logger.info("Resolved Gephi executable: %s", gephi_exe)
    logger.info("GraphML file: %s", graphml)

    subprocess.Popen(command)
    logger.info("Launched Gephi with graph: %s", graphml)


if __name__ == "__main__":
    main()
