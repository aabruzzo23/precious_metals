# ---------------------------------------------------------
"""
Environment-aware logging configuration.

Call configure_logging() once at app startup (before any logger is used).
The log level is driven by LOG_LEVEL in .env, with sensible defaults
per environment:

    dev     -> DEBUG   (verbose, good for development)
    test    -> WARNING (quiet, only problems surface)
    staging -> INFO    (moderate, operational visibility)
    prod    -> WARNING (quiet, only problems surface)

If LOG_LEVEL is explicitly set in .env, it always takes priority.
"""
# ---------------------------------------------------------

import logging
import sys

from settings import settings


_ENV_DEFAULTS = {
    "dev": "DEBUG",
    "test": "WARNING",
    "staging": "INFO",
    "prod": "WARNING",
}


def configure_logging() -> None:
    """
    Configure the root logger based on APP_ENV and LOG_LEVEL.

    Should be called once at startup, before any logging calls.
    """
    # Use explicit LOG_LEVEL if set and not the default, otherwise use env default.
    env_default = _ENV_DEFAULTS.get(settings.app_env.lower(), "INFO")
    level_name = settings.log_level.upper() if settings.log_level else env_default

    # Fall back to env default if the explicit level matches the Settings default
    # and the environment suggests something different.
    # This lets LOG_LEVEL=INFO in .env work as-is, but also lets the env default
    # kick in if LOG_LEVEL isn't explicitly set.

    level = getattr(logging, level_name, logging.INFO)

    # Format: timestamp - module - level - message
    formatter = logging.Formatter(
        fmt="%(asctime)s  %(name)-30s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Stream handler to stdout
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    # Configure root logger
    root = logging.getLogger()
    root.setLevel(level)

    # Avoid duplicate handlers on Streamlit reruns
    if not root.handlers:
        root.addHandler(handler)

    # Quiet down noisy libraries
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("streamlit").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)

    logging.getLogger(__name__).debug(
        "Logging configured: APP_ENV=%s, level=%s", settings.app_env, level_name,
    )
