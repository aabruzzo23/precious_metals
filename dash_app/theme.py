"""
Shared visual helpers for the Dash app.

Port of components/theme.py. The CSS itself moved to assets/curio.css — Dash
serves that automatically, so unlike Streamlit there is no apply_theme() call to
make on every render. What remains here are the component builders that were
previously st.markdown(..., unsafe_allow_html=True) calls.

These return Dash components rather than HTML strings, so values are escaped by
React instead of being interpolated into raw markup.
"""

from __future__ import annotations

from dash import html

# Chart theme constants — previously duplicated at the top of
# app_pages/dashboard.py.
CHART_BG = "rgba(0,0,0,0)"
CHART_TEXT = "#e5edf7"
CHART_GRID = "rgba(255,255,255,0.06)"

STATUS_COLORS = {
    "OH": "#14b8a6",   # teal
    "IN": "#3b82f6",   # blue
    "OUT": "#f59e0b",  # amber
}

DEPT_COLOR_SEQUENCE = [
    "#14b8a6", "#3b82f6", "#8b5cf6", "#f59e0b",
    "#ec4899", "#06b6d4", "#84cc16", "#f43f5e",
]


def apply_dark_layout(fig, **overrides) -> None:
    """Apply the dark theme layout to a Plotly figure. Mutates fig in place."""
    defaults = dict(
        plot_bgcolor=CHART_BG,
        paper_bgcolor=CHART_BG,
        font_color=CHART_TEXT,
        font_size=12,
        margin=dict(l=20, r=20, t=40, b=20),
        showlegend=True,
        legend=dict(
            bgcolor=CHART_BG,
            bordercolor="rgba(255,255,255,0.06)",
            borderwidth=1,
        ),
    )
    defaults.update(overrides)
    fig.update_layout(**defaults)


def page_header(title: str, subtitle: str) -> html.Div:
    """The branded page header."""
    return html.Div(
        className="curio-header",
        children=[
            html.Div(title, className="curio-header-title"),
            html.Div(subtitle, className="curio-header-subtitle"),
        ],
    )


def status_card(label: str, value: str, large_value: bool = False) -> html.Div:
    """
    One status card.

    Streamlit equivalent: components.theme.render_status_card.
    """
    value_class = "curio-status-card-value"
    if large_value:
        value_class += " curio-status-card-value--large"

    return html.Div(
        className="curio-status-card",
        children=[
            html.Div(label, className="curio-status-card-label"),
            html.Div(value, className=value_class),
        ],
    )


def caption(text: str, className: str = "") -> html.Div:
    """Small muted text. Replaces st.caption."""
    return html.Div(text, className=f"curio-caption {className}".strip())


def message(text: str, kind: str = "info") -> html.Div:
    """
    A status message. Replaces st.error / st.warning / st.info / st.success.

    kind: one of "error", "warning", "info", "success".
    """
    return html.Div(text, className=f"curio-message curio-message--{kind}")


def divider() -> html.Hr:
    """Replaces st.divider."""
    return html.Hr(className="curio-divider")


def expander(summary: str, children, open: bool = False) -> html.Details:
    """
    Collapsible section. Replaces st.expander.

    Uses a native <details> element, so open/closed state is handled by the
    browser and costs no callback.
    """
    return html.Details(
        className="curio-expander",
        open=open,
        children=[html.Summary(summary), html.Div(children)],
    )
