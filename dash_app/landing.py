"""
Landing view — the screen before a project is chosen.

This replaces a single st.info("Select a project from the sidebar to begin.")
line. That message was a correct instruction and a wasted screen: it is the
first thing anyone sees, and it neither said what Curio does nor let you act on
it without hunting for the sidebar dropdown.

The cards here are a second route to the same state, not a new one. Clicking a
card writes to project-dropdown.value, which the existing store_selected_project
callback already listens to — so the sidebar stays in sync and there is exactly
one path into selected-project. Adding a second writer would have meant
allow_duplicate and two sources of truth for the same fact.

Nothing here is a security boundary. It lists the same DISPLAY_NAMEs the sidebar
dropdown already lists, and whether a project may actually be read is decided
server-side in auth.authorized_project() on every data callback.
"""

from __future__ import annotations

from dash import html

from project_discovery import ALL_PROJECTS


def _project_card(key: str, module) -> html.Button:
    """
    One clickable project card.

    A <button> rather than a styled <div>: it is focusable, reachable by Tab,
    and fires on Enter/Space for free. A div with n_clicks would be mouse-only.
    """
    display = getattr(module, "DISPLAY_NAME", key)
    tasks = list(getattr(module, "AVAILABLE_TASKS", []))
    locked = bool(getattr(module, "PROJECT_REQUIRES_PASSWORD", False))

    return html.Button(
        id={"type": "project-card", "project": key},
        n_clicks=0,
        className="curio-project-card",
        children=[
            html.Div(
                className="curio-project-card-head",
                children=[
                    html.Span(display, className="curio-project-name"),
                    html.Span(
                        "Locked" if locked else "Open",
                        className=(
                            "curio-project-badge curio-project-badge--locked"
                            if locked
                            else "curio-project-badge"
                        ),
                    ),
                ],
            ),
            html.Div(
                className="curio-project-tags",
                children=[
                    html.Span(task, className="curio-tag") for task in tasks
                ] or [html.Span("No workflows configured", className="curio-tag curio-tag--empty")],
            ),
            html.Span("Open project →", className="curio-project-cta"),
        ],
    )


def landing_view() -> html.Div:
    """The hero + project chooser shown when no project is selected."""
    project_cards = [_project_card(k, m) for k, m in ALL_PROJECTS.items()]

    return html.Div(
        className="curio-landing",
        children=[
            html.Section(
                className="curio-hero",
                children=[
                    html.Div("Data platform", className="curio-hero-eyebrow"),
                    html.H1(
                        [
                            "Curiosity, transformed into ",
                            html.Span("pipelines", className="curio-hero-accent"),
                        ],
                        className="curio-hero-title",
                    ),
                    html.P(
                        "Config-driven ingestion, transformation, and export. "
                        "Pick a project to begin.",
                        className="curio-hero-sub",
                    ),
                ],
            ),
            html.Div(
                className="curio-landing-label",
                children="Projects",
            ),
            html.Div(
                className="curio-project-grid",
                children=project_cards
                or [
                    html.Div(
                        "No projects are currently registered.",
                        className="curio-message curio-message--warning",
                    )
                ],
            ),
        ],
    )
