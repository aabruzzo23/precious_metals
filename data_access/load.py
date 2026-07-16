# PREVIOUS STRUCTURE

# from data_access.db import engine


# def load_to_postgres(df, table_name):
#     """
#     Load a pandas DataFrame into PostgreSQL.

#     Assumption:
#         The table already exists or has been prepared by table_manager.py.

#     Parameters:
#         df: transformed pandas DataFrame
#         table_name: name of the destination table
#     """
#     df.to_sql(
#         name=table_name,     # Destination PostgreSQL table name
#         con=engine,          # Shared SQLAlchemy engine
#         if_exists="append",  # Always append because table prep was handled earlier
#         index=False,         # Do not write the pandas index as a DB column
#     )

# ---------------------------------------------------------

"""
Low-level DataFrame loading helpers.

These functions handle mechanical writing to the database.
Business decisions such as load mode selection should be decided higher up
in the service layer.
"""
# ---------------------------------------------------------


import pandas as pd


def write_dataframe(
    df: pd.DataFrame,
    engine,
    table_name: str,
    schema_name: str | None = None,
    if_exists: str = "append",
) -> None:
    """
    Write a DataFrame to the database.

    Parameters:
    - df: the pandas DataFrame to write
    - engine: SQLAlchemy engine
    - table_name: destination table name
    - schema_name: optional database schema
    - if_exists:
        'fail'    -> raise error if table exists
        'replace' -> drop and recreate table
        'append'  -> append rows

    Modify this function if you later want:
    - chunked inserts
    - dtype mapping
    - transactional behavior
    - bulk loading optimizations
    """
    df.to_sql(
        name=table_name,
        con=engine,
        schema=schema_name,
        if_exists=if_exists,
        index=False,
    )