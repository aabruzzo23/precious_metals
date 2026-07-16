"""
Pipeline DAG diagram as Dash components.

The Streamlit version (core/dag.py::build_dag_html) has to emit an HTML string,
because st.markdown(unsafe_allow_html=True) is the only way to draw custom
markup there. Dash has no such constraint, so this builds the same diagram out
of real components instead.

That is worth doing rather than reusing the HTML string: rendering it would mean
routing markup through dcc.Markdown(dangerously_allow_html=True), which both
opens an injection path and is unreliable for the <style> block. Components let
React escape node labels, and the styling lives in assets/curio.css.

The layout math (which node sits in which layer) is shared with Streamlit via
core.dag — only the rendering differs.
"""

from __future__ import annotations

from dash import html

from core.dag import build_dag_layers, get_raw_inputs


def _node(label: str, kind: str, deps: list[str] | None = None) -> html.Div:
    children: list = [label]
    if deps:
        children.append(
            html.Div(f"depends on: {', '.join(deps)}", className="dag-deps")
        )
    return html.Div(children, className=f"dag-node dag-node-{kind}")


def _connector() -> html.Div:
    return html.Div(html.Div(className="dag-arrow"), className="dag-connector")


def dag_diagram(project_module) -> html.Div | None:
    """
    Build the pipeline DAG diagram.

    Returns None when the project defines no pipelines, matching
    core.dag.build_dag_html's empty-string behavior.
    """
    pipelines = getattr(project_module, "TRANSFORMATION_PIPELINES", {})
    if not pipelines:
        return None

    layers, edges = build_dag_layers(pipelines)
    raw_inputs = get_raw_inputs(pipelines)

    children: list = []

    if raw_inputs:
        children.append(html.Div("Raw Tables", className="dag-layer-label"))
        children.append(
            html.Div([_node(r, "raw") for r in raw_inputs], className="dag-layer")
        )
        children.append(_connector())

    for layer_idx, layer_nodes in enumerate(layers):
        children.append(html.Div(f"Layer {layer_idx + 1}", className="dag-layer-label"))
        children.append(
            html.Div(
                [_node(n, "pipeline", edges.get(n, [])) for n in layer_nodes],
                className="dag-layer",
            )
        )
        if layer_idx < len(layers) - 1:
            children.append(_connector())

    return html.Div(children, className="dag-container")
