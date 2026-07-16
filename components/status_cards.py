# -----------------------------------------------------------------
# components/status_cards.py
# -----------------------------------------------------------------
"""
Purpose:
    Render small dashboard summary cards near the top of the page.
"""
# -----------------------------------------------------------------

import streamlit as st


def _render_card(label: str, value: str) -> None:
    """
    Render one small metric/status card.
    """
    st.markdown(
        f"""
        <div style="
            padding: 1rem;
            border-radius: 14px;
            background: rgba(255,255,255,0.04);
            border: 1px solid rgba(255,255,255,0.08);
            margin-bottom: 1rem;
        ">
            <div style="
                font-size: 0.78rem;
                text-transform: uppercase;
                letter-spacing: 0.05em;
                color: #94a3b8;
                margin-bottom: 0.35rem;
            ">
                {label}
            </div>
            <div style="
                font-size: 1.05rem;
                font-weight: 700;
                color: #f8fafc;
            ">
                {value}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status_cards(project_module, selected_task) -> None:
    """
    Render a top row of status/summary cards.
    """
    col1, col2, col3 = st.columns(3)

    project_name = project_module.DISPLAY_NAME if project_module else "Not Selected"
    schema_name = project_module.SCHEMA_NAME if project_module else "N/A"
    task_name = selected_task or "Not Selected"
    pipeline_count = (
        str(len(project_module.TRANSFORMATION_PIPELINES))
        if project_module
        else "0"
    )

    with col1:
        _render_card("Project", project_name)

    with col2:
        _render_card("Task", task_name)

    with col3:
        _render_card("Pipelines", pipeline_count)

    # # Optional second row for schema if you want a little more context.
    # with st.container():
    #     _render_card("Schema", schema_name)

