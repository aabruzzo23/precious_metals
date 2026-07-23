# Annotated Source Trace — `data_access/extract.py`

> Symbol-by-symbol trace of the file-reading boundary. Same format as the other
> `TRACE_*.md` files. Low-altitude companion to `DEVELOPER.md` §4 (project anatomy:
> `SHEET_MAP`) & §3 (data model).

## Overview

`data_access/extract.py` is the **"read bytes from a file"** boundary — the sibling of
`api.py` (which reads HTTP). It turns an uploaded CSV/Excel into DataFrames and knows
nothing about which project the file belongs to; it's generic on purpose. Validation
and saving happen **above**, so a file row clears the same gate as an API row.

Four functions, from simplest to richest:

- `read_csv_file` / `read_excel_file` — one-line single-table readers.
- `resolve_string_dtype` — the "keep leading zeros on identifier columns" helper.
- `read_excel_sheets` — multi-sheet ingestion driven by a project's `SHEET_MAP`.

---

# Section 1 — Docstring & imports (lines 2–12)

- **Docstring:** "generic because they simply read incoming files without caring which
  project they belong to." The design statement — same as `api.py`'s.
- **Imports:** just `pandas as pd`. All the work is pandas readers.

---

# Section 2 — Single-table readers (lines 15–29)

```python
def read_csv_file(uploaded_file) -> pd.DataFrame:
    return pd.read_csv(uploaded_file)

def read_excel_file(uploaded_file) -> pd.DataFrame:
    return pd.read_excel(uploaded_file)   # first/only sheet
```

- **What:** thin wrappers over `pd.read_csv` / `pd.read_excel` for the single-table
  ingest path. `read_excel_file` reads the first sheet; multi-sheet uploads use
  `read_excel_sheets` instead.
- **`uploaded_file`:** a Streamlit `UploadedFile` or any file-like object — pandas
  accepts both.

---

# Section 3 — `resolve_string_dtype(header_columns, wanted)` (lines 32–68)

```python
if not wanted:
    return None
actual_lookup = {str(c).lower(): c for c in header_columns}
dtype = {actual_lookup[name.lower()]: str
         for name in wanted if name.lower() in actual_lookup}
return dtype or None
```

- **What:** builds a `{column: str}` dtype map to force **identifier columns to be read
  as strings**, so pandas doesn't infer a numeric type and **strip leading zeros**
  (e.g. a PMOS code `00123` becoming `123`).
- **Case-insensitive matching:** `wanted` (from config, e.g. `["PMOS"]`) is matched
  against the file's actual header case-insensitively via `actual_lookup`, so config can
  say `PMOS` even if the file has `Pmos`. The returned keys are the file's **actual**
  column names (what pandas needs).
- **Returns `None` when nothing matches** — and pandas accepts `None` as "no dtype
  hint," so callers pass it straight through without special-casing.
- **Why factored out:** the same logic is reused by both the single-table ingest path
  and `read_excel_sheets` (below), so leading-zero preservation behaves identically.

---

# Section 4 — `read_excel_sheets(...)` (lines 71–180)

The multi-sheet reader — one Excel workbook → several target tables, driven by config.

## Parameters (all config-supplied)

| Param | Shape | Purpose |
|---|---|---|
| `sheet_map` | `{excel_sheet: table_name}` | which sheets to read and what table each becomes |
| `header_rows` | `{excel_sheet: int}` | per-sheet header row (skip merged title rows); default 0 |
| `string_columns` | `{table_name: [cols]}` | force-read identifier columns as strings |
| `row_filters` | `{table_name: {col: [allowed]}}` | keep only rows whose `col` is in the allowlist |

## Validate matched sheets (lines 125–136)

```python
excel_file = pd.ExcelFile(uploaded_file)
matched = set(excel_file.sheet_names) & set(sheet_map.keys())
if not matched:
    raise ValueError("No matching sheets found. File contains: … Expected: …")
```

- **What:** peeks at the workbook's sheet names first and intersects with `sheet_map`.
  If **none** match, it raises with both lists — a clear "wrong file" error rather than
  a silent empty result. Only sheets present in *both* the file and `sheet_map` are read.

## Per-sheet read with dtype preview (lines 138–163)

```python
for sheet_name in sorted(matched):
    table_name = sheet_map[sheet_name]
    header = header_rows.get(sheet_name, 0)
    wanted_str = string_columns.get(table_name, [])
    dtype = None
    if wanted_str:
        preview = pd.read_excel(excel_file, sheet_name=sheet_name, header=header, nrows=0)
        dtype = resolve_string_dtype(preview.columns, wanted_str)
    df = pd.read_excel(excel_file, sheet_name=sheet_name, header=header, dtype=dtype)
```

- **The two-read trick:** to force string dtypes you must know the actual column names
  *before* the full read — so a **header-only preview** (`nrows=0`) is read first,
  passed to `resolve_string_dtype`, and the resulting dtype map is applied to the real
  read. This is why the dtype logic is shared: same guarantee, two entry points.

## Row-level allowlist filter (lines 165–176)

```python
for filter_col, allowed in row_filters.get(table_name, {}).items():
    actual = next((c for c in df.columns if str(c).lower() == filter_col.lower()), None)
    if actual is None:
        continue
    allowed_set = {str(v).strip() for v in allowed}
    mask = df[actual].astype(str).str.strip().isin(allowed_set)
    df = df.loc[mask].reset_index(drop=True)
```

- **What:** optionally keeps only rows whose value in `filter_col` is in an allowlist —
  e.g. only certain PMOS codes. Column name matched case-insensitively; values compared
  as **stripped strings** (so ` 11B ` matches `11B`). A missing filter column is
  skipped, not fatal.
- **Returns** `{table_name: DataFrame}` for each matched sheet.
- **Trace map:**
  ```
  read_excel_sheets(file, sheet_map, header_rows, string_columns, row_filters)
     ├─ ExcelFile(file) → matched = file.sheets ∩ sheet_map   (none → ValueError)
     └─ for each matched sheet (sorted):
          header = header_rows[sheet] or 0
          dtype  = resolve_string_dtype(preview header, string_columns[table])
          df     = read_excel(sheet, header, dtype)
          apply row_filters[table] allowlist
          → result[table_name] = df
  ```

---

# Appendix — Relationship to `api.py` and the ingest gate

`extract.py` and `api.py` are the two "raw data lands here" boundaries — files vs.
HTTP. Neither validates or saves; both hand DataFrames upward to the same
normalize→validate→`save_asset` path (see the `manage.py` `fetch` trace for the API
side, and the ingest workflow for the file side). Everything project-specific —
`SHEET_MAP`, `string_columns`, `row_filters` — arrives as config arguments, keeping the
readers generic.

*Trust the symbol names over the line numbers if the file has moved.*
