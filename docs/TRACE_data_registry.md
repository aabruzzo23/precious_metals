# Annotated Source Trace — `services/data_registry.py`

> Symbol-by-symbol trace of the read/write authority. Same format as the other
> `TRACE_*.md` files: **what / why / where created / constructed by / used in /
> why it matters / trace map**. Low-altitude companion to `DEVELOPER.md` §3 (data
> model & pipeline) & §5 (the three shared services).

## Overview

`DataRegistry` is the platform's **"read/write tables" authority** — the **only**
component that owns a database engine and touches table data. Everything else asks it
to `get_asset` / `save_asset` / `upsert_with_archive`; nothing else runs SQL.

Like `SecurityManagement`, it is **generic**: it holds no business rules and learns
what to do from each project's runtime config (`SCHEMA_NAME`, `SCHEMA_MAP`). Unlike
`SecurityManagement`, it is **not** side-effect-free — its whole job is I/O. So it is
the layer where two invariants live:

1. **Every write is stamped with `updated_at`** (a tz-aware timestamp → Postgres
   `TIMESTAMPTZ`), a *system column* kept out of `SCHEMA_MAP`.
2. **Destructive operations are guarded.** The upsert path refuses to run when a
   condition would silently drop-without-archiving — a real data-loss bug this code
   now fails loudly on.

> ⚠️ **Because this file is the only thing that can delete data, never point its
> destructive paths (`save_asset(load_mode="replace")`, upsert) at a real project
> table for testing.** Mock the registry or use a scratch table. (See Appendix C.)

---

# Section 1 — Module docstring (lines 2–12)

- **What:** declares the service generic ("does not know business rules… uses project
  config supplied at runtime") and lists the **supported write modes**: `append`,
  `replace`, `fail`, `truncate_append` (via `save_asset`) and `upsert_archive` (via
  `upsert_with_archive`).
- **Why it matters:** the mode list is the contract callers program against; the
  "generic" claim is why one registry serves every project.

---

# Section 2 — Imports & the timezone constant (lines 15–33)

```python
from __future__ import annotations
import logging
import pandas as pd
from sqlalchemy import inspect
from datetime import datetime, timezone, timedelta

_EST = timezone(timedelta(hours=-5))                    # line 24
from core.exceptions import SchemaValidationError
from data_access.db import get_engine
from data_access.load import write_dataframe
from data_access.table_manager import (
    create_schema_if_not_exists, table_exists,
)
logger = logging.getLogger(__name__)                    # line 33
```

| Import | Used for |
|---|---|
| `pandas as pd` | every table is a DataFrame in/out |
| `sqlalchemy.inspect` | `has_table(...)` existence check in `ensure_all_physical_tables_exist` (line 61) |
| `datetime / timezone / timedelta` | the `updated_at` / `archived_at` stamps |
| `_EST` (line 24) | **the timestamp timezone** — US Eastern (UTC−5), applied by `save_asset` (line 161) and the archive stamp (line 354) |
| `SchemaValidationError` | raised by the upsert data-loss guards |
| `get_engine` | builds the SQLAlchemy engine (`data_access/db.py`) |
| `write_dataframe` | the low-level DataFrame→table write (`data_access/load.py`) |
| `create_schema_if_not_exists`, `table_exists` | schema/table DDL helpers (`data_access/table_manager.py`) |

- **Note on `_EST` (line 24):** the stamp is a fixed UTC−5 offset (no DST). It's
  tz-aware, so it maps to `TIMESTAMPTZ` and Postgres stores it normalized to UTC —
  the offset choice only affects the literal value written, not correctness. The
  comment flags it as the one knob to change for a different operating timezone.

---

# Section 3 — `class DataRegistry` & `__init__` (lines 36–47)

```python
def __init__(self, all_projects: dict):
    self.engine = get_engine()          # line 46
    self.all_projects = all_projects    # line 47
```

- **What:** builds the **SQLAlchemy engine** and stores the project registry.
- **`self.engine = get_engine()` — the reason caching exists:** this is the one
  place the pooled DB engine is created. `get_engine()` (in `data_access/db.py`)
  builds it lazily with `pool_pre_ping=True` — no socket opens until the first query,
  but the *pool* is created here. Rebuilding a `DataRegistry` per interaction would
  discard the pool, which is exactly why `get_shared_services()` caches it (see the
  main_app trace §3).
- **Where constructed:** `main_app.py` line 72, `app_pages/context.py`,
  `dash_app/services.py`, and inside `PipelineRunner.__init__` (its own private
  registry). Each passes `ALL_PROJECTS`.
- **Trace map:**
  ```
  DataRegistry(all_projects=ALL_PROJECTS)
     ├─ get_engine()  → SQLAlchemy engine (pooled)  → self.engine
     └─ self.all_projects  (used only by ensure_all_physical_tables_exist)
  ```

---

# Section 4 — `ensure_all_physical_tables_exist()` (lines 49–88)

```python
for project_name, project_module in self.all_projects.items():
    schema_name = project_module.SCHEMA_NAME
    create_schema_if_not_exists(self.engine, schema_name)
    for table_name, schema_def in project_module.SCHEMA_MAP.items():
        if not inspect(self.engine).has_table(table_name, schema=schema_name):
            empty_df = pd.DataFrame({c: pd.Series(dtype=d) for c, d in schema_def.items()})
            empty_df["updated_at"] = pd.Series(dtype="datetime64[ns, UTC]")   # line 78
            empty_df.to_sql(name=table_name, con=self.engine, schema=schema_name,
                            if_exists="replace", index=False)
```

- **What:** the `manage.py sync` engine — creates each project's schema and any
  **missing** starter tables from `SCHEMA_MAP`. Idempotent: `has_table` skips
  existing tables, so re-running only creates what's absent.
- **How a table is created:** an empty typed DataFrame is built from the
  `{column: dtype}` schema and written with `to_sql(if_exists="replace")` — the
  DataFrame's dtypes define the physical columns.
- **The `updated_at` line (78) — a real bug fix:** `save_asset` always stamps an
  `updated_at` column on write. If the created table lacked it, a later
  `load_mode="append"` (e.g. an API fetch) would fail with
  `column "updated_at" does not exist`. `replace` never hit this (it drops/recreates
  from a DataFrame that already carries the stamp), so the bug only bit `append`.
  It's declared **tz-aware** (`datetime64[ns, UTC]`) to map to `TIMESTAMPTZ`, matching
  the tz-aware value `save_asset` writes, and kept **out of `SCHEMA_MAP`** because it
  is a system column, not part of the user-validated schema.
- **Trace map:**
  ```
  manage.py sync
   └─ ensure_all_physical_tables_exist()
        └─ for each project: create schema
             └─ for each SCHEMA_MAP table missing:
                  empty typed df (+ updated_at) → to_sql(replace) → physical table
  ```

---

# Section 5 — `get_asset(schema_name, table_name)` (lines 90–117)

```python
full_table_name = f'"{schema_name}"."{table_name}"'
query = f"SELECT * FROM {full_table_name}"
return pd.read_sql(query, self.engine)
```

- **What:** loads a full table into a DataFrame — the universal **read** path.
- **Why the quoted identifiers:** `"schema"."table"` double-quoting preserves exact
  case and tolerates reserved words. (Identifiers are config-derived, not user input.)
- **Used by:** Export & Edit workflows, the dashboard data layer, and internally by
  `_load_archive` and the upsert's "load existing" step. Any "read a table" need
  routes here.

---

# Section 6 — `save_asset(schema_name, table_name, df, load_mode="replace")` (lines 119–184)

```python
create_schema_if_not_exists(self.engine, schema_name)   # line 156
df_to_save = df.copy()                                   # line 158
df_to_save["updated_at"] = datetime.now(_EST)            # line 161
if load_mode == "truncate_append":
    write_dataframe(df_to_save, self.engine, table_name, schema_name, if_exists="replace")
elif load_mode in {"append", "replace", "fail"}:
    write_dataframe(df_to_save, self.engine, table_name, schema_name, if_exists=load_mode)
else:
    raise ValueError(f"Unsupported load mode: {load_mode}")
```

- **What:** the universal **write** path. Three things happen in order:
  1. **`create_schema_if_not_exists` (156):** first-time ingestion into a brand-new
     project schema just works — the schema is created on demand.
  2. **`df.copy()` (158):** defensive — the stamp is added to a copy so the caller's
     DataFrame is never mutated.
  3. **`updated_at = datetime.now(_EST)` (161):** **every write is stamped.** This is
     the single source of the `updated_at` invariant.
- **Load modes:**

  | `load_mode` | Effect | `if_exists` passed |
  |---|---|---|
  | `append` | add rows | `append` |
  | `replace` | drop & recreate the whole table | `replace` |
  | `fail` | error if the table exists | `fail` |
  | `truncate_append` | **currently behaves like `replace`** (starter stub; line 163) | `replace` |
  | anything else | `raise ValueError` (line 184) | — |

- **Why `replace` is the default and matters:** pipeline outputs are always saved
  with `replace` — a run rebuilds a table from scratch. That's also why `replace` is
  the dangerous one: it **drops existing rows**. The upsert path (Section 9) exists
  precisely so hand-entered/enriched tables aren't rebuilt destructively.
- **Trace map:**
  ```
  save_asset(schema, table, df, load_mode)
     ├─ create_schema_if_not_exists(schema)
     ├─ df.copy() + updated_at = now(_EST)
     └─ write_dataframe(..., if_exists=<mode>)   (truncate_append → replace)
          └─ unsupported mode → ValueError
  ```

---

# Section 7 — `get_last_updated_timestamp(schema_name, table_name)` (lines 187–205)

```python
query = f'SELECT MAX(updated_at) AS last_updated FROM "{schema_name}"."{table_name}"'
try:
    result = pd.read_sql(query, self.engine)
    if not result.empty and result["last_updated"].iloc[0] is not None:
        return result["last_updated"].iloc[0]
except Exception:
    return None
return None
```

- **What:** returns the newest `updated_at` in a table, or `None`.
- **Why the broad `except → None`:** it's a **display convenience** (e.g. "last
  refreshed …"). A missing table or missing column shouldn't crash a page, so any
  failure degrades to `None` rather than propagating. Relies on the `updated_at`
  invariant from Section 6.

---

# Section 8 — Upsert helpers (lines 211–261)

## `_archive_naming(schema, table)` — lines 211–220 (`@staticmethod`)

```python
return schema_name, f"{table_name}_archived"
```

- **What:** the archive location convention — **same schema**, table `{name}_archived`.
  Keeps a project's live and archived data together in one schema.

## `_ensure_archive_table_exists(archive_schema, archive_table, source_df)` — lines 222–249

```python
if not table_exists(self.engine, archive_table, archive_schema):
    empty = source_df.head(0).copy()
    empty["archived_at"] = pd.Series(dtype="datetime64[ns, UTC]")
    empty.to_sql(name=archive_table, ..., if_exists="fail", index=False)
```

- **What:** creates the archive table on first use, its structure **inferred from the
  live source DataFrame** (`head(0)`), *not* from `SCHEMA_MAP`.
- **Why from the live df:** so **enrichment columns are captured automatically** — the
  archive mirrors what's actually in the active table, including manually-added
  columns that `SCHEMA_MAP` doesn't declare. An extra `archived_at` column is appended.

## `_load_archive(archive_schema, archive_table)` — lines 251–261

- **What:** returns the archive table as a DataFrame, or `None` if it doesn't exist
  yet. Used when checking whether an inserted key is actually a **returning** record.

---

# Section 9 — `upsert_with_archive(...)` (lines 263–500)

The most intricate method: merge an upload into an active table while **archiving
departed rows**, **preserving enrichment**, and **re-activating returning records**.
Returns a summary `{updated, archived, reactivated, new}`.

## Setup & the data-loss guard (lines 298–344)

```python
preserve_cols = set((enrichment_columns or {}).keys())
archive_schema, archive_table = self._archive_naming(schema_name, table_name)
create_schema_if_not_exists(self.engine, schema_name)
existing_df = self.get_asset(...) if table_exists(...) else pd.DataFrame()

if key_column not in uploaded_df.columns:               # line 314
    raise SchemaValidationError(...)                     # upload lacks the merge key

uploaded_keys = set(uploaded_df[key_column].dropna())

if not existing_df.empty:
    if key_column not in existing_df.columns:            # line 330 — THE GUARD
        raise SchemaValidationError(...)                 # would drop-without-archive
    existing_keys = set(existing_df[key_column].dropna())
else:
    existing_keys = set()

keys_to_archive = existing_keys - uploaded_keys          # departed
keys_to_update  = existing_keys & uploaded_keys          # still present
keys_to_insert  = uploaded_keys - existing_keys          # new (maybe returning)
```

- **The categorization is pure set algebra** on the key column: *archive* = existing
  minus uploaded, *update* = intersection, *insert* = uploaded minus existing.
- **The guard (lines 329–337) — why it exists:** if the **existing, populated** table
  lacks the `key_column` (usually a **casing mismatch** between the table and
  `MERGE_KEYS`/`SCHEMA_MAP`), `existing_keys` would be empty. Then Step 4 rebuilds the
  active table from upload-derived rows only — every existing row is dropped, and
  because `keys_to_archive` is *also* empty, they're dropped **without being
  archived**: unrecoverable data loss reported as a *successful* upsert
  (`archived: 0`). The guard turns that silent catastrophe into a loud
  `SchemaValidationError`. (Line 314 is its sibling for the *upload* side.)

## Step 1 — Archive departing rows (lines 346–370)

Rows whose keys are in `keys_to_archive` get an `archived_at = datetime.now(_EST)`
stamp, the archive table is ensured, and they're **appended** to it. `archived_count`
is recorded.

## Step 2 — Update existing rows, preserving enrichment (lines 372–399)

For `keys_to_update`, start from the **existing** rows (which hold enrichment values),
then overwrite only the **non-enrichment, non-`updated_at`** columns from the upload
(`update_cols`, line 389). So a fresh upload refreshes raw fields while manually
enriched columns (`preserve_cols`) survive untouched.

## Step 3 — Inserts: re-activation vs brand-new (lines 401–465)

`keys_to_insert` are split by consulting the archive (`_load_archive`):

- **Returning keys** (present in the latest archive record per key, line 418): rebuilt
  as **raw columns from the upload + enrichment columns restored from the archive**
  (lines 440–442), with archive-only columns like `archived_at` dropped. Counted as
  `reactivated`.
- **Brand-new keys** (not in the archive): taken straight from the upload; any missing
  enrichment columns are added as `pd.NA` (lines 463–465).

## Step 4 — Rebuild & save the active table (lines 467–498)

```python
parts = [df for df in [updated_rows, reactivated_rows, brand_new_rows] if not df.empty]
active_roster = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=uploaded_df.columns)
self.save_asset(schema_name, table_name, df=active_roster, load_mode="replace")
return {"updated": ..., "archived": ..., "reactivated": ..., "new": ...}
```

- The new active table = updated ∪ reactivated ∪ brand-new, written back via the
  **standard `save_asset` path** (so it gets the `updated_at` stamp and schema
  handling). The departed rows are *not* included — they now live only in the archive.
- **Why `replace` is safe here specifically:** it is only reached **after** the guards
  proved the key column exists and the departed rows were archived — so the rebuild
  can't lose anything unrecoverably.
- **Trace map:**
  ```
  upsert_with_archive(schema, table, uploaded_df, key_column, enrichment_columns)
     ├─ guard: key_column in uploaded?           else SchemaValidationError
     ├─ load existing; guard: key_column in existing?  else SchemaValidationError (data-loss)
     ├─ sets: archive = existing−uploaded, update = ∩, insert = uploaded−existing
     ├─ 1. archive departed rows  → {table}_archived  (+archived_at)
     ├─ 2. update ∩ rows          (preserve enrichment cols)
     ├─ 3. insert → reactivated (restore enrichment from archive) + brand-new (NA enrich)
     └─ 4. concat → save_asset(replace)  → summary{updated,archived,reactivated,new}
  ```

---

# Appendix A — Write modes at a glance

| Mode | Entry point | Behavior |
|---|---|---|
| `append` | `save_asset` | add rows (table must have `updated_at`) |
| `replace` | `save_asset` | drop & recreate — pipeline outputs, upsert rebuild |
| `fail` | `save_asset` | error if the table exists |
| `truncate_append` | `save_asset` | **stub — currently = replace** (line 163) |
| `upsert_archive` | `upsert_with_archive` | merge + archive + enrichment preservation |

# Appendix B — The `updated_at` system column

- Written on **every** `save_asset` call (`datetime.now(_EST)`, line 161).
- Created on empty starter tables as tz-aware `datetime64[ns, UTC]` (line 78) → maps
  to Postgres `TIMESTAMPTZ`.
- **Never** appears in `SCHEMA_MAP` — it's a system column, not user-validated schema.
- Read back by `get_last_updated_timestamp`.

# Appendix C — Safety: never test against live data

This is the only file that can destroy data — `save_asset(load_mode="replace")` drops
and recreates, and `upsert_with_archive` rewrites the active table. **Running either
against a real project table for testing/verification can wipe real records.** Patch
the registry with `unittest.mock`, or write to a throwaway scratch table. The upsert
guards protect against one specific silent-loss path; they are **not** a license to
point destructive writes at production tables.

*Trust the symbol names over the line numbers if the file has moved.*
