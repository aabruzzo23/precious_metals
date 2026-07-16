# ---------------------------------------------------------
# components/action_buttons.py
# ---------------------------------------------------------
"""
Purpose:
    Reusable action button helpers.

Why this file exists:
    Keeps button creation and labeling a little more standardized.
"""

import streamlit as st


def save_button(label: str = "Save") -> bool:
    """
    Render a standard save button.

    Returns
    -------
    bool
        True if clicked, else False.
    """
    return st.button(label)


def run_pipeline_button(label: str = "Run Pipelines") -> bool:
    """
    Render a standard pipeline run button.

    Returns
    -------
    bool
        True if clicked, else False.
    """
    return st.button(label)


def refresh_button(label: str = "Refresh") -> bool:
    """
    Render a standard refresh button.
    """
    return st.button(label)