"""
Application shell — sidebar, project selection, auth gate, page container.

Streamlit equivalent: main_app.py's main().

The control flow is the part that changes most in the port. Streamlit ran main()
top to bottom on every interaction and could simply `return` or st.stop() to
withhold the rest of the page. Dash renders the layout once and then reacts to
callbacks, so "stop here" has to be expressed as a callback that decides what a
container's children are.

One consequence worth understanding: dash.page_container is always mounted, even
while the auth gate is showing. Hiding it is a display concern, not a security
one — a page's own callbacks still fire. That is why each page callback calls
auth.authorized_project() itself rather than trusting that the shell gated it.
"""

from __future__ import annotations

import dash
from dash import ALL, Input, Output, State, callback, ctx, dcc, html

from dash_app import auth, landing, theme
from dash_app.services import get_project_module, get_security
from project_discovery import ALL_PROJECTS
from settings import settings


# ---------------------------------------------------------
# Sidebar
# ---------------------------------------------------------

def _nav_links() -> list:
    """
    Build sidebar nav links from the registered Dash pages.

    Streamlit equivalent: the st.Page / st.navigation dict in main_app.py.
    dash.page_registry is populated by each page module's register_page call.
    """
    groups: dict[str, list] = {}
    for page in dash.page_registry.values():
        section = page.get("section") or "Pages"
        groups.setdefault(section, []).append(page)

    children = []
    for section, pages in groups.items():
        children.append(html.Div(section, className="curio-caption"))
        for page in sorted(pages, key=lambda p: p.get("order", 99)):
            children.append(
                dcc.Link(
                    page["name"],
                    href=page["relative_path"],
                    className="curio-nav-link",
                    id={"type": "nav-link", "path": page["relative_path"]},
                )
            )
    return children


def _sidebar() -> html.Div:
    project_keys = list(ALL_PROJECTS.keys())

    if not project_keys:
        selector = theme.message("No projects are currently registered.", "warning")
    else:
        selector = dcc.Dropdown(
            id="project-dropdown",
            options=[
                {
                    "label": getattr(ALL_PROJECTS[k], "DISPLAY_NAME", k),
                    "value": k,
                }
                for k in project_keys
            ],
            value=None,
            clearable=False,
            placeholder="Select Project",
            className="curio-dropdown",
        )

    return html.Div(
        className="curio-sidebar",
        children=[
            html.H3("Project"),
            html.Label(
                "Select Project",
                className="curio-input-label",
                htmlFor="project-dropdown",
            ),
            selector,
            html.Div(id="project-schema-caption"),
            theme.divider(),
            html.Div(_nav_links(), id="sidebar-nav"),
        ],
    )


# ---------------------------------------------------------
# Auth gate
# ---------------------------------------------------------

def _auth_gate(project_module) -> html.Div:
    """The password prompt. Port of components/auth.py's inline prompt."""
    return html.Div(
        className="curio-auth-gate",
        children=[
            html.H3(f"Project Authentication: {project_module.DISPLAY_NAME}"),
            html.P("This project requires a password before its workflows can be used."),
            html.Label(
                "Enter project password",
                className="curio-input-label",
                htmlFor="project-password-input",
            ),
            # type="password" keeps the value out of the DOM as plain text; the
            # value still reaches the server via the callback, which is where it
            # is compared.
            dcc.Input(
                id="project-password-input",
                type="password",
                className="curio-text-input",
                debounce=True,
                placeholder="Password",
                autoComplete="off",
            ),
            html.Button("Unlock Project", id="unlock-button", className="curio-button", n_clicks=0),
            html.Div(id="auth-feedback"),
        ],
    )


# ---------------------------------------------------------
# Layout
# ---------------------------------------------------------

def serve_layout() -> html.Div:
    """
    Build the app shell.

    Passed to Dash as a function rather than a value so the environment guard is
    evaluated per page load instead of frozen at import time.
    """
    return html.Div(
        className="curio-app",
        children=[
            dcc.Location(id="url"),
            # Project selection is not a secret — which project you are looking
            # at is safe to keep client-side. Whether you may read its data is
            # decided server-side in auth.authorized_project().
            dcc.Store(id="selected-project", storage_type="session"),
            # Bumped on a successful unlock to re-trigger the gate callback.
            # Carries no authorization meaning of its own.
            dcc.Store(id="auth-signal", data=0),
            _sidebar(),
            html.Div(
                className="curio-main",
                children=[
                    # Wrapped so the gate callback can hide it: the landing view
                    # carries its own hero, and showing both would state the
                    # product name twice on the one screen that has room to say
                    # it well.
                    html.Div(
                        id="app-header",
                        children=theme.page_header(
                            title="Curio",
                            subtitle="Curiosity, transformed into pipelines🔧",
                        ),
                    ),
                    html.Div(id="env-banner"),
                    html.Div(id="env-guard"),
                    html.Div(id="gate-container"),
                    html.Div(id="page-container", children=dash.page_container),
                ],
            ),
        ],
    )


# ---------------------------------------------------------
# Callbacks
# ---------------------------------------------------------

@callback(
    Output("env-banner", "children"),
    Input("url", "pathname"),
)
def render_env_banner(_pathname):
    """Port of main_app.py's non-prod environment caption."""
    if settings.is_prod:
        return None
    return theme.caption(f"Environment: {settings.app_env.upper()}")


@callback(
    Output("env-guard", "children"),
    Input("url", "pathname"),
)
def render_env_guard(_pathname):
    """
    Port of main_app.py::render_environment_guard.

    Streamlit called st.stop() here. Dash cannot halt rendering, so the guard
    instead returns the issue list and the gate callback below refuses to render
    any page while issues exist.
    """
    issues = get_security().validate_environment_safety()
    if not issues:
        return None
    return html.Div(
        [theme.message("Environment configuration issues detected.", "error")]
        + [theme.message(issue, "error") for issue in issues]
    )


@callback(
    Output({"type": "nav-link", "path": ALL}, "className"),
    Input("url", "pathname"),
)
def highlight_active_nav(pathname):
    """
    Mark the current page's sidebar link.

    Streamlit's st.navigation highlighted the active page for us. Dash has no
    equivalent — dcc.Link renders a plain anchor and does not know or care which
    route is showing — so the active class has to be applied from the URL.

    This is a pattern-matching callback: one Output with ALL fans out to every
    component whose id matches {"type": "nav-link", ...}, however many pages are
    registered. ctx.outputs_list carries those ids back in the same order as the
    returned list, so the path to compare against comes from the id itself
    rather than from re-deriving the page registry here.
    """
    base = "curio-nav-link"
    active = f"{base} curio-nav-link--active"
    return [
        active if out["id"]["path"] == pathname else base
        for out in ctx.outputs_list
    ]


@callback(
    Output("selected-project", "data"),
    Input("project-dropdown", "value"),
    prevent_initial_call=True,
)
def store_selected_project(value):
    return value


@callback(
    Output("project-schema-caption", "children"),
    Input("selected-project", "data"),
)
def render_schema_caption(project_name):
    """Port of the `st.caption(f"Schema: ...")` line in the Streamlit sidebar."""
    project_module = get_project_module(project_name)
    if project_module is None:
        return None
    return theme.caption(f"Schema: {project_module.SCHEMA_NAME}")


@callback(
    Output("gate-container", "children"),
    Output("page-container", "style"),
    Output("app-header", "style"),
    Input("selected-project", "data"),
    Input("auth-signal", "data"),
)
def render_gate(project_name, _auth_signal):
    """
    Decide whether to show the page, the landing view, or the auth gate.

    This is main_app.py's `if not ...: return` chain rewritten as a single
    reactive decision. Returns (gate content, page style, header style) — the
    page is hidden rather than unmounted, since Dash pages must stay registered.

    The header is hidden only on the landing view, which supplies its own hero.
    Every other state keeps it.
    """
    hidden = {"display": "none"}
    visible = {"display": "block"}
    show_header = {}

    if get_security().validate_environment_safety():
        return None, hidden, show_header

    if not project_name:
        return landing.landing_view(), hidden, hidden

    security = get_security()

    if not security.can_access_project(project_name):
        return (
            theme.message("You are not authorized to access this project.", "error"),
            hidden,
            show_header,
        )

    project_module = get_project_module(project_name)
    if project_module is None:
        return (
            theme.message(f"Project '{project_name}' is not registered.", "error"),
            hidden,
            show_header,
        )

    # Switching projects revokes the new project's unlock, so a fresh password is
    # required per project. Idempotent when the project has not changed, which is
    # why re-running on an auth-signal bump is safe.
    auth.reset_auth_on_project_change(project_name)

    if not security.project_requires_password(project_module):
        return None, visible, show_header

    if auth.is_project_authenticated(project_name):
        return None, visible, show_header

    return _auth_gate(project_module), hidden, show_header


@callback(
    Output("project-dropdown", "value"),
    Input({"type": "project-card", "project": ALL}, "n_clicks"),
    prevent_initial_call=True,
)
def select_project_from_card(n_clicks_list):
    """
    Landing card -> project selection.

    Writes to the dropdown rather than to selected-project directly. Two
    callbacks cannot own one Output without allow_duplicate, and more to the
    point, routing through the dropdown keeps a single writer for
    selected-project and leaves the sidebar showing what is actually selected.
    """
    if not any(n_clicks_list or []):
        return dash.no_update
    return ctx.triggered_id["project"]


@callback(
    Output("auth-signal", "data"),
    Output("auth-feedback", "children"),
    Input("unlock-button", "n_clicks"),
    State("project-password-input", "value"),
    State("selected-project", "data"),
    State("auth-signal", "data"),
    prevent_initial_call=True,
)
def unlock_project(n_clicks, password, project_name, auth_signal):
    """
    Handle a password attempt.

    Port of the `if st.button("Unlock Project")` branch in components/auth.py.
    On success we bump auth-signal, which re-runs render_gate — the equivalent of
    the st.rerun() the Streamlit version called.
    """
    if not n_clicks or not project_name:
        return dash.no_update, None

    if auth.attempt_unlock(project_name, password):
        return (auth_signal or 0) + 1, None

    # Deliberately generic and identical regardless of whether the project has no
    # configured password or the entry was simply wrong.
    return dash.no_update, theme.message("Invalid project password.", "error")
