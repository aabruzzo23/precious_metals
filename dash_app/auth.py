"""
Project-level authentication for the Dash app.

Port of components/auth.py. The behavior is the same — a project may require a
password, and unlocking it grants access for the session — but the state lives
somewhere different, and that difference is the whole point of this module.

Why not dcc.Store
-----------------
Streamlit's st.session_state lives in server memory; the browser never sees it,
so `project_auth_status[project] = True` is trustworthy. Dash's dcc.Store is the
superficially obvious equivalent, but it lives in the *browser*. Putting the auth
flag there would let anyone open devtools, flip it to true, and walk past the
password gate.

So auth state lives in the Flask session cookie instead. That cookie is signed
with settings.secret_key: the client can read it but cannot alter it without the
key, so a forged `authenticated: true` fails signature validation and is
discarded. Project *selection* still travels through a dcc.Store, which is fine
— which project you are looking at is not a secret. Whether you may see its data
is, and that check happens here, server-side, on every callback that touches
project data.

Callbacks must call authorized_project() rather than trusting any client input.
"""

from __future__ import annotations

from flask import session

from dash_app.services import get_project_module, get_security

_AUTH_SESSION_KEY = "authenticated_projects"
_ACTIVE_PROJECT_KEY = "active_project"


class ProjectAccessDenied(Exception):
    """
    Raised when a callback requests project data without a valid session.

    Callbacks catch this and render the locked state rather than data.
    """


# ---------------------------------------------------------
# Session state
# ---------------------------------------------------------

def _authenticated_projects() -> list[str]:
    """Projects unlocked in this session. Always returns a list."""
    value = session.get(_AUTH_SESSION_KEY, [])
    return list(value) if isinstance(value, (list, tuple)) else []


def is_project_authenticated(project_name: str) -> bool:
    """Whether this session has already unlocked the given project."""
    return bool(project_name) and project_name in _authenticated_projects()


def mark_project_authenticated(project_name: str) -> None:
    """Record a successful unlock for the rest of the session."""
    unlocked = _authenticated_projects()
    if project_name not in unlocked:
        unlocked.append(project_name)
    # Reassign rather than mutate in place — Flask only detects top-level
    # assignment, so an in-place append would not be persisted to the cookie.
    session[_AUTH_SESSION_KEY] = unlocked


def clear_project_authentication(project_name: str) -> None:
    """Revoke a single project's unlock (used when auth needs to be re-proven)."""
    session[_AUTH_SESSION_KEY] = [
        p for p in _authenticated_projects() if p != project_name
    ]


def reset_auth_on_project_change(selected_project_name: str | None) -> None:
    """
    Mirror of components/auth.py::reset_project_auth_on_change.

    Switching to a different project drops that project's unlock, so a user who
    unlocked A and then switches to B must authenticate for B. Re-selecting a
    project does not silently reuse a prior unlock.
    """
    previous = session.get(_ACTIVE_PROJECT_KEY)

    if not selected_project_name:
        session[_ACTIVE_PROJECT_KEY] = None
        return

    if previous != selected_project_name:
        clear_project_authentication(selected_project_name)
        session[_ACTIVE_PROJECT_KEY] = selected_project_name


# ---------------------------------------------------------
# Guards
# ---------------------------------------------------------

def project_requires_password(project_module) -> bool:
    return get_security().project_requires_password(project_module)


def authorized_project(project_name: str | None):
    """
    Resolve a project key to its config module, enforcing access.

    This is the single gate every data-bearing callback must pass through. It
    re-derives authorization from the signed session on each call — it never
    trusts a flag handed up from the browser.

    Returns
    -------
    The project config module.

    Raises
    ------
    ProjectAccessDenied
        If the project is unknown, not accessible, or not unlocked in this
        session.
    """
    if not project_name:
        raise ProjectAccessDenied("No project selected.")

    security = get_security()

    if not security.can_access_project(project_name):
        raise ProjectAccessDenied(f"Project '{project_name}' is not accessible.")

    project_module = get_project_module(project_name)
    if project_module is None:
        raise ProjectAccessDenied(f"Project '{project_name}' is not registered.")

    if not security.project_requires_password(project_module):
        return project_module

    if not is_project_authenticated(project_name):
        raise ProjectAccessDenied(f"Project '{project_name}' is locked.")

    return project_module


def attempt_unlock(project_name: str, entered_password: str) -> bool:
    """
    Validate a password attempt and, on success, unlock the project.

    Returns True if the project is now unlocked for this session.
    """
    project_module = get_project_module(project_name)
    if project_module is None:
        return False

    if not get_security().validate_project_password(project_module, entered_password or ""):
        return False

    mark_project_authenticated(project_name)
    return True
