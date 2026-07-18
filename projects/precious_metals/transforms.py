"""
Precious Metals transforms.

Two compiled outputs, both derived — never hand-edited:

    positions          one row per lot: holdings joined to the LATEST spot price
                       for its metal, with market value and profit/loss.
    portfolio_summary  per-metal rollup of positions.

Run by the pipeline runner (manage.py run-project precious_metals). Each is a
plain function whose parameters are named for the tables it depends on — the
runner passes those tables in by keyword, so the names must match exactly.

All columns are UPPERCASE, matching what these functions emit. SCHEMA_MAP
declares them the same way, which is the lesson from Alpha's master_roster: a
lowercase declaration against an UPPERCASE table breaks validation and the join.
"""

from __future__ import annotations

import pandas as pd

# Spot prices are quoted per TROY ounce, so all weight math is done in troy oz.
# 1 troy oz = 31.1034768 grams (not the 28.35 g of an avoirdupois ounce).
GRAMS_PER_TROY_OZ = 31.1034768

# Columns emitted by build_positions, in order. Declared once so the empty-frame
# path and the SCHEMA_MAP entry cannot drift from the populated path.
#
# UNIT_WEIGHT is the weight AS ENTERED, in WEIGHT_UNIT (oz or g). TOTAL_WEIGHT_OZ
# is the canonical troy-ounce figure the valuation uses — QTY x UNIT_WEIGHT,
# converted to oz. Both are kept so a row shows what you entered and what it
# means in the pricing unit.
POSITION_COLUMNS = [
    "PURCHASE_ID",
    "METAL",
    "DESCRIPTION",
    "QTY",
    "UNIT_WEIGHT",
    "WEIGHT_UNIT",
    "TOTAL_WEIGHT_OZ",
    "PURCHASE_TOTAL",
    "SPOT_USD_PER_OZ",
    "MARKET_VALUE",
    "UNREALIZED_PNL",
    "PNL_PCT",
    "PURCHASE_DATE",
]


def _troy_oz_factor(weight_unit) -> pd.Series | float:
    """
    Per-row multiplier converting UNIT_WEIGHT (in its unit) to troy ounces.

    Anything starting with 'g' (g, gram, grams) is grams -> divide by
    GRAMS_PER_TROY_OZ; everything else (including blank/unknown) is treated as
    troy ounces, factor 1. Accepts a Series (vectorized) or a scalar.
    """
    def one(u) -> float:
        return (1.0 / GRAMS_PER_TROY_OZ) if str(u).strip().lower().startswith("g") else 1.0

    if isinstance(weight_unit, pd.Series):
        return weight_unit.map(one)
    return one(weight_unit)


def total_troy_oz(holdings: pd.DataFrame) -> float:
    """
    Total troy ounces across all lots, converting grams to oz.

    Shared with the dashboard so the "Total Weight (oz)" figure it shows before
    the pipeline has run matches what build_positions computes after.
    """
    if holdings.empty:
        return 0.0
    qty = pd.to_numeric(holdings.get("QTY"), errors="coerce")
    weight = pd.to_numeric(holdings.get("UNIT_WEIGHT"), errors="coerce")
    factor = _troy_oz_factor(holdings.get("WEIGHT_UNIT", "oz"))
    return float((qty * weight * factor).sum())

SUMMARY_COLUMNS = [
    "METAL",
    "LOTS",
    "TOTAL_OZ",
    "COST_BASIS",
    "MARKET_VALUE",
    "UNREALIZED_PNL",
    "PNL_PCT",
]


def _latest_spot(spot_prices_raw: pd.DataFrame) -> pd.DataFrame:
    """
    The most recent price per metal from the spot history.

    spot_prices_raw is append-only history (one row per fetch per metal), so
    "current" is the row with the greatest AS_OF for each metal.
    """
    if spot_prices_raw.empty:
        return pd.DataFrame(columns=["METAL", "SPOT_USD_PER_OZ"])
    spot = spot_prices_raw.copy()
    spot["SPOT_USD_PER_OZ"] = pd.to_numeric(spot["SPOT_USD_PER_OZ"], errors="coerce")
    latest = (
        spot.sort_values("AS_OF")
        .groupby("METAL", as_index=False)
        .last()[["METAL", "SPOT_USD_PER_OZ"]]
    )
    return latest


def build_positions(holdings_raw: pd.DataFrame, spot_prices_raw: pd.DataFrame) -> pd.DataFrame:
    """
    One row per lot, valued at the latest spot price.

    A lot whose metal has no spot price yet still appears, with market value and
    P&L left null — you can see the holding even before its price is fetched.

    Numeric columns are coerced defensively: values entered through the grid can
    arrive as text, and cost/weight math must not silently break on a string.
    """
    if holdings_raw.empty:
        return pd.DataFrame(columns=POSITION_COLUMNS)

    p = holdings_raw.copy()
    for col in ("QTY", "UNIT_WEIGHT", "PURCHASE_TOTAL"):
        p[col] = pd.to_numeric(p.get(col), errors="coerce")

    # Ensure optional/text columns exist even if a project omits them.
    if "DESCRIPTION" not in p.columns:
        p["DESCRIPTION"] = pd.NA
    if "WEIGHT_UNIT" not in p.columns:
        p["WEIGHT_UNIT"] = "oz"

    p = p.merge(_latest_spot(spot_prices_raw), on="METAL", how="left")

    # QTY units x weight-per-unit, converted from oz OR grams to troy ounces.
    p["TOTAL_WEIGHT_OZ"] = (
        p["QTY"] * p["UNIT_WEIGHT"] * _troy_oz_factor(p["WEIGHT_UNIT"])
    ).round(4)
    p["MARKET_VALUE"] = (p["TOTAL_WEIGHT_OZ"] * p["SPOT_USD_PER_OZ"]).round(2)
    p["UNREALIZED_PNL"] = (p["MARKET_VALUE"] - p["PURCHASE_TOTAL"]).round(2)
    # Guard divide-by-zero: a lot recorded with a zero cost basis has undefined
    # percentage return, not infinite.
    p["PNL_PCT"] = p.apply(
        lambda r: round(r["UNREALIZED_PNL"] / r["PURCHASE_TOTAL"] * 100, 2)
        if pd.notna(r["UNREALIZED_PNL"]) and r["PURCHASE_TOTAL"]
        else pd.NA,
        axis=1,
    )

    return p.reindex(columns=POSITION_COLUMNS)


def build_portfolio_summary(positions: pd.DataFrame) -> pd.DataFrame:
    """Per-metal rollup: total ounces, cost basis, market value, and P&L."""
    if positions.empty:
        return pd.DataFrame(columns=SUMMARY_COLUMNS)

    g = positions.groupby("METAL", as_index=False).agg(
        LOTS=("PURCHASE_ID", "count"),
        TOTAL_OZ=("TOTAL_WEIGHT_OZ", "sum"),
        COST_BASIS=("PURCHASE_TOTAL", "sum"),
        MARKET_VALUE=("MARKET_VALUE", "sum"),
        UNREALIZED_PNL=("UNREALIZED_PNL", "sum"),
    )
    g["TOTAL_OZ"] = g["TOTAL_OZ"].round(4)
    for col in ("COST_BASIS", "MARKET_VALUE", "UNREALIZED_PNL"):
        g[col] = g[col].round(2)
    g["PNL_PCT"] = g.apply(
        lambda r: round(r["UNREALIZED_PNL"] / r["COST_BASIS"] * 100, 2)
        if pd.notna(r["UNREALIZED_PNL"]) and r["COST_BASIS"]
        else pd.NA,
        axis=1,
    )
    return g.reindex(columns=SUMMARY_COLUMNS)
