# ---------------------------------------------------------
# components/task_selector.py
# ---------------------------------------------------------
"""

Purpose:
    Reusable dropdown for selecting a task within the chosen project.

Examples of tasks:
    - Ingest Data
    - Sync Data
    - Edit Data
    - View Outputs

Why this file exists:
    The project decides which tasks are available,
    but the UI control that renders those tasks belongs here.
"""

import streamlit as st


def task_selector_component(available_tasks: list[str]) -> str | None:
    """
    Render a dropdown for task selection.

    Parameters
    ----------
    available_tasks : list[str]
        List of task labels supported by the selected project.

    Returns
    -------
    str | None
        Selected task label, or None if the list is empty.
    """

    # If the project has no tasks configured, show a message.
    if not available_tasks:
        st.info("No tasks are available for this project.")
        return None

    # Render selectbox and return selected task.
    selected_task = st.selectbox(
        label="Select Task",
        options=available_tasks,
        help="Choose what action you want to perform for the selected project.",
    )

    return selected_task