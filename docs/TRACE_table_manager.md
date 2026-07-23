# Annotated Source Trace — `data_access/table_manager.py`

> Symbol-by-symbol trace of the DDL lifecycle helpers. Same format as the other
> `TRACE_*.md` files. Low-altitude companion to `DEVELOPER.md` §2 (architecture) &
> §3 (data model).

## Overview

`data_access/table_manager.py` holds the **generic DDL utilities** — existence
checks and schema/table lifecycle operations. Four small functions:
`table_exists`, `create_schema_if_not_exists`, `truncate_table`, `drop_table`. Like
the rest of `data_access/`, they take the `engine` as an argument and contain no
business logic — they're the mechanical "does this exist / make it / empty it / drop
it" primitives the service layer composes.

> ⚠️ Two of these — `truncate_table` and `drop_table` — are **destructive**. They are
> the raw DDL behind the data-loss hazards discussed in the `data_registry` trace.
> Never aim them at a live project table for testing.

---

# Section 1 — Imports (line 9)

```python
from sqlalchemy import inspect, text
```

- `inspect` — reflection, for the `has_table` existence check.
- `text` — wraps raw SQL strings for execution (schema/truncate/drop are raw DDL).

---

# Section 2 — `table_exists(engine, table_name, schema_name=None)` (lines 12–16)

```python
return inspect(engine).has_table(table_name, schema=schema_name)
```

- **What:** `True` if the table exists in the given schema. A reflection call, no SQL
  string.
- **Used by:** `DataRegistry.upsert_with_archive` (does the active/archive table
  exist?), `_ensure_archive_table_exists`, `_load_archive`. It's the guard that decides
  "read existing" vs. "start empty."

---

# Section 3 — `create_schema_if_not_exists(engine, schema_name)` (lines 19–28)

```python
with engine.begin() as conn:
    conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"'))
```

- **What:** creates a schema, idempotently (`IF NOT EXISTS`).
- **`engine.begin()`:** opens a transaction that **auto-commits on success / rolls back
  on error** — the correct wrapper for a DDL statement (unlike `engine.connect()`,
  which wouldn't commit).
- **Quoted identifier:** `"schema_name"` preserves exact case (schema names are
  config-derived, e.g. `precious_metals_dev`).
- **Postgres-specific:** the docstring flags that `CREATE SCHEMA IF NOT EXISTS` assumes
  PostgreSQL — the one spot to adjust for another backend.
- **Used by:** `ensure_all_physical_tables_exist`, `save_asset`, `upsert_with_archive`,
  `_ensure_archive_table_exists` — every write path calls it first so a brand-new
  project schema is created on demand.

---

# Section 4 — `truncate_table(engine, table_name, schema_name=None)` (lines 31–37)

```python
full_name = f'"{schema_name}"."{table_name}"' if schema_name else f'"{table_name}"'
with engine.begin() as conn:
    conn.execute(text(f"TRUNCATE TABLE {full_name}"))
```

- **What:** removes **all rows** while keeping the table structure. Destructive.
- **Identifier building:** schema-qualified `"schema"."table"` when a schema is given,
  otherwise bare `"table"`.
- **Note:** no caller in the current write paths uses it (`save_asset`'s
  `truncate_append` mode currently routes through `replace` instead). It's a provided
  primitive, and one of the operations that caused real data loss when pointed at a
  live table — hence the standing "never test against live data" rule.

---

# Section 5 — `drop_table(engine, table_name, schema_name=None)` (lines 40–46)

```python
full_name = f'"{schema_name}"."{table_name}"' if schema_name else f'"{table_name}"'
with engine.begin() as conn:
    conn.execute(text(f"DROP TABLE IF EXISTS {full_name}"))
```

- **What:** drops a table entirely (`IF EXISTS`, so it's safe to call on an absent
  table). The most destructive of the four.
- **Same identifier + `engine.begin()` pattern** as truncate.

---

# Appendix — The four helpers at a glance

| Function | SQL / call | Destructive? | Called by |
|---|---|---|---|
| `table_exists` | `inspect(...).has_table` | no | upsert existence checks |
| `create_schema_if_not_exists` | `CREATE SCHEMA IF NOT EXISTS` | no | every write path |
| `truncate_table` | `TRUNCATE TABLE` | **yes** | (primitive; not in current write paths) |
| `drop_table` | `DROP TABLE IF EXISTS` | **yes** | (primitive) |

All four share the design: **engine passed in, identifiers double-quoted,
DDL wrapped in `engine.begin()`.** Policy lives above; these are the mechanics.

*Trust the symbol names over the line numbers if the file has moved.*
