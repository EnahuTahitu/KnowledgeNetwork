"""Logging utilities for the WEC KG pipeline."""

from __future__ import annotations

import logging


def setup_logging() -> None:
    """Configure root logger for consistent console output."""

    root = logging.getLogger()
    root.setLevel(logging.INFO)

    for handler in list(root.handlers):
        root.removeHandler(handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    )
    root.addHandler(stream_handler)
