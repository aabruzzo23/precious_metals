"""
Precious Metals dashboard.

Rendered in place of the built-in roster dashboard via the DASHBOARD hook in
config.py. dash_app/pages/dashboard.py calls build_dashboard(project_module,
registry) and shows the result.

Import safety: this module imports only theme, core, dash, and pandas — nothing
that reaches project_discovery — so config.py can import build_dashboard without
a circular import. The registry is passed in rather than fetched here, which is
what keeps services (and its import chain back to config) out of this file.

Scope right now: a scaffold. It shows everything derivable from holdings alone —
lots, total weight, cost basis, allocation by cost — and marks the spot-dependent
numbers (current value, profit/loss) as pending, because the API fetch and the
positions/portfolio_summary transforms do not exist yet. Those slots are here so
the layout is the real shape, not a placeholder to be redrawn.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from dash import dcc, html

import dash_ag_grid as dag

from core.dashboard_data import load_table_safe
from dash_app import theme
from projects.precious_metals.transforms import total_troy_oz


# ---------------------------------------------------------
# Charts
# ---------------------------------------------------------
# Two single-measure bars per the dataviz method (form follows the data's job):
#   P&L by metal   -> polarity: a diverging bar from a zero baseline, coloured by
#                     SIGN (gain green / loss red) — reserved status colours, each
#                     bar carrying its own value label.
#   Weight by metal-> magnitude: one violet series, labelled in troy oz.
# Neither colours BY metal, so no categorical palette is in play and none needs
# validating; the gold/silver colourblind trap is avoided by construction.
# Bars sit on the registered "curio" Plotly template (dark, correct margins).

_BAR_CORNER = 3          # rounded data-ends (dataviz mark spec)
_BAR_CHART_HEIGHT = 260


def _figure_or_caption(fig, empty_text: str):
    if fig is None:
        return theme.caption(empty_text)
    return dcc.Graph(figure=fig, config={"displayModeBar": False})


def _pnl_by_metal_chart(summary: pd.DataFrame):
    """Diverging horizontal bar: unrealized P&L per metal, green gain / red loss."""
    d = summary.dropna(subset=["UNREALIZED_PNL"]).copy()
    if d.empty:
        return None
    d = d.sort_values("UNREALIZED_PNL")

    colors = [
        theme.CHART_POSITIVE if v >= 0 else theme.CHART_NEGATIVE
        for v in d["UNREALIZED_PNL"]
    ]
    labels = [
        f"{'+' if v >= 0 else '−'}${abs(v):,.0f}" for v in d["UNREALIZED_PNL"]
    ]

    fig = go.Figure(
        go.Bar(
            x=d["UNREALIZED_PNL"],
            y=d["METAL"],
            orientation="h",
            marker=dict(color=colors, cornerradius=_BAR_CORNER),
            text=labels,
            textposition="outside",
            # Value labels are text, so they wear the text token, not the bar hue.
            textfont=dict(color=theme.CHART_TEXT),
            hovertemplate="%{y}: %{x:$,.2f} unrealized<extra></extra>",
            cliponaxis=False,
        )
    )
    # Zero baseline is the reference for a diverging bar.
    fig.add_vline(x=0, line_width=1, line_color=theme.CHART_GRID)
    # Headroom on BOTH ends so the outside value labels sit inside the plot area
    # instead of being clipped at the axis edge (a right-tip "+$19,272" needs room
    # to the right; a left-tip "−$352" needs room to the left).
    lo = float(min(d["UNREALIZED_PNL"].min(), 0.0))
    hi = float(max(d["UNREALIZED_PNL"].max(), 0.0))
    pad = (hi - lo or 1.0) * 0.30
    fig.update_xaxes(title="Unrealized P&L (USD)", range=[lo - pad, hi + pad])
    fig.update_yaxes(title="")
    theme.apply_dark_layout(fig, title="Profit / Loss by Metal", showlegend=False,
                            height=_BAR_CHART_HEIGHT, bargap=0.45,
                            margin=dict(l=20, r=70, t=44, b=44))
    return fig


def _weight_by_metal_chart(summary: pd.DataFrame):
    """Magnitude horizontal bar: troy ounces held per metal, one brand-violet series."""
    d = summary[summary["TOTAL_OZ"].notna() & (summary["TOTAL_OZ"] > 0)].copy()
    if d.empty:
        return None
    d = d.sort_values("TOTAL_OZ")

    fig = go.Figure(
        go.Bar(
            x=d["TOTAL_OZ"],
            y=d["METAL"],
            orientation="h",
            marker=dict(color=theme.CHART_ACCENT, cornerradius=_BAR_CORNER),
            text=[f"{v:,.2f} oz" for v in d["TOTAL_OZ"]],
            textposition="outside",
            textfont=dict(color=theme.CHART_TEXT),
            hovertemplate="%{y}: %{x:,.4f} troy oz<extra></extra>",
            cliponaxis=False,
        )
    )
    # Right-side headroom so the "100.00 oz" tip label is not clipped.
    hi = float(d["TOTAL_OZ"].max())
    fig.update_xaxes(title="Troy ounces", range=[0, hi * 1.30])
    fig.update_yaxes(title="")
    theme.apply_dark_layout(fig, title="Weight by Metal", showlegend=False,
                            height=_BAR_CHART_HEIGHT, bargap=0.45,
                            margin=dict(l=20, r=70, t=44, b=44))
    return fig


def _value_over_time_chart(holdings: pd.DataFrame, spot_prices_raw: pd.DataFrame):
    """
    Line: current holdings valued at each historical spot timestamp, with cost
    basis as a reference line — the gap between them is your profit/loss.

    Form is change-over-time -> a line (single violet series, no legend). A line
    encodes value by POSITION, not length, so the y-axis need not start at zero;
    it is zoomed to the data so day-to-day movement is legible. Cost basis is a
    dashed reference (a threshold, not data). Needs >= 2 distinct fetch times to
    be a line at all.

    Values current holdings back onto each past price ("what my stack was worth
    then"), so a lot added later is projected onto earlier dates. Fine while
    holdings are stable; a purchase-date-accurate history would be a later refinement.
    """
    if holdings.empty or spot_prices_raw.empty:
        return None

    spot = spot_prices_raw.copy()
    spot["SPOT_USD_PER_OZ"] = pd.to_numeric(spot["SPOT_USD_PER_OZ"], errors="coerce")
    spot["_t"] = pd.to_datetime(spot["AS_OF"], errors="coerce", utc=True)
    spot = spot.dropna(subset=["_t", "SPOT_USD_PER_OZ"])

    # price[time][metal] — last price per (time, metal) if a fetch ever repeats.
    priced = spot.pivot_table(
        index="_t", columns="METAL", values="SPOT_USD_PER_OZ", aggfunc="last"
    ).sort_index()
    if len(priced) < 2:
        return None

    # Troy oz held per metal (converts grams), from current holdings.
    oz_by_metal = {
        metal: total_troy_oz(grp) for metal, grp in holdings.groupby("METAL")
    }

    # Value at each timestamp = sum over metals of (oz held x price then).
    value = pd.Series(0.0, index=priced.index)
    for metal, oz in oz_by_metal.items():
        if metal in priced.columns:
            value = value.add(priced[metal] * oz, fill_value=0.0)

    cost_basis = float(pd.to_numeric(holdings["PURCHASE_TOTAL"], errors="coerce").sum())
    latest = float(value.iloc[-1])

    fig = go.Figure(
        go.Scatter(
            x=value.index,
            y=value.values,
            mode="lines",
            line=dict(color=theme.CHART_ACCENT, width=2),
            hovertemplate="%{x|%b %d}<br>Value: %{y:$,.2f}<extra></extra>",
            name="Portfolio value",
        )
    )
    # End marker + label on the latest point (the one point worth labelling).
    fig.add_trace(
        go.Scatter(
            x=[value.index[-1]], y=[latest], mode="markers+text",
            marker=dict(color=theme.CHART_ACCENT, size=9),
            text=[f"${latest:,.0f}"], textposition="top center",
            textfont=dict(color=theme.CHART_TEXT), hoverinfo="skip", showlegend=False,
        )
    )
    # Cost basis: a dashed reference threshold, not a data line.
    fig.add_hline(
        y=cost_basis, line_dash="dash", line_width=1,
        line_color="rgba(163,174,196,0.7)",   # --curio-text-muted
        annotation_text=f"Cost basis ${cost_basis:,.0f}",
        annotation_position="bottom right",
        annotation_font_color=theme.CHART_TEXT,
    )

    # Zoom y to include the value swing AND the cost basis, with a little air.
    lo = min(float(value.min()), cost_basis)
    hi = max(float(value.max()), cost_basis)
    pad = (hi - lo or hi * 0.02) * 0.15
    fig.update_yaxes(title="Portfolio value (USD)", range=[lo - pad, hi + pad])
    fig.update_xaxes(title="")
    theme.apply_dark_layout(fig, title="Portfolio Value Over Time", showlegend=False,
                            height=300, hovermode="x unified",
                            margin=dict(l=20, r=80, t=44, b=40))
    return fig


_PENDING = "—"


def _grid(df: pd.DataFrame, grid_id: str, height: int = 360) -> html.Div:
    """Read-only holdings grid, matching the roster dashboard's grid styling."""
    return html.Div(
        className="curio-grid-wrapper",
        children=dag.AgGrid(
            id=grid_id,
            rowData=df.to_dict("records"),
            columnDefs=[{"field": c, "headerName": c} for c in df.columns],
            className="ag-theme-alpine-dark",
            style={"height": height, "width": "100%"},
            defaultColDef={
                "sortable": True,
                "filter": True,
                "resizable": True,
                "flex": 1,
                "minWidth": 110,
            },
            dashGridOptions={"animateRows": False, "suppressCellFocus": True},
        ),
    )


def _metal_section(summary: pd.DataFrame, holdings: pd.DataFrame, valued: bool) -> html.Div:
    """
    The per-metal breakdown: two bar charts side by side.

    Weight-by-metal needs no spot, so it shows as soon as the pipeline has run.
    P&L-by-metal needs valued positions; until then its half shows a caption
    telling the user to fetch. If the pipeline has not run at all (no summary),
    fall back to the text cost-allocation view.
    """
    if summary.empty:
        return html.Div(
            [
                html.Div("By Metal", className="curio-section-label"),
                _by_metal(summary, holdings),
            ]
        )

    return html.Div(
        className="curio-row curio-row--2",
        children=[
            _figure_or_caption(
                _pnl_by_metal_chart(summary) if valued else None,
                "Profit / loss by metal appears once spot prices are fetched.",
            ),
            _figure_or_caption(
                _weight_by_metal_chart(summary),
                "No weight to show yet.",
            ),
        ],
    )


def _by_metal(summary: pd.DataFrame, holdings: pd.DataFrame) -> html.Div:
    """
    Per-metal breakdown. Shows P&L when the portfolio_summary is available
    (pipeline has run against spot); falls back to cost allocation otherwise.
    """
    if not summary.empty and summary["MARKET_VALUE"].notna().any():
        rows = []
        for _, r in summary.sort_values("MARKET_VALUE", ascending=False, na_position="last").iterrows():
            pnl = r["UNREALIZED_PNL"]
            if pd.notna(pnl):
                sign = "+" if pnl >= 0 else "−"
                pct = r["PNL_PCT"]
                pct_txt = f" ({sign}{abs(pct):.2f}%)" if pd.notna(pct) else ""
                line = (
                    f"{r['METAL']}: ${r['MARKET_VALUE']:,.2f} value · "
                    f"{sign}${abs(pnl):,.2f}{pct_txt}"
                )
            else:
                line = f"{r['METAL']}: ${r['COST_BASIS']:,.2f} cost (no spot price yet)"
            rows.append(theme.caption(line))
        return html.Div(rows)

    # Not yet priced — show cost allocation from holdings.
    cost = pd.to_numeric(holdings["PURCHASE_TOTAL"], errors="coerce")
    by_metal = holdings.assign(_c=cost).groupby("METAL", dropna=False)["_c"].sum().sort_values(ascending=False)
    total = by_metal.sum()
    if total <= 0:
        return theme.caption("No cost basis to allocate yet.")
    return html.Div([
        theme.caption(f"{metal}: ${c:,.2f}  ({c / total * 100:.1f}% of cost basis)")
        for metal, c in by_metal.items()
    ])


def build_dashboard(project_module, registry) -> html.Div:
    """
    Build the Precious Metals dashboard from current data.

    Parameters
    ----------
    project_module
        The already-authorized project config (auth happened in the caller).
    registry
        A DataRegistry, passed in so this module needs no services import.
    """
    schema = project_module.SCHEMA_NAME
    holdings = load_table_safe(registry, schema, "holdings_raw")
    positions = load_table_safe(registry, schema, "positions")
    summary = load_table_safe(registry, schema, "portfolio_summary")
    spot = load_table_safe(registry, schema, "spot_prices_raw")

    header = html.Div(
        className="curio-row curio-row--title",
        children=[
            html.H2("Precious Metals", className="curio-subheader"),
            theme.caption("Profit/loss uses the most recent fetched spot price per metal."),
        ],
    )

    if holdings.empty:
        return html.Div(
            [
                header,
                theme.message(
                    "No holdings yet. Add your purchases in Edit Data — one row per "
                    "purchase — and they will appear here.",
                    "info",
                ),
            ]
        )

    lots = len(holdings)
    cost_basis = float(pd.to_numeric(holdings["PURCHASE_TOTAL"], errors="coerce").sum())
    # Converts grams to troy oz — shared with the transform so this pre-pipeline
    # figure matches the post-pipeline one.
    total_weight = total_troy_oz(holdings)

    # Valuation comes from positions, which the pipeline computes. It is empty
    # until `manage.py run-project precious_metals` has run against fetched spot.
    valued = not positions.empty and positions["MARKET_VALUE"].notna().any()
    if valued:
        market_value = float(positions["MARKET_VALUE"].sum(skipna=True))
        pnl = market_value - cost_basis
        pnl_pct = (pnl / cost_basis * 100) if cost_basis else 0.0
        value_card = f"${market_value:,.2f}"
        sign = "+" if pnl >= 0 else "−"          # + / − (minus sign)
        pnl_card = f"{sign}${abs(pnl):,.2f}"
        pnl_kind = "success" if pnl >= 0 else "error"
        pnl_banner = theme.message(
            f"{'Up' if pnl >= 0 else 'Down'} {sign}${abs(pnl):,.2f} "
            f"({sign}{abs(pnl_pct):.2f}%) against a ${cost_basis:,.2f} cost basis.",
            pnl_kind,
        )
    else:
        value_card = pnl_card = _PENDING
        pnl_banner = theme.message(
            "Current value and P&L are pending. Fetch spot prices "
            "(manage.py fetch precious_metals) and rebuild "
            "(manage.py run-project precious_metals), then reload.",
            "info",
        )

    detail = positions if not positions.empty else holdings

    return html.Div(
        [
            header,
            html.Div(
                className="curio-row curio-row--metrics",
                children=[
                    theme.status_card("Lots", f"{lots:,}"),
                    theme.status_card("Total Weight (oz)", f"{total_weight:,.2f}"),
                    theme.status_card("Cost Basis", f"${cost_basis:,.2f}", large_value=True),
                    theme.status_card("Current Value", value_card, large_value=True),
                    theme.status_card("Unrealized P&L", pnl_card),
                ],
            ),
            pnl_banner,
            theme.divider(),
            _metal_section(summary, holdings, valued),
            theme.divider(),
            _figure_or_caption(
                _value_over_time_chart(holdings, spot),
                "Portfolio value over time appears once there are at least two "
                "days of fetched prices — run `fetch` daily and it fills in.",
            ),
            theme.divider(),
            theme.expander(
                f"{'Positions' if valued else 'Holdings'} ({lots:,} lots)",
                _grid(detail, grid_id="pm-positions-grid"),
                open=True,
            ),
        ]
    )
