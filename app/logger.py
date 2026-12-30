"""
Logger configurations, this uses loguru to handle logs.
This file now initializes optional Sentry integration and emits structured JSON logs
when running outside the development environment so logs are easier to ingest by
log aggregators.
Reference: https://github.com/Delgan/loguru
"""

import os
import sys
import logging
from loguru import logger as log
import uvicorn.logging

# Import configuration (contains sentry toggles)
from app.config import get_config

try:
    import sentry_sdk as _sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
except ImportError:
    _sentry_sdk = None

config = get_config()

# Initialize Sentry if enabled
if (
    getattr(config, "sentry_enabled", False)
    and getattr(config, "sentry_dsn", "")
    and _sentry_sdk
):
    sentry_logging = LoggingIntegration(level=logging.INFO, event_level=logging.ERROR)
    _sentry_sdk.init(
        dsn=config.sentry_dsn,
        integrations=[sentry_logging],
        traces_sample_rate=getattr(config, "sentry_traces_sample_rate", 0.0),
        debug=getattr(config, "sentry_debug_enabled", False),
    )


logging.root.setLevel(logging.INFO)
console_formatter = uvicorn.logging.ColourizedFormatter(
    "{levelprefix:<8} {name}: {message}", style="{", use_colors=True
)
root = logging.getLogger()
for handler in root.handlers:
    handler.setFormatter(console_formatter)


def configure_log_sink(log_type: str):
    """
    Configures log sink based on the log type and the environment
    Returns either a file path (development) or stdout (production/containerized)
    """
    return (
        f"logs/{log_type}.log"
        if os.environ.get("ENV", "development") == "development"
        else sys.stdout
    )


def backtrace() -> bool:
    """Configures backtrace based on the env"""
    return os.environ.get("ENV", "development") == "development"


is_dev = os.environ.get("ENV", "development") == "development"


if is_dev:
    # Development: human-readable output per level into logs/<level>.log, plus loguru's
    # default stderr handler for the console.
    for level, lvl_name in [
        ("INFO", "info"),
        ("ERROR", "error"),
        ("DEBUG", "debug"),
        ("WARNING", "warn"),
        ("CRITICAL", "critical"),
        ("TRACE", "trace"),
    ]:
        log.add(
            sink=configure_log_sink(lvl_name),
            backtrace=backtrace(),
            colorize=True,
            format="<green>{time}</green> <level>{message}</level>",
            enqueue=True,
            level=level,
        )
else:
    # Outside development: exactly one JSON record per log call on stdout, so logs can be
    # ingested by aggregators. loguru's `serialize=True` produces the JSON itself.
    log.remove()
    log.add(
        sink=sys.stdout,
        backtrace=False,
        colorize=False,
        enqueue=True,
        level="INFO",
        serialize=True,
    )

# Provide a convenience wrapper to log structured events with extra context
def bind_request_context(**kwargs):
    """Bind contextual fields (request_id, user, etc.) to future log calls."""
    return log.bind(**kwargs)
