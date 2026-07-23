# Annotated Source Trace — `data_access/load.py`

> Symbol-by-symbol trace of the low-level write helper. Same format as the other
> `TRACE_*.md` files. Low-altitude companion to `DEVELOPER.md` §2 (architecture).

## Overview

`data_access/load.py` is the **mechanical write to the database** — one function,
`write_dataframe()`, a thin wrapper over pandas' `to_sql`. Its entire job is to put a
DataFrame into a table. It makes **no decisions**: which load mode, when to stamp
timestamps, whether the schema exists — all of that is decided one layer up, in
`DataRegistry`. This file just executes.

That deliberate thinness is the point: it's the narrowest possible I/O primitive, so
the policy (in the service layer) and the mechanism (here) stay separated.

---

# Section 1 — The commented-out predecessor (lines 1–22)

```python
# from data_access.db import engine
# def load_to_postgres(df, table_name):
#     df.to_sql(name=table_name, con=engine, if_exists="append", index=False)
```

- **What:** the previous design, left in as a comment.
- **Why worth noting:** it imported a **module-level `engine`** (an import-time
  connection) and hard-coded `if_exists="append"`. The current design fixes both — the
  engine is **passed in** (lazy, from `get_engine()`), and `if_exists` is a **parameter**.
  This is the historical record of the "function-based engine" decision documented in
  the `db.py` trace.

---

# Section 2 — Module docstring & import (lines 26–36)

```python
"""
Low-level DataFrame loading helpers.
Business decisions such as load mode selection should be decided higher up
in the service layer.
"""
import pandas as pd
```

- States the contract explicitly: **mechanics here, policy in the service layer.**

---

# Section 3 — `write_dataframe(...)` (lines 39–71)

```python
def write_dataframe(
    df: pd.DataFrame,
    engine,
    table_name: str,
    schema_name: str | None = None,
    if_exists: str = "append",
) -> None:
    df.to_sql(
        name=table_name,
        con=engine,
        schema=schema_name,
        if_exists=if_exists,
        index=False,
    )
```

- **What:** writes `df` to `schema_name.table_name` via `to_sql`.
- **Parameters:**
  - `engine` is **passed in**, never imported — the caller (`DataRegistry`) owns the
    engine, so this stays stateless and testable.
  - `if_exists` — `'fail'` / `'replace'` / `'append'`, forwarded straight to pandas.
    `DataRegistry.save_asset` maps its own `load_mode` onto this argument.
  - `index=False` — never write the pandas index as a phantom DB column.
- **Who calls it, with what:**

  | Caller | `if_exists` |
  |---|---|
  | `save_asset(load_mode="append"/"replace"/"fail")` | that mode, passed through |
  | `save_asset(load_mode="truncate_append")` | `"replace"` (the stub behavior) |
  | `upsert_with_archive` — archive append | `"append"` |

- **The documented extension points (lines 59–63):** chunked inserts, dtype mapping,
  transactional behavior, bulk-loading — all belong **here**, since this is the one
  chokepoint every write passes through. Adding them wouldn't touch the service layer.
- **Trace map:**
  ```
  DataRegistry.save_asset / upsert archive
     └─ write_dataframe(df, engine, table, schema, if_exists)
          └─ df.to_sql(...)  → PostgreSQL
  ```

*Trust the symbol names over the line numbers if the file has moved.*
