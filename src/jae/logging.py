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
        # False: configure_logging() runs once per create_app() call (e.g. once per test),
        # and a cached bound logger from an earlier app would keep stale processors
        # (breaking structlog.testing.capture_logs in later tests).
        cache_logger_on_first_use=False,
    )
