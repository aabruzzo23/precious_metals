# ---------------------------------------------------------
"""
Database table lifecycle helpers.

These are generic utilities for checking/creating/truncating tables.
"""
# ---------------------------------------------------------

from sqlalchemy import inspect, text


def table_exists(engine, table_name: str, schema_name: str | None = None) -> bool:
    """
    Return True if the table exists.
    """
    return inspect(engine).has_table(table_name, schema=schema_name)


def create_schema_if_not_exists(engine, schema_name: str) -> None:
    """
    Create a database schema if it does not already exist.

    Note:
    This example assumes a database that supports CREATE SCHEMA IF NOT EXISTS
    (such as PostgreSQL). Adjust if using another database type.
    """
    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"'))


def truncate_table(engine, table_name: str, schema_name: str | None = None) -> None:
    """
    Remove all rows from a table while preserving structure.
    """
    full_name = f'"{schema_name}"."{table_name}"' if schema_name else f'"{table_name}"'
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {full_name}"))


def drop_table(engine, table_name: str, schema_name: str | None = None) -> None:
    """
    Drop a table if it exists.
    """
    full_name = f'"{schema_name}"."{table_name}"' if schema_name else f'"{table_name}"'
    with engine.begin() as conn:
        conn.execute(text(f"DROP TABLE IF EXISTS {full_name}"))