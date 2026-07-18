# ---------------------------------------------------------
# Project-specific configuration.
# ---------------------------------------------------------

"""
Everything in this file is expected to vary by business use case.
Which is exactly why it belongs in /projects and NOT in /core.

Project Alpha models a personnel roster system:
    - Weekly Excel drop with 3 tabs (OnHand, Inbound, Outbound)
    - Tabs are loaded as raw tables
    - A pipeline merges them into a compiled master roster
    - Enrichment columns (e.g., course) are manually maintained via Edit Data
"""

from settings import settings
from projects.project_alpha.transforms import (
    build_master_roster,
    build_department_summary,
    build_status_report,
    build_readiness_scorecard,
)

# ---------------------------------------------------------
# Project access control
# ---------------------------------------------------------

PROJECT_REQUIRES_PASSWORD = True
PROJECT_PASSWORD_ENV_VAR = "PROJECT_ALPHA_PASSWORD"

DISPLAY_NAME = "Project Alpha"
SCHEMA_NAME = f"project_alpha{settings.schema_suffix}"

AVAILABLE_TASKS = [
    "Ingest Data",
    "Sync Data",
    "Edit Data",
    "Export Data",
]

# Datasets the UI is allowed to upload into.
# These are the raw tables populated by the multi-sheet uploader.
USER_EDITABLE_DATASETS = [
    "onhand_raw",
    "inbound_raw",
    "outbound_raw",
    "master_roster",
]

EXPORTABLE_ASSETS = [
    "master_roster",
    "master_roster_deltas",
    "department_summary",
    "status_report",
    "readiness_scorecard",
]

# ---------------------------------------------------------
# Multi-sheet Excel ingestion
# ---------------------------------------------------------
# Maps Excel tab names to raw database tables.
# One upload → three tables.
SHEET_MAP: dict[str, str] = {
    "OnHand": "onhand_raw",
    "Inbound": "inbound_raw",
    "Outbound": "outbound_raw",
}

# Per-sheet header row override (0-based).
# Use this when a sheet has a merged title row or other content above
# the actual column headers. Sheets not listed default to row 0.
# Example: {"OnHand": 1} means row 0 is a title, row 1 has the headers.
SHEET_HEADER_ROWS: dict[str, int] = {
    # "OnHand": 1,
    # "Inbound": 1,
    # "Outbound": 1,
}

# Per-table columns to force-read as strings during ingestion.
# Use this for identifier columns where pandas would otherwise infer a
# numeric dtype and strip leading zeros (e.g., PMOS = "00123" -> 123).
# Column names are matched case-insensitively against the source header.
# Example:
# STRING_COLUMNS: dict[str, list[str]] = {
#     "onhand_raw":   ["PMOS"],
#     "inbound_raw":  ["PMOS"],
#     "outbound_raw": ["PMOS"],
# }
STRING_COLUMNS: dict[str, list[str]] = {}

# Per-table row-level allowlist filter applied during ingestion.
# Only rows whose value (compared as a stripped string) is in the
# allowlist are kept. Column names are matched case-insensitively.
#
# To share a single allowlist across multiple tables, define it once
# as a Python list and reference it in each entry:
#
# _ALLOWED_PMOS = ["11B", "68W", "25B"]
# ROW_FILTERS: dict[str, dict[str, list]] = {
#     "onhand_raw":   {"PMOS": _ALLOWED_PMOS},
#     "inbound_raw":  {"PMOS": _ALLOWED_PMOS},
#     "outbound_raw": {"PMOS": _ALLOWED_PMOS},
# }
ROW_FILTERS: dict[str, dict[str, list]] = {}

# ---------------------------------------------------------
# Master column aliases
# ---------------------------------------------------------
# Declares every canonical master column (UPPERCASE) and all the ways
# it might appear in source data. Used by harmonize_columns() in
# transforms.py to rename any incoming source column to its
# master-canonical form.
#
# Keys = the canonical UPPERCASE name used on the master.
# Values = list of known aliases (any casing) that get renamed to canonical.
# A canonical key in the source (exact match) is also accepted.
#
# Adding a new alias here means any source using that alias is
# automatically harmonized — no transform code changes needed.
MASTER_COLUMN_ALIASES: dict[str, list[str]] = {
    "ENTITY_ID":        ["entity_id", "ID", "id", "Entity_Id", "EmployeeID", "employee_id", "person_id"],
    "ENTITY_NAME":      ["entity_name", "name", "Name", "Full_Name", "FULL_NAME", "full_name"],
    "DEPARTMENT":       ["department", "Department", "DEPT", "dept", "Division", "division"],
    "ROLE":             ["role", "Role", "Title", "title", "Position", "position"],
    "HIRE_DATE":        ["hire_date", "Hire_Date", "HIRE DATE", "StartDate", "start_date", "onboarded_at"],
    "ORIGIN_LOCATION":  ["origin_location", "Origin", "origin", "Coming_From", "coming_from"],
    "EXPECTED_ARRIVAL": ["expected_arrival", "Arrival_Date", "arrival_date", "ETA", "eta"],
    "DESTINATION":      ["destination", "Destination", "DEST", "Going_To", "going_to"],
    "DEPARTURE_DATE":   ["departure_date", "Departure_Date", "Leave_Date", "leave_date", "ETD", "etd"],
    "STATUS":           ["status", "Status"],
    "COURSE":           ["course", "Course", "COURSE"],
}

# ---------------------------------------------------------
# Merge keys for upsert operations
# ---------------------------------------------------------
MERGE_KEYS: dict[str, str] = {
    "master_roster": "ENTITY_ID",
}

# ---------------------------------------------------------
# Enrichment columns
# ---------------------------------------------------------
# Added to the master after pipeline runs. Not required in uploads.
# Preserved across weekly Sync Data runs by the transform function.
ENRICHMENT_COLUMNS: dict[str, dict[str, str]] = {
    "master_roster": {
        "COURSE": "object",
    },
}

# Dropdown options for enrichment columns in the Edit Data workflow.
COLUMN_DROPDOWNS: dict[str, dict[str, list]] = {
    "master_roster": {
        "COURSE": ["Math 101", "English 201", "Science 301"],
    },
}

# Columns the user is allowed to edit in the Edit Data workflow.
# Only these columns are unlocked — everything else is visible but read-only.
# Enrichment columns with dropdowns are always editable regardless of this list.
EDITABLE_COLUMNS: dict[str, list[str]] = {
    "master_roster": ["ENTITY_ID", "ENTITY_NAME", "DEPARTMENT", "ROLE", "HIRE_DATE", 
                      "STATUS", "EXPECTED_ARRIVAL"],
}

# ---------------------------------------------------------
# Dataset schemas
# ---------------------------------------------------------
# These define the expected columns for upload validation and
# initial table creation. Enrichment columns are NOT listed here.

SCHEMA_MAP = {
    # --- Raw tables (from weekly Excel drop) ---
    "onhand_raw": {
        "entity_id": "int64",
        "entity_name": "object",
        "department": "object",
        "role": "object",
        "hire_date": "object",
    },
    "inbound_raw": {
        "entity_id": "int64",
        "entity_name": "object",
        "origin_location": "object",
        "expected_arrival": "object",
    },
    "outbound_raw": {
        "entity_id": "int64",
        "entity_name": "object",
        "destination": "object",
        "departure_date": "object",
    },

    # --- Compiled outputs (produced by pipeline) ---
    # UPPERCASE, because that is what these tables actually contain.
    # transforms.py: "All master-side tables use UPPERCASE canonical column
    # names" — harmonize_columns() renames the lowercase raw columns to the
    # canonical form on the way into the master.
    #
    # Raw tables above stay lowercase: those hold the source data as ingested,
    # before harmonization. The casing changes at the raw -> master boundary,
    # which is exactly where the transform runs.
    #
    # These entries must match the transform output character for character.
    # SCHEMA_MAP is what upload validation, Edit Data validation, and
    # ensure_all_physical_tables_exist() all compare against, and every one of
    # those comparisons is case-sensitive.
    "master_roster": {
        "ENTITY_ID": "int64",
        "ENTITY_NAME": "object",
        "DEPARTMENT": "object",
        "ROLE": "object",
        "HIRE_DATE": "object",
        "ORIGIN_LOCATION": "object",
        "EXPECTED_ARRIVAL": "object",
        "DESTINATION": "object",
        "DEPARTURE_DATE": "object",
        "STATUS": "object",
    },
    "master_roster_deltas": {
        "ENTITY_ID": "int64",
        "ENTITY_NAME": "object",
        "SOURCE_SHEET": "object",
        "ISSUE": "object",
        "DETECTED_AT": "object",
    },

    # --- Layer 2: aggregations from master ---
    "department_summary": {
        "DEPARTMENT": "object",
        "TOTAL_HEADCOUNT": "int64",
        "OH_COUNT": "int64",
        "IN_COUNT": "int64",
        "OUT_COUNT": "int64",
    },
    "status_report": {
        "STATUS": "object",
        "COUNT": "int64",
        "PERCENTAGE": "float64",
    },

    # --- Layer 3: combined scorecard ---
    "readiness_scorecard": {
        "DEPARTMENT": "object",
        "TOTAL_HEADCOUNT": "int64",
        "OH_COUNT": "int64",
        "READINESS_PCT": "float64",
        "OVERALL_OH_PCT": "float64",
    },
}

# ---------------------------------------------------------
# Transformation pipelines
# ---------------------------------------------------------
# The master_roster pipeline reads 3 raw tables + the existing master
# (for enrichment preservation) and outputs both the master and deltas.
# ---------------------------------------------------------
# Transformation pipelines
# ---------------------------------------------------------
# The DAG is resolved automatically by the pipeline runner.
# Define pipelines in any order — topological sort handles execution.
#
# Dependency graph:
#
#   Layer 0 (raw):  onhand_raw, inbound_raw, outbound_raw
#                          |           |            |
#   Layer 1:               +----+------+------------+
#                               |
#                        master_roster
#                         /          \
#   Layer 2:   department_summary   status_report
#                         \          /
#   Layer 3:        readiness_scorecard
#
TRANSFORMATION_PIPELINES = {
    # Layer 1: merge 3 raw sheets into compiled master + deltas
    "master_roster": {
        "depends_on": ["onhand_raw", "inbound_raw", "outbound_raw", "master_roster"],
        "function": build_master_roster,
    },

    # Layer 2: aggregate master by department
    "department_summary": {
        "depends_on": ["master_roster"],
        "function": build_department_summary,
    },

    # Layer 2: overall status breakdown
    "status_report": {
        "depends_on": ["master_roster"],
        "function": build_status_report,
    },

    # Layer 3: combined readiness scorecard (depends on both Layer 2 outputs)
    "readiness_scorecard": {
        "depends_on": ["department_summary", "status_report"],
        "function": build_readiness_scorecard,
    },
}
