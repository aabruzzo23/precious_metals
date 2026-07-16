"""
Sync Data workflow.

Runs all transformation pipelines defined in the project config.
The pipeline runner resolves execution order via topological sort
(DAG) and handles multi-table output from transform functions.

Includes a visual DAG diagram showing pipeline layers and dependencies.
"""

from __future__ import annotations

import streamlit as st

from core.dag import build_dag_html
from services.security_management import SecurityManagement
from services.pipeline_runner import PipelineRunner
from components.messages import show_success, show_error, show_warning, show_info


# ---------------------------------------------------------
# DAG Visualization
# ---------------------------------------------------------

def _render_dag_diagram(project_module) -> None:
    """
    Render a visual DAG diagram of the project's transformation pipelines.

    The layout and HTML now live in core/dag.py so the Dash UI renders an
    identical diagram from the same code. This function is just the Streamlit
    sink for it.
    """
    html_str = build_dag_html(project_module, include_css=True)
    if not html_str:
        return
    st.markdown(html_str, unsafe_allow_html=True)


# ---------------------------------------------------------
# Main workflow
# ---------------------------------------------------------

def run_sync_data_workflow(
    security: SecurityManagement,
    pipeline_runner: PipelineRunner,
    selected_project_name: str,
    project_module,
):
    """
    Execute the 'Sync Data' workflow.

    Flow:
        1. Render visual DAG diagram
        2. Build a topologically sorted execution plan
        3. Execute pipelines using the shared runner
    """
    st.subheader("Sync Data")

    if not security.can_run_task(selected_project_name, "Sync Data"):
        st.error("Pipeline execution is not permitted for this project.")
        st.stop()

    # Render the DAG visualization.
    pipelines = getattr(project_module, "TRANSFORMATION_PIPELINES", {})

    if not pipelines:
        show_warning("No pipelines are defined for this project.")
        return

    st.caption(f"{len(pipelines)} pipeline(s) configured")

    _render_dag_diagram(project_module)

    # Run button.
    if st.button("Run Pipelines"):
        try:
            target_asset_ids = list(pipelines.keys())

            build_plan = pipeline_runner.get_build_plan(
                target_asset_ids=target_asset_ids
            )

            if not build_plan:
                show_info("No pipeline work was scheduled.")
                return

            # Show execution order.
            with st.expander("Execution order"):
                for i, asset_id in enumerate(build_plan, 1):
                    st.caption(f"**{i}.** {asset_id}")

            with st.spinner("Running pipelines..."):
                pipeline_runner.execute_build_plan(build_plan)

            # Point the status card at the last pipeline output.
            st.session_state["selected_dataset"] = build_plan[-1]

            show_success("All pipelines executed successfully.")

        except Exception as exc:
            show_error(exc)
