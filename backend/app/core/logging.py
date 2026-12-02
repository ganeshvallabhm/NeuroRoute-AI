"""Structured logging configuration for NeuroRoute AI."""

import logging
import sys


def configure_logging(level: str = "INFO") -> None:
    """Configure root application logging with a clean timestamped format."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        stream=sys.stdout,
        force=True,
    )
