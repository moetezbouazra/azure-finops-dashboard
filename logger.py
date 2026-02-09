"""
Logging setup using structlog for structured, readable logs.
"""

import logging
import structlog
from config import PipelineConfig


def setup_logging() -> None:
    """Configure structlog with console-friendly output."""
    logging.basicConfig(
        format="%(message)s",
        level=getattr(logging, PipelineConfig.LOG_LEVEL, logging.INFO),
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Get a named logger instance."""
    setup_logging()
    return structlog.get_logger(name)
