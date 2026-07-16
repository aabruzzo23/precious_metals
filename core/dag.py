"""
Pipeline DAG layout and rendering — UI-framework agnostic.

Extracted from workflows/sync.py so both the Streamlit and Dash UIs can
share one implementation. Nothing in this module imports a UI framework:
it takes a project config module and returns plain data or an HTML string.
"""

from __future__ import annotations

from collections import defaultdict


def build_dag_layers(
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


def get_raw_inputs(pipelines: dict) -> list[str]:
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


DAG_CSS = """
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
"""


def build_dag_html(project_module, include_css: bool = True) -> str:
    """
    Build the pipeline DAG diagram as an HTML string.

    Returns an empty string when the project defines no pipelines, so callers
    can render the result unconditionally.

    Parameters
    ----------
    project_module
        Imported project config module.
    include_css
        Whether to prepend the <style> block. Streamlit needs it inline on every
        render; Dash injects the stylesheet once at app level and passes False.
    """
    pipelines = getattr(project_module, "TRANSFORMATION_PIPELINES", {})
    if not pipelines:
        return ""

    layers, edges = build_dag_layers(pipelines)
    raw_inputs = get_raw_inputs(pipelines)

    html_parts: list[str] = []

    if include_css:
        html_parts.append(DAG_CSS)

    html_parts.append('<div class="dag-container">')

    # Raw inputs layer.
    if raw_inputs:
        html_parts.append('<div class="dag-layer-label">Raw Tables</div>')
        html_parts.append('<div class="dag-layer">')
        for raw in raw_inputs:
            html_parts.append(f'<div class="dag-node dag-node-raw">{raw}</div>')
        html_parts.append("</div>")
        html_parts.append('<div class="dag-connector"><div class="dag-arrow"></div></div>')

    # Pipeline layers.
    for layer_idx, layer_nodes in enumerate(layers):
        html_parts.append(f'<div class="dag-layer-label">Layer {layer_idx + 1}</div>')
        html_parts.append('<div class="dag-layer">')
        for node in layer_nodes:
            upstream = edges.get(node, [])
            deps_text = ""
            if upstream:
                deps_text = (
                    f'<div class="dag-deps">depends on: {", ".join(upstream)}</div>'
                )
            html_parts.append(
                f'<div class="dag-node dag-node-pipeline">{node}{deps_text}</div>'
            )
        html_parts.append("</div>")

        if layer_idx < len(layers) - 1:
            html_parts.append('<div class="dag-connector"><div class="dag-arrow"></div></div>')

    html_parts.append("</div>")

    return "".join(html_parts)
