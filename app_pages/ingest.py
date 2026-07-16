"""Ingest Data page."""

import streamlit as st
from app_pages.context import get_page_context
from workflows.ingest import run_ingest_data_workflow


def page():
    security, data_registry, _, project_name, project_module = get_page_context()

    if not project_module:
        st.info("Select a project from the sidebar to begin.")
        return

    run_ingest_data_workflow(
        security=security,
        data_registry=data_registry,
        selected_project_name=project_name,
        project_module=project_module,
    )
