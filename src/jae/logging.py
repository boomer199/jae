"""Structlog setup — pretty console logs in dev (TTY), JSON logs in prod/CI."""

import logging
import sys

import structlog


def configure_logging(level: str) -> None:
    """Pretty console logs on a TTY (dev), JSON otherwise (prod/CI)."""
    logging.basicConfig(stream=sys.stdout, level=level.upper(), format="%(message)s")
    renderer: structlog.typing.Processor = (
        structlog.dev.ConsoleRenderer()
        if sys.stdout.isatty()
        else structlog.processors.JSONRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelNamesMapping()[level.upper()]
        ),
        cache_logger_on_first_use=True,
    )
