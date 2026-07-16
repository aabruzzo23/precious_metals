"""
Project-specific transform logic for Project Alpha.

This module contains the pipeline function that merges three raw roster
tables (onhand, inbound, outbound) into a single compiled master roster.

The transform preserves manually-entered enrichment columns (e.g., COURSE)
by reading the existing master and carrying those values forward.

All master-side tables use UPPERCASE canonical column names. Incoming
source DataFrames are normalized via harmonize_columns() before merge.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

# US Eastern Standard Time (UTC-5).
_EST = timezone(timedelta(hours=-5))

import pandas as pd

# NOTE: We deliberately don't import MASTER_COLUMN_ALIASES at module level
# to avoid a circular import with config.py (which imports the transform
# functions for TRANSFORMATION_PIPELINES). The import is deferred to inside
# build_master_roster at call time.


# Enrichment columns (UPPERCASE canonical form) that are manually
# maintained via Edit Data. These must be preserved across pipeline
# runs — never overwritten by raw source data.
_ENRICHMENT_COLUMNS = ["COURSE"]


# =================================================================
# HELPERS
# =================================================================

def harmonize_columns(
    df: pd.DataFrame,
    aliases: dict[str, list[str]],
) -> pd.DataFrame:
    """
    Rename columns to their canonical master names based on the alias map.

    - If a source column matches an alias exactly, it's renamed to the canonical.
    - If a source column matches the canonical name already, it's left alone.
    - If a source has multiple aliases for the same canonical, first match wins.
    - Columns not in the alias map pass through unchanged.

    Parameters
    ----------
    df : DataFrame
        Source data to harmonize.
    aliases : dict
        Mapping from canonical name -> list of acceptable aliases.

    Returns
    -------
    DataFrame
        A copy of df with columns renamed to canonical form where matches exist.
    """
    df = df.copy()
    rename_map: dict[str, str] = {}
    for canonical, alias_list in aliases.items():
        for alias in alias_list:
            if alias in df.columns and alias != canonical:
                rename_map[alias] = canonical
                break  # first match wins
    return df.rename(columns=rename_map) if rename_map else df


def _ensure_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Add any missing columns to a DataFrame with null values."""
    for col in columns:
        if col not in df.columns:
            df[col] = pd.NA
    return df


# =================================================================
# LAYER 1: MASTER ROSTER
# =================================================================

def build_master_roster(
    onhand_raw: pd.DataFrame,
    inbound_raw: pd.DataFrame,
    outbound_raw: pd.DataFrame,
    master_roster: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    """
    Build the compiled master roster from three input sheets.

    Logic
    -----
    0. Harmonize source column names to canonical UPPERCASE via aliases.
    1. Start with onhand_raw → every person gets STATUS = "OH".
    2. Inbound: ENTITY_ID NOT in master → add new row, STATUS = "IN".
       Only columns shared with the master schema are copied;
       the rest are left blank (filled when person appears on OnHand).
    3. Outbound: ENTITY_ID FOUND in master → update specific columns,
       STATUS = "OUT". ENTITY_ID NOT found → added to deltas table.
    4. Previous "OUT" rows with DEPARTURE_DATE in the past that don't
       appear on any current sheet → flagged as "DEPARTED" in deltas.
    5. Enrichment columns (e.g., COURSE) are carried forward from the
       existing master by matching on ENTITY_ID.

    Returns
    -------
    dict[str, DataFrame]
        {"master_roster": compiled_df, "master_roster_deltas": deltas_df}
    """
    # Deferred import to avoid circular dependency with config.py.
    from projects.project_alpha.config import MASTER_COLUMN_ALIASES

    # =================================================================
    # STEP 0: Harmonize source column names to master canonical form
    # =================================================================
    onhand_raw = harmonize_columns(onhand_raw, MASTER_COLUMN_ALIASES)
    inbound_raw = harmonize_columns(inbound_raw, MASTER_COLUMN_ALIASES)
    outbound_raw = harmonize_columns(outbound_raw, MASTER_COLUMN_ALIASES)
    if not master_roster.empty:
        master_roster = harmonize_columns(master_roster, MASTER_COLUMN_ALIASES)

    existing_master = master_roster.copy() if not master_roster.empty else None
    deltas: list[dict] = []
    now = datetime.now(_EST)

    # All columns that will appear on the master (UPPERCASE canonical).
    master_columns = [
        "ENTITY_ID", "ENTITY_NAME",
        "DEPARTMENT", "ROLE", "HIRE_DATE",
        "ORIGIN_LOCATION", "EXPECTED_ARRIVAL",
        "DESTINATION", "DEPARTURE_DATE",
        "STATUS",
    ]

    # =================================================================
    # STEP 1: OnHand → base of the new master, STATUS = "OH"
    # =================================================================
    onhand = onhand_raw.copy()
    onhand["STATUS"] = "OH"
    onhand = _ensure_columns(onhand, master_columns)
    new_master = onhand[master_columns].copy()

    # Track which entity_ids are already in the new master.
    master_ids = set(new_master["ENTITY_ID"].dropna())

    # =================================================================
    # STEP 2: Inbound → add NEW person_ids, STATUS = "IN"
    # =================================================================
    if not inbound_raw.empty:
        inbound = inbound_raw.copy()
        inbound["STATUS"] = "IN"

        for _, row in inbound.iterrows():
            eid = row.get("ENTITY_ID")
            if pd.isna(eid):
                continue

            if eid in master_ids:
                # Already on the onhand roster — skip (OH takes priority).
                continue

            # Build a new row with only the columns that exist in inbound.
            new_row = {col: pd.NA for col in master_columns}
            for col in master_columns:
                if col in inbound.columns and pd.notna(row.get(col)):
                    new_row[col] = row[col]

            new_row["ENTITY_ID"] = eid
            new_row["STATUS"] = "IN"

            new_master = pd.concat(
                [new_master, pd.DataFrame([new_row])],
                ignore_index=True,
            )
            master_ids.add(eid)

    # =================================================================
    # STEP 3: Outbound → update matching rows to STATUS = "OUT"
    #         If not found in master → add to deltas
    # =================================================================
    if not outbound_raw.empty:
        outbound = outbound_raw.copy()

        for _, row in outbound.iterrows():
            eid = row.get("ENTITY_ID")
            if pd.isna(eid):
                continue

            if eid in master_ids:
                # Found in master → update status and outbound-specific columns.
                mask = new_master["ENTITY_ID"] == eid
                new_master.loc[mask, "STATUS"] = "OUT"

                # Transfer outbound-specific columns.
                outbound_cols = ["DESTINATION", "DEPARTURE_DATE"]
                for col in outbound_cols:
                    if col in outbound.columns and pd.notna(row.get(col)):
                        new_master.loc[mask, col] = row[col]
            else:
                # Not in master → delta
                deltas.append({
                    "ENTITY_ID": eid,
                    "ENTITY_NAME": row.get("ENTITY_NAME", pd.NA),
                    "SOURCE_SHEET": "outbound",
                    "ISSUE": "Not found in master",
                    "DETECTED_AT": now,
                })

    # =================================================================
    # STEP 4: Check previous "OUT" rows for departed personnel
    # =================================================================
    if existing_master is not None and not existing_master.empty:
        # Get all current sheet entity_ids.
        all_current_ids = set()
        for sheet in [onhand_raw, inbound_raw, outbound_raw]:
            if not sheet.empty and "ENTITY_ID" in sheet.columns:
                all_current_ids.update(sheet["ENTITY_ID"].dropna())

        # Find previous OUT rows not on any current sheet.
        prev_out = existing_master[existing_master.get("STATUS") == "OUT"]
        for _, row in prev_out.iterrows():
            eid = row.get("ENTITY_ID")
            if pd.isna(eid) or eid in all_current_ids:
                continue

            # Check DEPARTURE_DATE.
            dep_date = row.get("DEPARTURE_DATE")
            departed = False
            if pd.notna(dep_date):
                try:
                    dep_dt = pd.to_datetime(dep_date)
                    if dep_dt < pd.Timestamp.now():
                        departed = True
                except Exception:
                    pass

            if departed:
                deltas.append({
                    "ENTITY_ID": eid,
                    "ENTITY_NAME": row.get("ENTITY_NAME", pd.NA),
                    "SOURCE_SHEET": "previous_master",
                    "ISSUE": "Departed — departure date has passed, not on any current sheet",
                    "DETECTED_AT": now,
                })
            else:
                # Departure date not yet passed — keep them in the master as OUT.
                if eid not in master_ids:
                    keep_row = {col: pd.NA for col in master_columns}
                    for col in master_columns:
                        if col in existing_master.columns and pd.notna(row.get(col)):
                            keep_row[col] = row[col]
                    keep_row["STATUS"] = "OUT"

                    new_master = pd.concat(
                        [new_master, pd.DataFrame([keep_row])],
                        ignore_index=True,
                    )
                    master_ids.add(eid)

    # =================================================================
    # STEP 5: Preserve enrichment columns from the existing master
    # =================================================================
    for col in _ENRICHMENT_COLUMNS:
        if col not in new_master.columns:
            new_master[col] = pd.NA

    if existing_master is not None and not existing_master.empty:
        for col in _ENRICHMENT_COLUMNS:
            if col in existing_master.columns:
                enrichment_lookup = (
                    existing_master
                    .dropna(subset=["ENTITY_ID"])
                    .set_index("ENTITY_ID")[col]
                )
                new_master[col] = new_master["ENTITY_ID"].map(
                    enrichment_lookup
                ).fillna(new_master.get(col, pd.NA))

    # =================================================================
    # Build deltas DataFrame (UPPERCASE canonical columns)
    # =================================================================
    if deltas:
        deltas_df = pd.DataFrame(deltas)
    else:
        deltas_df = pd.DataFrame(columns=[
            "ENTITY_ID", "ENTITY_NAME", "SOURCE_SHEET", "ISSUE", "DETECTED_AT",
        ])

    return {
        "master_roster": new_master,
        "master_roster_deltas": deltas_df,
    }


# =================================================================
# LAYER 2 PIPELINES
# These depend on master_roster (Layer 1 output — UPPERCASE columns).
# =================================================================

def build_department_summary(master_roster: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregate the master roster by department.

    Produces headcount and status breakdown per department.

    Depends on: master_roster (Layer 1)
    """
    if master_roster.empty:
        return pd.DataFrame(columns=[
            "DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT", "IN_COUNT", "OUT_COUNT",
        ])

    # Headcount by department.
    headcount = (
        master_roster
        .groupby("DEPARTMENT", dropna=False)
        .agg(TOTAL_HEADCOUNT=("ENTITY_ID", "count"))
        .reset_index()
    )

    # Status breakdown by department.
    status_pivot = (
        master_roster
        .groupby(["DEPARTMENT", "STATUS"], dropna=False)
        .size()
        .unstack(fill_value=0)
        .reset_index()
    )

    # Merge and normalize column names.
    result = headcount.merge(status_pivot, on="DEPARTMENT", how="left")

    # Ensure status columns exist even if no one has that status.
    for col, alias in [("OH", "OH_COUNT"), ("IN", "IN_COUNT"), ("OUT", "OUT_COUNT")]:
        if col in result.columns:
            result = result.rename(columns={col: alias})
        else:
            result[alias] = 0

    return result[["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT", "IN_COUNT", "OUT_COUNT"]]


def build_status_report(master_roster: pd.DataFrame) -> pd.DataFrame:
    """
    Produce an overall status summary across the entire roster.

    One row per status with count and percentage.

    Depends on: master_roster (Layer 1)
    """
    if master_roster.empty:
        return pd.DataFrame(columns=["STATUS", "COUNT", "PERCENTAGE"])

    total = len(master_roster)
    summary = (
        master_roster
        .groupby("STATUS", dropna=False)
        .size()
        .reset_index(name="COUNT")
    )
    summary["PERCENTAGE"] = (summary["COUNT"] / total * 100).round(1)

    return summary


# =================================================================
# LAYER 3 PIPELINE
# Depends on Layer 2 outputs (department_summary + status_report).
# =================================================================

def build_readiness_scorecard(
    department_summary: pd.DataFrame,
    status_report: pd.DataFrame,
) -> pd.DataFrame:
    """
    Combine department and status data into a readiness scorecard.

    Produces one row per department with a readiness score based on
    the ratio of on-hand personnel to total headcount.

    Depends on: department_summary (Layer 2), status_report (Layer 2)
    """
    if department_summary.empty:
        return pd.DataFrame(columns=[
            "DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT",
            "READINESS_PCT", "OVERALL_OH_PCT",
        ])

    scorecard = department_summary[
        ["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT"]
    ].copy()

    # Readiness = on-hand / total headcount per department.
    scorecard["READINESS_PCT"] = (
        scorecard["OH_COUNT"] / scorecard["TOTAL_HEADCOUNT"].replace(0, 1) * 100
    ).round(1)

    # Pull overall OH percentage from status_report.
    overall_oh_pct = 0.0
    if not status_report.empty:
        oh_row = status_report[status_report["STATUS"] == "OH"]
        if not oh_row.empty:
            overall_oh_pct = oh_row["PERCENTAGE"].iloc[0]

    scorecard["OVERALL_OH_PCT"] = overall_oh_pct

    return scorecard
