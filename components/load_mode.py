# ---------------------------------------------------------
# components/load_mode.py
# ---------------------------------------------------------

"""
Purpose:
    Reusable dropdown for selecting how data should be written to the database.

Why this file exists:
    Load mode is a UI concern in the upload flow.
    Keeping it separate makes the uploader component cleaner and easier to maintain.
"""

import streamlit as st


def load_mode_component(default_index: int = 1) -> str:
    """
    Render a load mode selector.

    Parameters
    ----------
    default_index : int
        Which option should be selected by default.

        Current options:
            0 -> fail
            1 -> truncate_append
            2 -> append
            3 -> replace

    Returns
    -------
    str
        Selected load mode string.
    """

    load_modes = [
        "fail",
        "truncate_append",
        "append",
        "replace",
    ]

    selected_load_mode = st.selectbox(
        label="Load Mode",
        options=load_modes,
        index=default_index,
        help=(
            "Choose how the uploaded data should be written to the destination table. "
            "'truncate_append' clears existing rows first, then inserts the new rows."
        ),
    )

    return selected_load_mode