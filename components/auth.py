# ---------------------------------------------------------
# components/auth.py
# ---------------------------------------------------------
"""
Project-level authentication UI and session state.

Responsibilities:
    - Prompt the user for a project password when required
    - Validate the entered password against the configured env var
    - Track per-project authentication state across reruns
    - Reset authentication when the user switches projects

This module owns the full auth flow — main_app.py imports
and calls these functions during startup.
"""

import streamlit as st

from services.security_management import SecurityManagement
from components.messages import show_success


def reset_project_auth_on_change(selected_project_name: str) -> None:
    """
    Reset authentication state when the user switches to a different project.

    Called early in main() on every rerun. If the current selection differs
    from the previous one, the new project is marked as unauthenticated and
    the password input is cleared.

    Parameters
    ----------
    selected_project_name : str
        The currently selected project key (or None if nothing selected).
    """
    previous = st.session_state.get("previous_project_name")
    if not selected_project_name:
        st.session_state["previous_project_name"] = None
        st.session_state["project_password_input"] = ""
        return
    if previous != selected_project_name:
        auth = st.session_state.get("project_auth_status", {})
        auth[selected_project_name] = False
        st.session_state["project_auth_status"] = auth
        st.session_state["project_password_input"] = ""
        st.session_state["previous_project_name"] = selected_project_name


def ensure_project_password_authentication(
    security: SecurityManagement,
    selected_project_name: str,
    project_module,
) -> bool:
    """
    Enforce project-level password authentication.

    Returns
    -------
    bool
        True if access is allowed for the current session.
        False if the user still needs to authenticate.

    Fast paths (return True immediately):
        - Project does not require a password
        - Project is already authenticated in this session

    Otherwise, renders the password prompt UI and returns False
    until the user successfully unlocks the project.
    """
    if not selected_project_name or not project_module:
        return False
    if not security.project_requires_password(project_module):
        return True

    auth = st.session_state.get("project_auth_status", {})
    if auth.get(selected_project_name, False):
        return True

    st.subheader(f"Project Authentication: {project_module.DISPLAY_NAME}")
    st.write("This project requires a password before its workflows can be used.")

    entered = st.text_input(
        "Enter project password",
        type="password",
        value=st.session_state.get("project_password_input", ""),
    )
    st.session_state["project_password_input"] = entered

    if st.button("Unlock Project"):
        if security.validate_project_password(project_module, entered):
            auth[selected_project_name] = True
            st.session_state["project_auth_status"] = auth
            st.session_state["project_password_input"] = ""
            show_success(f"Access granted for project '{project_module.DISPLAY_NAME}'.")
            st.rerun()
        else:
            st.error("Invalid project password.")

    return False
