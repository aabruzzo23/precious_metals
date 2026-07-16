# ---------------------------------------------------------
"""
File extraction helpers.

These are generic because they simply read incoming files
without caring which project they belong to.
"""
# ---------------------------------------------------------

from __future__ import annotations

import pandas as pd


def read_csv_file(uploaded_file) -> pd.DataFrame:
    """
    Read an uploaded CSV file into a DataFrame.
    """
    return pd.read_csv(uploaded_file)


def read_excel_file(uploaded_file) -> pd.DataFrame:
    """
    Read an uploaded Excel file into a DataFrame.

    Reads the first (or only) sheet by default.
    For multi-sheet ingestion, use read_excel_sheets() instead.
    """
    return pd.read_excel(uploaded_file)


def resolve_string_dtype(
    header_columns,
    wanted: list[str] | None,
) -> dict[str, type] | None:
    """
    Build a {column: str} dtype dict for forcing identifier columns
    to be read as strings (preserves leading zeros that pandas would
    otherwise strip via numeric type inference).

    Matches `wanted` against `header_columns` case-insensitively so
    users can declare "PMOS" in config even if the source file has
    "Pmos" or "pmos".

    Parameters
    ----------
    header_columns : iterable
        The actual column names from the file's header row.
    wanted : list[str] | None
        Column names that should be read as strings. May be empty/None.

    Returns
    -------
    dict[str, type] | None
        A dtype map suitable for `pd.read_excel(dtype=...)` or
        `pd.read_csv(dtype=...)`. Returns None when nothing matches —
        callers can pass it straight through to pandas, which accepts
        None as "no dtype hint".
    """
    if not wanted:
        return None
    actual_lookup = {str(c).lower(): c for c in header_columns}
    dtype = {
        actual_lookup[name.lower()]: str
        for name in wanted
        if name.lower() in actual_lookup
    }
    return dtype or None


def read_excel_sheets(
    uploaded_file,
    sheet_map: dict[str, str],
    header_rows: dict[str, int] | None = None,
    string_columns: dict[str, list[str]] | None = None,
    row_filters: dict[str, dict[str, list]] | None = None,
) -> dict[str, pd.DataFrame]:
    """
    Read multiple named sheets from an Excel file.

    Parameters
    ----------
    uploaded_file
        Streamlit UploadedFile or file-like object.

    sheet_map : dict[str, str]
        Mapping of Excel sheet names to target table names.
        Example: {"Roster": "students_raw", "Grades": "grades_raw"}

    header_rows : dict[str, int] | None
        Optional per-sheet header row override. The key is the Excel
        sheet name and the value is the 0-based row index where the
        actual column headers live. Sheets not listed default to row 0.
        Example: {"Roster": 1}  # skip a merged title row

    string_columns : dict[str, list[str]] | None
        Optional per-table list of column names to force-read as strings.
        Use this for identifier columns where pandas would otherwise infer
        a numeric dtype and strip leading zeros (e.g., PMOS = "00123").
        Matched case-insensitively against the source header.
        Example: {"onhand_raw": ["PMOS"]}

    row_filters : dict[str, dict[str, list]] | None
        Optional per-table row-level allowlist filter. Only rows where the
        specified column's value (compared as a stripped string) is in the
        allowlist are kept. Matched case-insensitively against the source
        header.
        Example: {"onhand_raw": {"PMOS": ["11B", "68W"]}}

    Returns
    -------
    dict[str, pd.DataFrame]
        Mapping of target table names to DataFrames.
        Only sheets present in both the file and sheet_map are included.

    Raises
    ------
    ValueError
        If none of the mapped sheet names are found in the Excel file.
    """
    header_rows = header_rows or {}
    string_columns = string_columns or {}
    row_filters = row_filters or {}

    # Peek at all sheet names first to validate matches.
    excel_file = pd.ExcelFile(uploaded_file)
    file_sheet_names = set(excel_file.sheet_names)
    mapped_sheet_names = set(sheet_map.keys())

    matched = file_sheet_names & mapped_sheet_names
    if not matched:
        raise ValueError(
            f"No matching sheets found. "
            f"File contains: {sorted(file_sheet_names)}. "
            f"Expected: {sorted(mapped_sheet_names)}."
        )

    # Read each matched sheet with its configured header row.
    result: dict[str, pd.DataFrame] = {}
    for sheet_name in sorted(matched):
        table_name = sheet_map[sheet_name]
        header = header_rows.get(sheet_name, 0)

        # Peek at the header to resolve string-column dtype before the
        # full read. Delegated to resolve_string_dtype() so the same
        # logic is reused by the single-table ingest path.
        wanted_str = string_columns.get(table_name, [])
        dtype = None
        if wanted_str:
            preview = pd.read_excel(
                excel_file,
                sheet_name=sheet_name,
                header=header,
                nrows=0,
            )
            dtype = resolve_string_dtype(preview.columns, wanted_str)

        df = pd.read_excel(
            excel_file,
            sheet_name=sheet_name,
            header=header,
            dtype=dtype,
        )

        # Apply row-level allowlist filters (case-insensitive on column name,
        # stripped string compare on values).
        for filter_col, allowed in row_filters.get(table_name, {}).items():
            actual = next(
                (c for c in df.columns if str(c).lower() == filter_col.lower()),
                None,
            )
            if actual is None:
                continue
            allowed_set = {str(v).strip() for v in allowed}
            mask = df[actual].astype(str).str.strip().isin(allowed_set)
            df = df.loc[mask].reset_index(drop=True)

        result[table_name] = df

    return result
