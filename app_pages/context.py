"""
Shared page context retrieval.

Every page calls get_page_context() to access the cached services
and the currently selected project module. This avoids duplicating
the service lookup logic across every page.
"""

import streamlit as st

from project_discovery import ALL_PROJECTS
from services.security_management import SecurityManagement
from services.data_registry import DataRegistry
from services.pipeline_runner import PipelineRunner


@st.cache_resource
def _get_shared_services():
    """Cached service instances — same as main_app.py."""
    security = SecurityManagement(all_projects=ALL_PROJECTS)
    data_registry = DataRegistry(all_projects=ALL_PROJECTS)
    pipeline_runner = PipelineRunner(all_projects=ALL_PROJECTS)
    return security, data_registry, pipeline_runner


def get_page_context():
    """
    Retrieve shared services and the active project module.

    Returns
    -------
    tuple
        (security, data_registry, pipeline_runner, project_name, project_module)
        project_module is None if no project is selected.
    """
    security, data_registry, pipeline_runner = _get_shared_services()
    project_name = st.session_state.get("selected_project_name")
    project_module = ALL_PROJECTS.get(project_name) if project_name else None
    return security, data_registry, pipeline_runner, project_name, project_module
