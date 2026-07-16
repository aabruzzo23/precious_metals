# ---------------------------------------------------------
# Project configuration template.
# ---------------------------------------------------------

"""
Starting point for a new project. Copy this folder, fill in the values, and
register it in project_discovery.py.

    1. cp -r projects/_template projects/your_project
    2. Fill in the REQUIRED block below, then whatever optional blocks apply.
    3. Write your transform functions in transforms.py.
    4. Add to ALL_PROJECTS in project_discovery.py:

           from projects.your_project import config as your_project_config

           ALL_PROJECTS = {
               ...,
               "your_project": your_project_config,
           }

    5. python manage.py validate      # checks the contract below is satisfied
    6. python manage.py show-project your_project

Everything here is business configuration, which is why it lives in /projects
and not in /core. Nothing in this file should contain logic — only values that
describe your data. The logic that reads these values is generic and already
written.

Which settings are required
---------------------------
Six attributes are enforced by core/validators.py::validate_project_module and
will fail `manage.py validate` if missing:

    DISPLAY_NAME, SCHEMA_NAME, AVAILABLE_TASKS,
    USER_EDITABLE_DATASETS, SCHEMA_MAP, TRANSFORMATION_PIPELINES

Everything else is optional. Each optional setting has a documented default
that applies when you leave it empty — the blank values below ARE those
defaults, so an untouched optional block is a valid configuration, not a
placeholder you must return to.
"""

from settings import settings

# Import your transform functions here once transforms.py has them.
# They are referenced by TRANSFORMATION_PIPELINES at the bottom of this file.
#
# from projects.your_project.transforms import (
#     build_your_output,
# )


# ---------------------------------------------------------
# REQUIRED — Identity
# ---------------------------------------------------------

# Human-readable name. Shown in the project dropdown and page headers.
DISPLAY_NAME: str = ""

# Postgres schema this project's tables live in. Keep the settings.schema_suffix
# suffix: it isolates dev/staging data from prod, which gets no suffix. Without
# it, a dev run writes straight into the production schema.
SCHEMA_NAME: str = f"{settings.schema_suffix}"

# Workflows this project exposes. Remove any that do not apply.
# Valid values are exactly these four — an unrecognized string is silently
# ignored by security_management.can_run_task(), so a typo disables the task
# rather than raising.
AVAILABLE_TASKS: list[str] = [
    # "Ingest Data",
    # "Sync Data",
    # "Edit Data",
    # "Export Data",
]


# ---------------------------------------------------------
# Project access control
# ---------------------------------------------------------

# Whether this project prompts for a password before its workflows unlock.
# Default when omitted: False (no password).
PROJECT_REQUIRES_PASSWORD: bool = False

# Environment variable holding the password. The password itself is NEVER
# written here — this names the variable that carries it, so the secret stays
# out of version control.
#
# Only read when PROJECT_REQUIRES_PASSWORD is True. If the variable is unset or
# empty, every unlock attempt fails closed.
#
# Example: PROJECT_PASSWORD_ENV_VAR = "YOUR_PROJECT_PASSWORD"
# Set as a variable name that reads from the .env
PROJECT_PASSWORD_ENV_VAR: str = ""


# ---------------------------------------------------------
# REQUIRED — Dataset access
# ---------------------------------------------------------

# Tables the UI may upload into. This is an allowlist: a table absent from here
# cannot be written to through Ingest Data no matter what the client sends, and
# it is re-checked server-side at save time.
USER_EDITABLE_DATASETS: list[str] = [
]

# Tables the UI may export. Also an allowlist — omitting a table hides it from
# Export Data. Default when omitted: [] (nothing is exportable).
EXPORTABLE_ASSETS: list[str] = [
]


# ---------------------------------------------------------
# Multi-sheet Excel ingestion
# ---------------------------------------------------------
# Only relevant if this project receives workbooks with several tabs. Leave
# SHEET_MAP empty for CSV or single-table uploads and skip this whole block.

# Maps Excel tab name -> destination table. An uploaded .xlsx whose tabs match
# these names auto-splits into one table per tab, and the user's target-dataset
# selection is ignored. A workbook matching none of these names falls back to
# the single-table path.
#
# Default when omitted: {} (every upload is single-table).
#
# Example: {"OnHand": "onhand_raw", "Inbound": "inbound_raw"}
SHEET_MAP: dict[str, str] = {
}

# Per-sheet header row override, 0-based, keyed by Excel sheet name.
# Use when a tab has a merged title row above the real headers.
# Default for any sheet not listed: row 0.
#
# Example: {"OnHand": 1}   # row 0 is a title, row 1 has the headers
SHEET_HEADER_ROWS: dict[str, int] = {
}

# Per-table columns to force-read as text, keyed by destination table.
# Use for identifier columns where pandas would infer a numeric dtype and strip
# leading zeros ("00123" -> 123). Matched case-insensitively against the source
# header, so declare the canonical name and any casing works.
#
# Applies to both Excel and CSV uploads. Default when omitted: {} (pandas infers
# every dtype).
#
# Example: {"onhand_raw": ["PMOS"]}
STRING_COLUMNS: dict[str, list[str]] = {
}

# Per-table row allowlist applied during ingestion. Only rows whose value in the
# named column (compared as a stripped string) appears in the list are kept —
# everything else is dropped before validation, silently. Matched
# case-insensitively against the source header.
#
# Default when omitted: {} (all rows kept).
#
# To share one allowlist across tables, define it once and reference it:
#
#   _ALLOWED_PMOS = ["11B", "68W", "25B"]
#   ROW_FILTERS = {
#       "onhand_raw":  {"PMOS": _ALLOWED_PMOS},
#       "inbound_raw": {"PMOS": _ALLOWED_PMOS},
#   }
ROW_FILTERS: dict[str, dict[str, list]] = {
}


# ---------------------------------------------------------
# Column aliases
# ---------------------------------------------------------
# Convention, not framework: nothing outside this project reads this. It exists
# because transforms.py passes it to core's harmonize_columns(). Drop it if your
# transforms do not need to reconcile column names across sources.
#
# Keys are the canonical name you want; values are every spelling a source might
# arrive with. An exact match on the canonical key is always accepted, so it
# does not need to be repeated in its own alias list.
#
# Adding an alias here is enough for a new source spelling to be harmonized —
# no transform code changes.
#
# Example:
#   "ENTITY_ID": ["entity_id", "ID", "EmployeeID", "person_id"],
MASTER_COLUMN_ALIASES: dict[str, list[str]] = {
}


# ---------------------------------------------------------
# Merge keys
# ---------------------------------------------------------
# The unique key per table, used by the "upsert_archive" load mode to decide
# whether an incoming row updates an existing record or creates a new one.
#
# A table listed here gains "upsert_archive" as an ingest option; a table absent
# from here does not offer it at all. Default when omitted: {} (no table can be
# upserted — every load truncates, appends, or replaces).
#
# Example: {"master_roster": "ENTITY_ID"}
MERGE_KEYS: dict[str, str] = {
}


# ---------------------------------------------------------
# Enrichment columns
# ---------------------------------------------------------
# Columns the platform maintains rather than the source file. They are created
# empty at ingest, filled in by hand via Edit Data, and preserved across
# subsequent Sync Data runs instead of being overwritten by the incoming file.
#
# Deliberately NOT listed in SCHEMA_MAP: uploads are validated against
# SCHEMA_MAP, so listing an enrichment column there would reject every file that
# (correctly) does not contain it.
#
# Shape: {table: {column: pandas_dtype}}
# Default when omitted: {} (nothing is preserved across syncs).
#
# Example: {"master_roster": {"COURSE": "object"}}
ENRICHMENT_COLUMNS: dict[str, dict[str, str]] = {
}

# Dropdown options for columns in the Edit Data grid. A column listed here is
# edited by picking from the list instead of typing free text.
#
# Default when omitted: {} (all editable columns are free text).
#
# Example: {"master_roster": {"COURSE": ["Math 101", "English 201"]}}
COLUMN_DROPDOWNS: dict[str, dict[str, list]] = {
}

# Columns unlocked for editing in the Edit Data grid, per table. Everything not
# listed is visible but read-only. Enrichment columns that have a dropdown are
# always editable regardless of this list.
#
# Default when omitted: {} (nothing is editable).
#
# Example: {"master_roster": ["ENTITY_NAME", "DEPARTMENT"]}
EDITABLE_COLUMNS: dict[str, list[str]] = {
}


# ---------------------------------------------------------
# REQUIRED — Dataset schemas
# ---------------------------------------------------------
# The expected columns for every table, used to validate uploads and to create
# the physical table on first save. Validation is strict in both directions: a
# missing column and an unexpected extra column both fail the upload.
#
# Column names are matched case-insensitively against the source file and
# renamed to the canonical form you write here, so pick one convention and let
# normalization handle the rest.
#
# Do NOT list enrichment columns here (see ENRICHMENT_COLUMNS above).
#
# Values are pandas dtypes: "int64", "float64", "object" (text), "bool".
# Dates are typically "object" unless you parse them in a transform.
#
# Example:
#   SCHEMA_MAP = {
#       "your_raw_table": {
#           "entity_id":   "int64",
#           "entity_name": "object",
#           "hire_date":   "object",
#       },
#   }
SCHEMA_MAP: dict[str, dict[str, str]] = {
}


# ---------------------------------------------------------
# REQUIRED — Transformation pipelines
# ---------------------------------------------------------
# Declares each derived table and what it is built from. The runner resolves
# execution order by topological sort, so define these in any order — dependency
# order is computed, not assumed.
#
# Shape: {output_table: {"depends_on": [input_tables], "function": callable}}
#
# Each dependency is loaded and passed to the function BY KEYWORD, not by
# position: the runner calls function(**{table_name: dataframe}). Your
# function's parameter names must therefore match the table names in
# depends_on exactly. Renaming a parameter to something friendlier raises
# TypeError at run time, not import time.
#
# A dependency table that does not exist yet is passed as an empty DataFrame
# rather than failing, so a transform must tolerate empty inputs on first run.
#
# Return either:
#   - a single DataFrame, saved as the table named by the pipeline key, or
#   - a dict of {table_name: DataFrame}, each saved separately. This is how one
#     transform emits several tables (project_alpha's build_master_roster
#     returns the master and its deltas together).
#
# Outputs are always written with load_mode="replace" — a pipeline run rebuilds
# its tables from scratch. This is why enrichment must be carried forward by the
# transform itself; see ENRICHMENT_COLUMNS above.
#
# A table may list itself in its own depends_on. That is not a cycle — it is how
# a pipeline reads its previous output to preserve enrichment across runs, and
# the runner excludes the self-reference when ordering.
#
# Leave empty ({}) if this project only ingests raw data and derives nothing.
#
# Example — note build_master_table's parameters match its depends_on names:
#
#   def build_master_table(raw_a, raw_b, master_table):
#       ...
#       return {"master_table": compiled_df, "master_deltas": deltas_df}
#
#   TRANSFORMATION_PIPELINES = {
#       "master_table": {
#           "depends_on": ["raw_a", "raw_b", "master_table"],
#           "function": build_master_table,
#       },
#       "summary": {
#           "depends_on": ["master_table"],
#           "function": build_summary,
#       },
#   }
TRANSFORMATION_PIPELINES: dict[str, dict] = {
}
