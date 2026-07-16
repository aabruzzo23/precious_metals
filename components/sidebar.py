# -----------------------------------------------------------------
# components/sidebar.py
# -----------------------------------------------------------------
"""
Purpose:
    Render the app sidebar controls.

Why this file exists:
    Keeps sidebar presentation logic separate from the main entrypoint.
"""
# -----------------------------------------------------------------

import streamlit as st

from components.project_selector import project_selector_component
from components.task_selector import task_selector_component


def render_sidebar(all_projects: dict):
    """
    Render sidebar controls and update session state.

    Returns
    -------
    tuple[str | None, str | None]
        selected_project_name, selected_task
    """
    with st.sidebar:
        st.header("Project & Task Management")
        st.caption("Select a project and choose an available workflow.")

        selected_project_name = project_selector_component(all_projects)
        st.session_state["selected_project_name"] = selected_project_name

        project_module = all_projects.get(selected_project_name)

        if project_module:
            selected_task = task_selector_component(project_module.AVAILABLE_TASKS)
            st.session_state["selected_task"] = selected_task

            st.markdown("---")
            st.markdown("### Project Summary")
            # st.write(f"**Project:** {project_module.DISPLAY_NAME}")
            st.write(f"**Schema:** `{project_module.SCHEMA_NAME}`")
            st.write(f"**Editable Datasets:** {len(project_module.USER_EDITABLE_DATASETS)}")
            st.write(f"**Pipelines:** {len(project_module.TRANSFORMATION_PIPELINES)}")
        else:
            st.session_state["selected_task"] = None
            st.info("Please select a project.")

    return st.session_state["selected_project_name"], st.session_state["selected_task"]