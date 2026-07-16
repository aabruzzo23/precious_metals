"""
Dashboard data loading and aggregation — UI-framework agnostic.

Extracted from app_pages/dashboard.py so the Streamlit and Dash UIs compute
identical numbers from one implementation. Nothing here imports a UI framework
or renders anything; every function takes data and returns data.
"""

from __future__ import annotations

import pandas as pd


def load_table_safe(data_registry, schema: str, table: str) -> pd.DataFrame:
    """
    Load a table from the DB, returning an empty DataFrame if it doesn't exist.

    Auto-uppercases column names on load so legacy lowercase tables (from
    before the UPPERCASE refactor) still work without a manual re-sync.
    """
    try:
        df = data_registry.get_asset(schema_name=schema, table_name=table)
        if df.empty:
            return pd.DataFrame()
        df.columns = [c.upper() for c in df.columns]
        return df
    except Exception:
        return pd.DataFrame()


def compute_filtered_aggregations(
    filtered_master: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Recompute department_summary, status_report, and readiness_scorecard
    from a filtered master roster so charts reflect the active filters.

    Returns (department_summary, status_report, readiness_scorecard).
    """
    if filtered_master.empty:
        dept = pd.DataFrame(
            columns=["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT", "IN_COUNT", "OUT_COUNT"]
        )
        status = pd.DataFrame(columns=["STATUS", "COUNT", "PERCENTAGE"])
        score = pd.DataFrame(
            columns=[
                "DEPARTMENT",
                "TOTAL_HEADCOUNT",
                "OH_COUNT",
                "READINESS_PCT",
                "OVERALL_OH_PCT",
            ]
        )
        return dept, status, score

    # Department summary.
    headcount = (
        filtered_master.groupby("DEPARTMENT", dropna=False)
        .agg(TOTAL_HEADCOUNT=("ENTITY_ID", "count"))
        .reset_index()
    )
    status_pivot = (
        filtered_master.groupby(["DEPARTMENT", "STATUS"], dropna=False)
        .size()
        .unstack(fill_value=0)
        .reset_index()
    )
    dept = headcount.merge(status_pivot, on="DEPARTMENT", how="left")
    for col, alias in [("OH", "OH_COUNT"), ("IN", "IN_COUNT"), ("OUT", "OUT_COUNT")]:
        if col in dept.columns:
            dept = dept.rename(columns={col: alias})
        else:
            dept[alias] = 0
    dept = dept[["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT", "IN_COUNT", "OUT_COUNT"]]

    # Status report.
    total = len(filtered_master)
    status = (
        filtered_master.groupby("STATUS", dropna=False).size().reset_index(name="COUNT")
    )
    status["PERCENTAGE"] = (status["COUNT"] / total * 100).round(1)

    # Readiness scorecard.
    score = dept[["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT"]].copy()
    score["READINESS_PCT"] = (
        score["OH_COUNT"] / score["TOTAL_HEADCOUNT"].replace(0, 1) * 100
    ).round(1)
    oh_row = status[status["STATUS"] == "OH"]
    overall = oh_row["PERCENTAGE"].iloc[0] if not oh_row.empty else 0.0
    score["OVERALL_OH_PCT"] = overall

    return dept, status, score


def extract_top_metrics(master: pd.DataFrame, status_report: pd.DataFrame) -> dict:
    """
    Pull the top-line dashboard numbers out of a filtered master + status report.

    Returns a dict with keys: total, oh_count, in_count, out_count, oh_pct.
    """
    metrics = {
        "total": len(master) if not master.empty else 0,
        "oh_count": 0,
        "in_count": 0,
        "out_count": 0,
        "oh_pct": 0.0,
    }

    if status_report.empty:
        return metrics

    for _, row in status_report.iterrows():
        status = row.get("STATUS", "")
        count = int(row.get("COUNT", 0))
        if status == "OH":
            metrics["oh_count"] = count
            metrics["oh_pct"] = float(row.get("PERCENTAGE", 0))
        elif status == "IN":
            metrics["in_count"] = count
        elif status == "OUT":
            metrics["out_count"] = count

    return metrics


def format_last_updated(last_updated) -> str:
    """Render the 'Current as of' timestamp for display."""
    if last_updated is None:
        return "No data yet"
    if hasattr(last_updated, "strftime"):
        return last_updated.strftime("%Y-%m-%d")
    return str(last_updated)
