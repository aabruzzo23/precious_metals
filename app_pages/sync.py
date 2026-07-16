"""Sync Data page."""

import streamlit as st
from app_pages.context import get_page_context
from workflows.sync import run_sync_data_workflow


def page():
    security, _, pipeline_runner, project_name, project_module = get_page_context()

    if not project_module:
        st.info("Select a project from the sidebar to begin.")
        return

    run_sync_data_workflow(
        security=security,
        pipeline_runner=pipeline_runner,
        selected_project_name=project_name,
        project_module=project_module,
    )
