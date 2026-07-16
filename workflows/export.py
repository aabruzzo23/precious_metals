"""
Export Data workflow.

Provides dataset preview and download (CSV or Excel) for
tables listed in the project's EXPORTABLE_ASSETS config.
"""

import streamlit as st

from services.security_management import SecurityManagement
from services.data_registry import DataRegistry
from components.exporter import render_export_view
from components.messages import show_warning


def run_export_data_workflow(
    security: SecurityManagement,
    data_registry: DataRegistry,
    selected_project_name: str,
    project_module,
):
    """
    Execute the 'Export Data' workflow.
    """
    st.subheader(f"Export Data: {project_module.DISPLAY_NAME}")

    if not security.can_run_task(selected_project_name, "Export Data"):
        st.error("Export workflow is not permitted for this project.")
        st.stop()

    exportable_assets = getattr(project_module, "EXPORTABLE_ASSETS", [])

    if not exportable_assets:
        show_warning("No exportable datasets are configured for this project.")
        return

    render_export_view(
        security=security,
        selected_project_name=selected_project_name,
        project_module=project_module,
        data_registry=data_registry,
    )
