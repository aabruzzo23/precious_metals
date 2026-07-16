# ---------------------------------------------------------
# components/project_selector.py
# ---------------------------------------------------------

"""
Purpose:
    Reusable Streamlit dropdown for selecting a project.

Why this file exists:
    Project selection is a UI concern and should be reusable.
    The logic for WHAT projects exist belongs elsewhere
    (for example in project_discovery.py), but the dropdown
    rendering belongs here.
""" 

import streamlit as st


def project_selector_component(all_projects: dict) -> str | None:
    """
    Render a dropdown that lets the user choose a project.

    Parameters
    ----------
    all_projects : dict
        Dictionary of:
            project_key -> imported project config module

        Example:
            {
                "example_project": <module ...>,
                "finance_project": <module ...>,
            }

    Returns
    -------
    str | None
        The selected project key, or None if no projects are available.

    Notes
    -----
    This component only returns the internal project key.
    It does not do any loading, validation, or backend work.
    """

    # Convert dict keys into a list for display in the dropdown.
    project_keys = list(all_projects.keys())

    # If no projects are registered, show a warning and stop.
    if not project_keys:
        st.warning("No projects are currently registered.")
        return None

    # Render a selectbox and return the selected internal project key.
    selected_project = st.selectbox(
        label="Select Project",
        options=project_keys,
        help="Choose which project configuration you want to work with.",
    )

    return selected_project