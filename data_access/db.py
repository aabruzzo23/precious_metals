# ---------------------------------------------------------
# data_access/db.py
# ---------------------------------------------------------
"""
Purpose:
    Centralized module for creating and managing the SQLAlchemy engine
    used across the application.

Design Overview:
    This module provides a single `get_engine()` function that constructs
    a database connection using SQLAlchemy, backed by the psycopg2 driver.

    The engine is configured using environment-driven settings sourced
    from `settings.py`, ensuring consistency across all application layers.

Why This Structure Exists:

    1. Explicit connect_args (instead of URI-based connection)
       -------------------------------------------------------
       The engine intentionally avoids using a standard SQLAlchemy URI
       (e.g., postgresql+psycopg2://user:password@host:port/db).

       In this application, URI-based connections resulted in PostgreSQL
       authentication failures, despite valid credentials. This was due
       to inconsistencies in how SQLAlchemy parses and passes credentials
       compared to direct psycopg2 connections.

       To resolve this, we use:
           create_engine(..., connect_args={...})

       This ensures credentials are passed directly to psycopg2 in the
       same manner as a verified working connection (psycopg2.connect),
       eliminating parsing edge cases and improving reliability.

    2. Function-based engine creation
       -------------------------------------------------------
       The engine is created inside a function (`get_engine`) instead of
       at module import time.

       Benefits:
           - Avoids early import side effects
           - Allows lazy initialization
           - Improves testability (can mock or override)
           - Prevents unintended connection attempts during app startup

    3. Centralized access point
       -------------------------------------------------------
       All database interactions should retrieve the engine from this
       module. This enforces a single source of truth for database
       connectivity and prevents fragmented or inconsistent connection
       logic across the codebase.

    4. Production-safe defaults
       -------------------------------------------------------
       - pool_pre_ping=True:
           Ensures stale or dropped connections are detected and refreshed
           before use (important for long-running apps like Streamlit)

       - future=True:
           Enables SQLAlchemy 2.x style behavior for forward compatibility

Usage:
    from data_access.db import get_engine

    engine = get_engine()

    with engine.connect() as conn:
        ...

Notes:
    - Do NOT construct database engines elsewhere in the application.
    - Do NOT reintroduce URI-based connection strings without validation.
    - All environment variables should be defined in `.env` and loaded
      via `settings.py`.

"""
# ---------------------------------------------------------

from sqlalchemy import create_engine
from settings import settings


def get_engine():
    engine = create_engine(
        "postgresql+psycopg2://",
        connect_args={
            "host": settings.db_host,
            "port": int(settings.db_port),
            "dbname": settings.db_name,
            "user": settings.db_user,
            "password": settings.db_password,
        },
        pool_pre_ping=True,
        future=True,
    )

    return engine