"""
main_app.py

Purpose:
    Main Streamlit entrypoint for the generic multi-project data platform.
    This is the one entry file that has to register all pages in the app.

What this file is responsible for:
    - page config and theme
    - shared service initialization (cached)
    - environment safety validation
    - sidebar project selection and password authentication
    (picking which project is active before pages can render proj-spec. content)
    - multi-page navigation via st.navigation

What this file is NOT responsible for:
    - workflow logic (lives in workflows/)
    - page content (lives in pages/)
    - project configs (lives in projects/)
    - pipeline logic (lives in projects/*/transforms.py)

Architecture role:
    UI -> Security -> Services -> Data Access -> Database
"""

import streamlit as st

from settings import settings
from project_discovery import ALL_PROJECTS

from services.security_management import SecurityManagement
from services.data_registry import DataRegistry
from services.pipeline_runner import PipelineRunner

from components.project_selector import project_selector_component
from components.theme import apply_theme, render_page_header
from components.messages import show_info
from components.auth import (
    ensure_project_password_authentication,
    reset_project_auth_on_change,
)

from app_pages.dashboard import page as dashboard_page
from app_pages.ingest import page as ingest_page
from app_pages.sync import page as sync_page
from app_pages.edit import page as edit_page
from app_pages.export import page as export_page

from core.logging_config import configure_logging

configure_logging()


# =========================================================
# STREAMLIT PAGE CONFIG
# =========================================================
st.set_page_config(
    page_title="Curio",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)


# =========================================================
# SHARED SERVICE INITIALIZATION
# =========================================================
@st.cache_resource
def get_shared_services():
    """Build and cache shared service objects."""
    security = SecurityManagement(all_projects=ALL_PROJECTS)
    data_registry = DataRegistry(all_projects=ALL_PROJECTS)
    pipeline_runner = PipelineRunner(all_projects=ALL_PROJECTS)
    return security, data_registry, pipeline_runner


# =========================================================
# SESSION STATE
# =========================================================
def initialize_session_state():
    if "selected_project_name" not in st.session_state:
        st.session_state["selected_project_name"] = None
    if "previous_project_name" not in st.session_state:
        st.session_state["previous_project_name"] = None
    if "project_auth_status" not in st.session_state:
        st.session_state["project_auth_status"] = {}
    if "project_password_input" not in st.session_state:
        st.session_state["project_password_input"] = ""
    if "session_state_initialized" not in st.session_state:
        st.session_state["session_state_initialized"] = True


# =========================================================
# ENVIRONMENT GUARD
# =========================================================
def render_environment_guard(security: SecurityManagement):
    issues = security.validate_environment_safety()
    if issues:
        st.error("Environment configuration issues detected.")
        for issue in issues:
            st.error(issue)
        st.stop()


# =========================================================
# SIDEBAR PROJECT SELECTION
# =========================================================
def render_sidebar_project_selection(security: SecurityManagement):
    """
    Render project selector in the sidebar.
    Returns (selected_project_name, project_module) or (None, None).
    """
    selected_project_name = None
    project_module = None

    with st.sidebar:
        st.header("Project")

        selected_project_name = project_selector_component(ALL_PROJECTS)
        st.session_state["selected_project_name"] = selected_project_name

        if not selected_project_name:
            show_info("Please select a project.")
            return None, None

        if not security.can_access_project(selected_project_name):
            st.error("You are not authorized to access this project.")
            st.stop()

        project_module = ALL_PROJECTS[selected_project_name]
        st.caption(f"Schema: {project_module.SCHEMA_NAME}")

    return selected_project_name, project_module


# =========================================================
# MAIN
# =========================================================
def main():
    # Session state
    if "session_state_initialized" not in st.session_state:
        initialize_session_state()

    # Theme
    apply_theme()

    # Header
    render_page_header(
        title="Curio",
        subtitle="Config-driven ingestion, transformation, and export",
    )

    # Environment indicator
    if not settings.is_prod:
        st.caption(f"Environment: **{settings.app_env.upper()}**")

    # Services
    security, data_registry, pipeline_runner = get_shared_services()

    # Environment guard
    render_environment_guard(security)

    # Sidebar: project selection
    selected_project_name, project_module = (
        render_sidebar_project_selection(security)
    )

    if not selected_project_name or not project_module:
        st.info("Select a project from the sidebar to begin.")
        return

    # Auth reset on project change
    reset_project_auth_on_change(selected_project_name)

    # Password gate
    if not ensure_project_password_authentication(
        security=security,
        selected_project_name=selected_project_name,
        project_module=project_module,
    ):
        return

    # ---------------------------------------------------------
    # Multi-page navigation
    # ---------------------------------------------------------
    pages = {
        "Overview": [
            st.Page(dashboard_page, title="Dashboard", icon=":material/dashboard:", default=True, url_path="dashboard"),
        ],
        "Data Operations": [
            st.Page(ingest_page, title="Ingest Data", icon=":material/upload:", url_path="ingest"),
            st.Page(sync_page, title="Sync Data", icon=":material/sync:", url_path="sync"),
            st.Page(edit_page, title="Edit Data", icon=":material/edit:", url_path="edit"),
            st.Page(export_page, title="Export Data", icon=":material/download:", url_path="export"),
        ],
    }

    nav = st.navigation(pages)
    nav.run()


if __name__ == "__main__":
    main()
