"""
Sync Data workflow.

Runs all transformation pipelines defined in the project config.
The pipeline runner resolves execution order via topological sort
(DAG) and handles multi-table output from transform functions.

Includes a visual DAG diagram showing pipeline layers and dependencies.
"""

from __future__ import annotations

from collections import defaultdict

import streamlit as st

from services.security_management import SecurityManagement
from services.pipeline_runner import PipelineRunner
from components.messages import show_success, show_error, show_warning, show_info


# ---------------------------------------------------------
# DAG Visualization
# ---------------------------------------------------------

def _build_dag_layers(
    pipelines: dict,
) -> tuple[list[list[str]], dict[str, list[str]]]:
    """
    Organize pipelines into layers based on dependencies.

    Returns (layers, edges) where:
        layers: list of lists — each inner list is a set of pipelines at that depth
        edges:  dict mapping each pipeline to its upstream pipeline dependencies
    """
    pipeline_keys = set(pipelines.keys())

    # Build edge map: pipeline -> list of upstream pipelines it depends on.
    edges: dict[str, list[str]] = {}
    for key, definition in pipelines.items():
        deps = definition.get("depends_on", [])
        upstream = [d for d in deps if d in pipeline_keys and d != key]
        edges[key] = upstream

    # Assign layers by depth (pipelines with no upstream deps = layer 0).
    assigned: dict[str, int] = {}
    max_iterations = len(pipeline_keys) + 1

    for _ in range(max_iterations):
        progress = False
        for key in pipeline_keys:
            if key in assigned:
                continue
            upstream = edges.get(key, [])
            if not upstream:
                assigned[key] = 0
                progress = True
            elif all(u in assigned for u in upstream):
                assigned[key] = max(assigned[u] for u in upstream) + 1
                progress = True
        if not progress:
            break

    # Handle any unassigned (shouldn't happen with valid DAG).
    for key in pipeline_keys:
        if key not in assigned:
            assigned[key] = 0

    # Group by layer.
    layer_map: dict[int, list[str]] = defaultdict(list)
    for key, depth in assigned.items():
        layer_map[depth].append(key)

    layers = [layer_map[i] for i in sorted(layer_map.keys())]

    return layers, edges


def _get_raw_inputs(pipelines: dict) -> list[str]:
    """
    Identify raw input tables — tables that appear in depends_on
    but are NOT pipeline outputs themselves.
    """
    pipeline_keys = set(pipelines.keys())
    all_deps = set()
    for definition in pipelines.values():
        for dep in definition.get("depends_on", []):
            if dep not in pipeline_keys:
                all_deps.add(dep)
    return sorted(all_deps)


def _render_dag_diagram(project_module) -> None:
    """
    Render a visual DAG diagram of the project's transformation pipelines.
    Uses HTML/CSS styled to match the app's dark teal theme.
    """
    pipelines = getattr(project_module, "TRANSFORMATION_PIPELINES", {})
    if not pipelines:
        return

    layers, edges = _build_dag_layers(pipelines)
    raw_inputs = _get_raw_inputs(pipelines)

    # Build HTML
    html_parts = []

    # Container
    html_parts.append("""
    <style>
        .dag-container {
            padding: 1.2rem;
            margin: 0.8rem 0 1.2rem 0;
        }
        .dag-layer {
            display: flex;
            justify-content: center;
            gap: 1rem;
            margin-bottom: 0.4rem;
        }
        .dag-layer-label {
            font-size: 0.7rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.1em;
            color: rgba(209,221,239,0.5);
            text-align: center;
            margin-bottom: 0.35rem;
        }
        .dag-node {
            position: relative;
            background: rgba(15, 25, 45, 0.75);
            border: 1px solid rgba(20,184,166,0.25);
            border-radius: 10px;
            padding: 0.55rem 1rem;
            font-size: 0.82rem;
            font-weight: 600;
            color: #f0fafa;
            text-align: center;
            min-width: 140px;
            transition: all 0.18s ease;
        }
        .dag-node:hover {
            border-color: rgba(94,234,212,0.6);
            box-shadow: 0 0 12px rgba(20,184,166,0.2);
            transform: translateY(-1px);
        }
        .dag-node-raw {
            background: rgba(15, 25, 45, 0.5);
            border-color: rgba(255,255,255,0.08);
            color: rgba(209,221,239,0.7);
            font-weight: 500;
            font-size: 0.78rem;
        }
        .dag-node-pipeline {
            border-top: 2px solid rgba(20,184,166,0.5);
        }
        .dag-connector {
            display: flex;
            justify-content: center;
            margin: 0.15rem 0;
        }
        .dag-arrow {
            width: 2px;
            height: 18px;
            background: linear-gradient(180deg, rgba(20,184,166,0.4), rgba(20,184,166,0.15));
            border-radius: 1px;
        }
        .dag-deps {
            font-size: 0.65rem;
            color: rgba(209,221,239,0.35);
            text-align: center;
            margin-top: 0.15rem;
        }
    </style>
    <div class="dag-container">
    """)

    # Raw inputs layer
    if raw_inputs:
        html_parts.append('<div class="dag-layer-label">Raw Tables</div>')
        html_parts.append('<div class="dag-layer">')
        for raw in raw_inputs:
            html_parts.append(
                f'<div class="dag-node dag-node-raw">{raw}</div>'
            )
        html_parts.append('</div>')

        # Connector
        html_parts.append('<div class="dag-connector"><div class="dag-arrow"></div></div>')

    # Pipeline layers
    for layer_idx, layer_nodes in enumerate(layers):
        label = f"Layer {layer_idx + 1}"
        html_parts.append(f'<div class="dag-layer-label">{label}</div>')
        html_parts.append('<div class="dag-layer">')
        for node in layer_nodes:
            upstream = edges.get(node, [])
            deps_text = ""
            if upstream:
                deps_text = f'<div class="dag-deps">depends on: {", ".join(upstream)}</div>'
            html_parts.append(
                f'<div class="dag-node dag-node-pipeline">{node}{deps_text}</div>'
            )
        html_parts.append('</div>')

        # Connector between layers (not after the last)
        if layer_idx < len(layers) - 1:
            html_parts.append('<div class="dag-connector"><div class="dag-arrow"></div></div>')

    html_parts.append('</div>')

    st.markdown("".join(html_parts), unsafe_allow_html=True)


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
