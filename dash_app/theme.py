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

import plotly.graph_objects as go
import plotly.io as pio
from dash import html

# Chart theme constants — previously duplicated at the top of
# app_pages/dashboard.py.
#
# These mirror the CSS tokens in assets/curio.css. Plotly renders to its own
# canvas and cannot read CSS variables, so this is a second source of truth by
# necessity: --curio-accent and STATUS_COLORS["OH"] are the same teal written
# twice, and moving one means moving the other.
CHART_BG = "rgba(0,0,0,0)"
CHART_TEXT = "#e6ebf5"
CHART_GRID = "rgba(255,255,255,0.06)"

# The colour the charts actually sit on. paper_bgcolor is transparent, so the
# surface is .curio-main's gradient (#232f49 -> #1a2338 -> #131a2b); this is its
# middle stop, and it is what any palette must be contrast-checked against.
CHART_SURFACE = "#1a2338"

# Semantic chart colours, mirroring the CSS status/brand tokens (Plotly cannot
# read CSS). These are RESERVED meanings, not categorical series:
#   POSITIVE/NEGATIVE = gain/loss (green/red), always shipped beside a value label
#   ACCENT            = the brand violet, for a single-series magnitude bar
# Because they are status/single-hue and never a categorical set, they do not go
# through the CVD palette validator (that gate is for categorical series only).
CHART_POSITIVE = "#34d399"   # --curio-success
CHART_NEGATIVE = "#f43f5e"   # --curio-error
CHART_ACCENT = "#6b64f5"     # --curio-accent

# Status series. Chosen by search and validated, not by eye — every trio in the
# 240-335deg blue/violet/purple family was tested against the CVD gate first.
#
# Why these are NOT all in the brand family
# -----------------------------------------
# Blue, violet and purple differ mainly along the red-green axis, which is
# exactly the axis protanopia and deuteranopia collapse. Of 69 candidates that
# cleared the lightness/chroma/contrast checks, only TWO in-family trios reached
# the CVD target at all, both with ~0.1 of margin — one nudge from failing, and
# needing a 95deg span out to magenta-pink.
#
# Letting IN and OUT leave the family instead yields 109,426 valid combinations
# and lands this one at CVD dE 18.0 — 2.2x the target. OH keeps the brand violet,
# so the charts still read as Curio; the other two buy separability, which is
# what a categorical scale is FOR. Verified against all three gradient stops.
#
# Validated (all-pairs, dark, surface #1a2338):
#   CVD dE 18.0 (target 8.0) · normal-vision dE 22.5 (floor 15.0) · contrast all >= 3:1
STATUS_COLORS = {
    "OH": "#6b64f5",   # violet 280deg - the brand accent, matches --curio-accent
    "IN": "#f85024",   # orange 35deg
    "OUT": "#27a2a8",  # teal 200deg
}

# NOTE: DEPT_COLOR_SEQUENCE (an 8-hue categorical list) used to live here. It
# was removed rather than wired up: nothing referenced it — every chart colours
# by status, not department — and it did not survive validation. Its #3b82f6 and
# #8b5cf6 slots sat adjacent at ΔE 1.3 under deuteranopia (target >= 8) and 12.0
# under normal vision (floor 15), i.e. indistinguishable. If a chart ever needs
# to colour by department, re-derive that palette and validate it before use;
# do not resurrect these values.

CURIO_TEMPLATE = "curio"

# Register once, apply to every figure. Previously each figure had to remember
# to call apply_dark_layout() and to set gridcolor on both axes by hand — three
# charts x three calls, where a missed one silently rendered a white-background
# chart on a dark page. A template cannot be forgotten.
pio.templates[CURIO_TEMPLATE] = go.layout.Template(
    layout=dict(
        paper_bgcolor=CHART_BG,
        plot_bgcolor=CHART_BG,
        font=dict(color=CHART_TEXT, size=12),
        # A FLOOR, not a fixed size — automargin below grows these as the axis
        # needs. Pinning l=20 with no automargin is what clipped the horizontal
        # bar chart's department names and collided the "Readiness %" title with
        # its own tick values: both wanted more than 20px and Plotly had no
        # licence to take it.
        margin=dict(l=20, r=20, t=40, b=20),
        legend=dict(
            bgcolor=CHART_BG,
            bordercolor="rgba(255,255,255,0.06)",
            borderwidth=1,
        ),
        # automargin measures the rendered ticks and title and expands the
        # margin to fit. It adapts to content — a long department name, a longer
        # axis title — where any hardcoded margin is a guess that goes stale the
        # first time the data changes.
        #
        # title_standoff keeps the axis title off its own tick labels: automargin
        # reserves room for both, but without a standoff they can still abut.
        xaxis=dict(
            gridcolor=CHART_GRID,
            zerolinecolor=CHART_GRID,
            automargin=True,
            title_standoff=12,
        ),
        yaxis=dict(
            gridcolor=CHART_GRID,
            zerolinecolor=CHART_GRID,
            automargin=True,
            title_standoff=12,
        ),
    )
    # Deliberately no `colorway`. Every chart maps its colours explicitly from
    # STATUS_COLORS, so a colorway would only apply to charts that do not exist
    # yet — and shipping an unvalidated default is how the broken sequence above
    # would have come back.
)

# Process-global, but scoped in practice: the Streamlit UI runs in its own
# process and imports components/theme.py, so it is unaffected.
pio.templates.default = CURIO_TEMPLATE


def apply_dark_layout(fig, **overrides) -> None:
    """
    Apply per-figure layout overrides.

    The dark styling itself now comes from the registered "curio" template, so
    this only forwards what a specific chart wants to change (title, legend
    visibility). Kept as a seam so callers read the same and the template stays
    the single place the theme is defined.
    """
    if overrides:
        fig.update_layout(**overrides)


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
