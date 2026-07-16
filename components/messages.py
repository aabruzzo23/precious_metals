# ---------------------------------------------------------
# components/messages.py
# ---------------------------------------------------------

"""
Purpose:
    Shared wrappers for consistent UI messages.

Why this file exists:
    Instead of scattering st.success / st.error / st.warning everywhere,
    you can centralize small helper functions for consistent messaging style.
"""

import streamlit as st


def show_success(message: str) -> None:
    """
    Display a success message in the UI.
    """
    st.success(message)


def show_error(error: Exception | str) -> None:
    """
    Display an error message in the UI.

    Parameters
    ----------
    error : Exception | str
        Can accept either an actual exception object or a plain string.
    """
    st.error(str(error))


def show_warning(message: str) -> None:
    """
    Display a warning message in the UI.
    """
    st.warning(message)


def show_info(message: str) -> None:
    """
    Display an informational message in the UI.
    """
    st.info(message)