"""
Edit Data workflow.

Provides in-app editing of database tables with support for:
    - Row addition and deletion
    - Enrichment columns with validated dropdown selection
    - Change detection and schema validation before save
    - Session state management for the editing lifecycle
"""

import streamlit as st

from services.security_management import SecurityManagement
from services.data_registry import DataRegistry
from components.data_editor import data_editor_component
from components.messages import show_success, show_error, show_warning, show_info


def _clear_edit_session_state(dataset_name: str | None = None) -> None:
    """
    Clear all session state keys belonging to the edit data workflow.

    Also clears the data editor widget key so the next load session
    starts from a clean state rather than replaying prior edits.
    """
    for key in ("_edit_active", "_edit_df", "_edit_active_dataset"):
        st.session_state.pop(key, None)

    if dataset_name:
        st.session_state.pop(f"_editor_original_{dataset_name}", None)
        st.session_state.pop(f"_data_editor_widget_{dataset_name}", None)


def run_edit_data_workflow(
    security: SecurityManagement,
    data_registry: DataRegistry,
    selected_project_name: str,
    project_module,
):
    """
    Execute the 'Edit Data' workflow.

    Flow:
        1. User selects a dataset from the project's editable dataset list.
        2. User clicks 'Load Dataset for Editing'.
        3. DataFrame is fetched from the database and stored in session state.
        4. data_editor_component renders the editor with full add/delete support.
        5. When the user saves, the edited DataFrame is validated and persisted
           back to the database using load_mode="replace".
        6. Session state is cleared and the app reruns to reflect the new data.
    """
    st.subheader("Edit Data")

    # ---------------------------------------------------------
    # Post-save confirmation screen
    # ---------------------------------------------------------
    if st.session_state.get("_edit_message"):
        msg = st.session_state.get("_edit_message")
        if msg["type"] == "success":
            show_success(msg["text"])
        else:
            show_error(msg["text"])

        if st.button("Continue Editing"):
            st.session_state.pop("_edit_message", None)
            st.rerun()
        return

    # ---------------------------------------------------------
    # SECURITY: validate task access
    # ---------------------------------------------------------
    if not security.can_run_task(selected_project_name, "Edit Data"):
        st.error("Edit workflow is not permitted for this project.")
        st.stop()

    editable_datasets = project_module.USER_EDITABLE_DATASETS

    if not editable_datasets:
        show_warning("No editable datasets are configured for this project.")
        return

    # ---------------------------------------------------------
    # Dataset selector
    # Locked while an edit session is active to prevent mid-session switches.
    # ---------------------------------------------------------
    is_editing = st.session_state.get("_edit_active", False)

    selected_dataset = st.selectbox(
        "Select dataset to edit",
        options=editable_datasets,
        disabled=is_editing,
        help=(
            "Dataset selection is locked while an edit session is active. "
            "Click 'Discard & Stop' to switch datasets."
        ),
    )

    # If the dataset changed outside of an active session, clean up leftover state.
    if (
        not is_editing
        and st.session_state.get("_edit_active_dataset") != selected_dataset
    ):
        _clear_edit_session_state(
            dataset_name=st.session_state.get("_edit_active_dataset")
        )

    # Keep the status card "Last Updated" card pointing at the selected dataset.
    st.session_state["selected_dataset"] = selected_dataset

    # ---------------------------------------------------------
    # SECURITY: dataset edit permission
    # ---------------------------------------------------------
    if not security.can_upload_dataset(selected_project_name, selected_dataset):
        st.error("You are not allowed to edit this dataset.")
        st.stop()

    # ---------------------------------------------------------
    # PHASE 1: No active session — show Load button
    # ---------------------------------------------------------
    if not is_editing:
        if st.button("Load Dataset for Editing"):
            try:
                df = data_registry.get_asset(
                    schema_name=project_module.SCHEMA_NAME,
                    table_name=selected_dataset,
                )
                st.session_state["_edit_df"] = df
                st.session_state["_edit_active"] = True
                st.session_state["_edit_active_dataset"] = selected_dataset
                st.rerun()
            except Exception as exc:
                show_error(exc)
        return

    # ---------------------------------------------------------
    # PHASE 2: Edit session is active
    # ---------------------------------------------------------
    df = st.session_state.get("_edit_df")

    if df is None:
        show_warning("Edit session data is missing. Please reload the dataset.")
        _clear_edit_session_state(selected_dataset)
        st.rerun()
        return

    # Header row: session info + discard button
    col_info, col_discard = st.columns([4, 1])
    with col_info:
        st.caption(
            f"Editing: **{selected_dataset}** — "
            f"{len(df):,} rows · {len(df.columns)} columns loaded from database"
        )
    with col_discard:
        if st.button("Discard & Stop", use_container_width=True):
            _clear_edit_session_state(selected_dataset)
            show_info("Edit session discarded.")
            st.rerun()

    st.divider()

    # ---------------------------------------------------------
    # Data editor component
    # ---------------------------------------------------------
    schema = project_module.SCHEMA_MAP.get(selected_dataset, {})
    enrichment = getattr(project_module, "ENRICHMENT_COLUMNS", {}).get(
        selected_dataset, {}
    )
    dropdowns = getattr(project_module, "COLUMN_DROPDOWNS", {}).get(
        selected_dataset, {}
    )
    editable = getattr(project_module, "EDITABLE_COLUMNS", {}).get(
        selected_dataset, None
    )
    # The editor validates the key it is given; only the workflow knows which
    # column that is. None for a table with no MERGE_KEYS entry, which disables
    # the check rather than inventing a key to enforce.
    merge_key = getattr(project_module, "MERGE_KEYS", {}).get(selected_dataset)

    try:
        edited_df = data_editor_component(
            df=df,
            schema=schema,
            dataset_name=selected_dataset,
            enrichment_columns=enrichment or None,
            column_dropdowns=dropdowns or None,
            editable_columns=editable,
            merge_key=merge_key,
        )
    except Exception as exc:
        show_error(exc)
        return

    # ---------------------------------------------------------
    # Persist on confirmed save
    # ---------------------------------------------------------
    if edited_df is not None:
        try:
            with st.spinner(f"Saving changes to '{selected_dataset}'..."):
                data_registry.save_asset(
                    schema_name=project_module.SCHEMA_NAME,
                    table_name=selected_dataset,
                    df=edited_df,
                    load_mode="replace",
                )

            _clear_edit_session_state(selected_dataset)

            st.session_state["_edit_message"] = {
                "type": "success",
                "text": f"Changes saved to {project_module.SCHEMA_NAME}.{selected_dataset}.",
            }

            st.rerun()

        except Exception as exc:
            show_error(exc)
