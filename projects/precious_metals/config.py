# ---------------------------------------------------------
# Project configuration: Precious Metals tracker
# ---------------------------------------------------------

"""
A personal precious-metals portfolio tracker.

One row per purchase (a "lot"): metal, an optional description, the size of each
unit, how many units, and the total paid — premium included. Spot prices are
fetched from an API and stored as history; current value and profit/loss are
derived by joining the two, never stored on the holdings themselves.

Shape, and how it differs from Project Alpha:
    - No file ingestion. Every holding is entered by hand via Edit Data, so
      "Ingest Data" is absent from AVAILABLE_TASKS and there is no SHEET_MAP.
    - holdings_raw is the one user-maintained table.
    - spot_prices_raw is written by the API fetch (append per fetch = history),
      NOT by a person.
    - positions / portfolio_summary will be transform outputs (not yet built);
      when they are, they must be declared UPPERCASE in SCHEMA_MAP to match what
      the transform produces — the lesson from Alpha's master_roster.
"""

from settings import settings
from projects.precious_metals.dashboard import build_dashboard
from projects.precious_metals.transforms import (
    build_positions,
    build_portfolio_summary,
)

# ---------------------------------------------------------
# Identity & access
# ---------------------------------------------------------

DISPLAY_NAME = "Precious Metals"
SCHEMA_NAME = f"precious_metals{settings.schema_suffix}"

# Personal, single-user, local. No gate. Set True + an env var if this is ever
# served somewhere other than your own machine.
PROJECT_REQUIRES_PASSWORD = False
PROJECT_PASSWORD_ENV_VAR = ""

# No "Ingest Data": holdings are hand-entered, spot arrives by API.
AVAILABLE_TASKS = [
    "Sync Data",
    "Edit Data",
    "Export Data",
]

# The only table a person edits. spot_prices_raw is API-written; positions and
# portfolio_summary are derived.
USER_EDITABLE_DATASETS = [
    "holdings_raw",
]

EXPORTABLE_ASSETS = [
    "holdings_raw",
    "spot_prices_raw",
    "positions",
    "portfolio_summary",
]

# ---------------------------------------------------------
# Dataset schemas
# ---------------------------------------------------------
# Only the raw tables are settled. positions / portfolio_summary are compiled
# outputs and get declared here when their transforms exist, so their columns
# match the transform character-for-character rather than being guessed now.

SCHEMA_MAP = {
    # One row per purchase transaction (a lot).
    "holdings_raw": {
        # Text, not int: this is meant to hold a receipt / order number, which
        # can carry letters and leading zeros. It is the merge key (see below),
        # so the Edit page enforces it is present and unique on save.
        "PURCHASE_ID": "object",
        "METAL": "object",
        # Free text — a signature piece, design, mint, grade, whatever helps you
        # tell two otherwise-identical lots apart.
        "DESCRIPTION": "object",
        # Weight of ONE unit, AS ENTERED, in WEIGHT_UNIT. A 1oz coin is
        # UNIT_WEIGHT=1 / WEIGHT_UNIT="oz"; a 5g bar is 5 / "g". The transform
        # converts to troy ounces (spot is priced per troy oz) for valuation.
        "UNIT_WEIGHT": "float64",
        "WEIGHT_UNIT": "object",
        # How many units bought in this transaction. Five 1oz coins in one order
        # is one row with QTY = 5; buying more later at a different price is a
        # new row, because each lot carries its own cost basis.
        "QTY": "int64",
        # The TOTAL paid for the lot, premium and fees included — what left your
        # bank account. Per-unit price falls out as PURCHASE_TOTAL / QTY.
        "PURCHASE_TOTAL": "float64",
        "PURCHASE_DATE": "object",
    },
    # Spot price history. Append per fetch — one row per (metal, timestamp) —
    # so a value-over-time chart is possible. "Current" spot is the latest row
    # per metal, chosen in the transform, not by overwriting.
    "spot_prices_raw": {
        "METAL": "object",
        "AS_OF": "object",
        "SPOT_USD_PER_OZ": "float64",
    },

    # --- Compiled outputs (produced by transforms.py) ---
    # UPPERCASE, matching exactly what the transforms emit (POSITION_COLUMNS /
    # SUMMARY_COLUMNS). A lowercase declaration here would break validation and
    # the join — Alpha's master_roster lesson.
    "positions": {
        "PURCHASE_ID": "object",
        "METAL": "object",
        "DESCRIPTION": "object",
        "QTY": "int64",
        "UNIT_WEIGHT": "float64",
        "WEIGHT_UNIT": "object",
        "TOTAL_WEIGHT_OZ": "float64",
        "PURCHASE_TOTAL": "float64",
        "SPOT_USD_PER_OZ": "float64",
        "MARKET_VALUE": "float64",
        "UNREALIZED_PNL": "float64",
        "PNL_PCT": "float64",
        "PURCHASE_DATE": "object",
    },
    "portfolio_summary": {
        "METAL": "object",
        "LOTS": "int64",
        "TOTAL_OZ": "float64",
        "COST_BASIS": "float64",
        "MARKET_VALUE": "float64",
        "UNREALIZED_PNL": "float64",
        "PNL_PCT": "float64",
    },
}

# ---------------------------------------------------------
# Edit Data
# ---------------------------------------------------------

# Every holdings column is hand-entered. PURCHASE_ID is unlocked deliberately
# (you type the receipt number); the merge-key guard catches duplicates.
EDITABLE_COLUMNS = {
    "holdings_raw": [
        "PURCHASE_ID",
        "METAL",
        "DESCRIPTION",
        "UNIT_WEIGHT",
        "WEIGHT_UNIT",
        "QTY",
        "PURCHASE_TOTAL",
        "PURCHASE_DATE",
    ],
}

# Constrain hand-entered columns to known values via select editors in the grid.
#   METAL       — keeps the per-metal join and spot lookup from missing on a
#                 typo ("gold" vs "Gold").
#   WEIGHT_UNIT — oz or g. UNIT_WEIGHT is typed free-form (any number), and this
#                 says which unit it is in; the transform converts g -> troy oz.
#
# Dropdown values MUST be strings: AG Grid's select editor renders numeric option
# values with "i is not iterable". (UNIT_WEIGHT is therefore NOT a dropdown — it
# is typed, and the transform coerces it with pd.to_numeric.)
COLUMN_DROPDOWNS = {
    "holdings_raw": {
        "METAL": ["Gold", "Silver", "Platinum", "Palladium"],
        "WEIGHT_UNIT": ["oz", "g"],
    },
}

# Identity / merge key. Present + unique is enforced by the Edit Data save gate.
MERGE_KEYS = {
    "holdings_raw": "PURCHASE_ID",
}

# No enrichment flow — nothing is auto-added post-entry and preserved across
# runs, because there is no ingestion to preserve across.
ENRICHMENT_COLUMNS: dict[str, dict[str, str]] = {}

# ---------------------------------------------------------
# Not applicable to this project (no file ingestion)
# ---------------------------------------------------------

SHEET_MAP: dict[str, str] = {}
SHEET_HEADER_ROWS: dict[str, int] = {}
STRING_COLUMNS: dict[str, list[str]] = {}
ROW_FILTERS: dict[str, dict[str, list]] = {}
MASTER_COLUMN_ALIASES: dict[str, list[str]] = {}

# ---------------------------------------------------------
# Transformation pipelines
# ---------------------------------------------------------
# positions joins holdings to the latest spot; portfolio_summary rolls positions
# up per metal. The runner resolves order from depends_on, so summary runs after
# positions regardless of declaration order. Function parameter names must match
# the depends_on table names — that is how the runner passes them in.
TRANSFORMATION_PIPELINES: dict[str, dict] = {
    "positions": {
        "depends_on": ["holdings_raw", "spot_prices_raw"],
        "function": build_positions,
    },
    "portfolio_summary": {
        "depends_on": ["positions"],
        "function": build_portfolio_summary,
    },
}

# ---------------------------------------------------------
# API sources
# ---------------------------------------------------------
# MetalpriceAPI spot feed, read by data_access/api.py via `manage.py fetch`.
#
# Provider chosen for its documented free tier: ~100 requests/month, updated
# DAILY. That cadence is the design constraint — a once-a-day scheduled fetch is
# both the ceiling worth doing (the number only moves daily on the free tier)
# and well inside quota. Do NOT poll on page load; every call counts.
#
# Get a key at metalpriceapi.com and put it in .env as METALPRICEAPI_KEY.
#
# Switching providers (e.g. back to Metals-API) is this block, not code: change
# url, auth_param, symbol_map, invert_rates. The client is provider-agnostic.
API_SOURCES = {
    "spot_prices_raw": {
        "url": "https://api.metalpriceapi.com/v1/latest",
        "auth_env_var": "METALPRICEAPI_KEY",
        # MetalpriceAPI names the key param api_key (Metals-API used access_key).
        "auth_param": "api_key",
        "params": {"base": "USD"},
        "records_path": "rates",
        # The plain metal tickers, always present in the response. With base=USD
        # they come back INVERTED (ounce-per-USD: XAU ~ 0.00053853), so
        # invert_rates flips them to USD-per-ounce (~$1857). Confirmed from the
        # API docs — not a guess — and the plausibility guard in api.py fails
        # loud if a future response ever contradicts it.
        "symbol_map": {"XAU": "Gold", "XAG": "Silver"},
        "invert_rates": True,
        "load_mode": "append",              # price history, never overwrite
    },
}

# ---------------------------------------------------------
# Dashboard
# ---------------------------------------------------------
# This project renders its own dashboard instead of the built-in roster one.
# dash_app/pages/dashboard.py calls DASHBOARD(project_module, registry) and
# shows its result in place of the default.
DASHBOARD = build_dashboard
