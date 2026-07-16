# -----------------------------------------------------------------
# components/theme.py
# -----------------------------------------------------------------
"""
Purpose:
    Shared visual styling for the Streamlit application.

Why this file exists:
    Keeps CSS and visual helpers out of main_app.py.

What this version does:
    - Preserves your dark teal product-style theme
    - Makes status cards visually match the app header
    - Creates one shared "gradient surface" style language
    - Adds hover polish for cards
    - Keeps the rendering helpers centralized
"""

import streamlit as st


def apply_theme() -> None:
    """
    Inject global CSS styling for the app.

    Important:
        This must run near the top of main_app.py before the UI is rendered,
        otherwise the custom classes may not appear correctly when the page loads.
    """
    st.markdown(
        """
        <style>
        /* ---------------------------------------------------------
           GLOBAL APP SHELL
        --------------------------------------------------------- */
        .stApp {
            background:
                radial-gradient(circle at top left, rgba(13,148,136,0.07), transparent 25%),
                radial-gradient(circle at bottom right, rgba(20,184,166,0.05), transparent 20%),
                linear-gradient(180deg, #060d18 0%, #080f1e 100%);
            color: #e5edf7;
        }

        .block-container {
            max-width: 1680px;
            padding-top: 2rem;
            padding-bottom: 2.5rem;
            padding-left: 2.25rem;
            padding-right: 2.25rem;
        }

        [data-testid="stAppViewContainer"] .main {
            background: transparent;
        }

        [data-testid="stAppViewContainer"] .block-container {
            background:
                linear-gradient(180deg, #0d4f4a 0%, #0a3d3a 60%, #082e2b 100%);
            border-radius: 22px;
            margin-top: 1.25rem;
            box-shadow:
                0 10px 30px rgba(0,0,0,0.30),
                inset 0 1px 0 rgba(255,255,255,0.03);
        }

        /* ---------------------------------------------------------
           TYPOGRAPHY
        --------------------------------------------------------- */
        h1, h2, h3, h4 {
            color: #f8fbff;
            letter-spacing: -0.02em;
        }

        p, label, div, span {
            color: #d8e2f0;
        }

        /* ---------------------------------------------------------
           SIDEBAR
        --------------------------------------------------------- */
        [data-testid="stSidebar"] {
            background:
                linear-gradient(180deg, #0d4f4a 0%, #0a3d3a 40%, #082e2b 100%);
            border-right: 1px solid rgba(20,184,166,0.15);
        }

        [data-testid="stSidebar"] .block-container {
            padding-top: 1.5rem;
            padding-left: 1rem;
            padding-right: 1rem;
        }

        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3 {
            color: #f0fafa;
        }

        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] div,
        [data-testid="stSidebar"] span {
            color: #caf0ee;
        }

        [data-testid="stSidebar"] div[data-baseweb="select"] > div,
        [data-testid="stSidebar"] div[data-baseweb="input"] > div {
            background-color: rgba(0,0,0,0.20) !important;
            border: 1px solid rgba(255,255,255,0.12) !important;
        }

        [data-testid="stSidebar"] div[data-baseweb="select"] * {
            color: #f0fafa !important;
        }

        [data-testid="stSidebar"] div.stButton > button {
            background:
                linear-gradient(180deg, rgba(0,0,0,0.22), rgba(0,0,0,0.32));
            border: 1px solid rgba(255,255,255,0.12);
            color: #f0fafa;
        }

        /* ---------------------------------------------------------
           SHARED GRADIENT SURFACE
           This is the visual system used by:
           - app header
           - status cards
           - panel cards
        --------------------------------------------------------- */
        .gradient-surface {
            position: relative;
            overflow: hidden;
            background:
                linear-gradient(
                    135deg,
                    rgba(13,148,136,0.20),
                    rgba(8,15,30,0.96) 55%,
                    rgba(20,184,166,0.10)
                );
            border: 1px solid rgba(20,184,166,0.10);
            box-shadow:
                0 10px 30px rgba(0,0,0,0.30),
                inset 0 1px 0 rgba(255,255,255,0.03);
        }

        .gradient-surface::after {
            content: "";
            position: absolute;
            inset: 0;
            background: linear-gradient(
                90deg,
                transparent,
                rgba(255,255,255,0.03),
                transparent
            );
            pointer-events: none;
        }

        /* ---------------------------------------------------------
           HEADER
        --------------------------------------------------------- */
        .app-header {
            position: relative;
            overflow: hidden;
            padding: 1.6rem 1.8rem;
            border-radius: 22px;
            background:
                linear-gradient(
                    135deg,
                    rgba(13,148,136,0.20),
                    rgba(8,15,30,0.96) 55%,
                    rgba(20,184,166,0.10)
                );
            border: 1px solid rgba(20,184,166,0.10);
            box-shadow:
                0 10px 30px rgba(0,0,0,0.30),
                inset 0 1px 0 rgba(255,255,255,0.03);
            margin-top: 0.35rem;
            margin-bottom: 0.65rem;
        }

        .app-header::after {
            content: "";
            position: absolute;
            inset: 0;
            background: linear-gradient(
                90deg,
                transparent,
                rgba(255,255,255,0.03),
                transparent
            );
            pointer-events: none;
        }

        .app-header-title {
            font-size: 2.15rem;
            font-weight: 800;
            color: #f8fbff;
            line-height: 1.1;
            text-align: center;
            margin-bottom: 0.35rem;
            letter-spacing: -0.03em;
            position: relative;
            z-index: 1;
        }

        .app-header-subtitle {
            font-size: 1rem;
            color: #d1ddef;
            text-align: center;
            max-width: 900px;
            margin: 0 auto;
            position: relative;
            z-index: 1;
        }

        /* ---------------------------------------------------------
           PANEL CARD
        --------------------------------------------------------- */
        .panel-card {
            position: relative;
            overflow: hidden;
            background:
                linear-gradient(
                    135deg,
                    rgba(13,148,136,0.20),
                    rgba(8,15,30,0.96) 55%,
                    rgba(20,184,166,0.10)
                );
            border: 1px solid rgba(20,184,166,0.10);
            border-radius: 18px;
            padding: 1rem 1.1rem;
            box-shadow:
                0 10px 30px rgba(0,0,0,0.30),
                inset 0 1px 0 rgba(255,255,255,0.03);
            transition: all 0.18s ease;
        }

        .panel-card::after {
            content: "";
            position: absolute;
            inset: 0;
            background: linear-gradient(
                90deg,
                transparent,
                rgba(255,255,255,0.03),
                transparent
            );
            pointer-events: none;
        }

        .panel-card:hover {
            transform: translateY(-2px);
            border-color: rgba(94,234,212,0.45);
            box-shadow:
                0 12px 30px rgba(0,0,0,0.35),
                0 0 0 1px rgba(20,184,166,0.08);
        }

        /* ---------------------------------------------------------
           STATUS CARD
           Matches header styling intentionally
        --------------------------------------------------------- */
        .status-card {
            position: relative;
            overflow: hidden;

            display: flex;
            flex-direction: column;
            justify-content: center;

            background: rgba(15, 25, 45, 0.75);

            border: 1px solid rgba(255,255,255,0.06);
            border-top: 2px solid rgba(20,184,166,0.45); /* 👈 subtle accent */

            border-radius: 14px;

            padding: 0.95rem 1rem;
            min-height: 94px;

            box-shadow:
                0 6px 16px rgba(0,0,0,0.25);

            transition: all 0.18s ease;
        }

        .status-card::after {
            content: "";
            position: absolute;
            inset: 0;
            background: linear-gradient(
                90deg,
                transparent,
                rgba(255,255,255,0.03),
                transparent
            );
            pointer-events: none;
        }

        .status-card-label {
            font-size: 1.1rem;
            font-weight: 700;
            text-transform: uppercase;
            text-align: center;
            letter-spacing: 0.08em;
            color: #d1ddef;
            margin-bottom: 0.40rem;
            position: relative;
            z-index: 1;
        }

        .status-card-value {
            font-size: 1.05rem;
            font-weight: 700;
            text-align: center;
            color: #f8fbff;
            line-height: 1.2;
            position: relative;
            z-index: 1;
        }

        /* Optional compact number emphasis */
        .status-card-value--large {
            font-size: 1.35rem;
            font-weight: 800;
        }

        /* ---------------------------------------------------------
           INPUTS
        --------------------------------------------------------- */
        div[data-baseweb="select"] > div,
        div[data-baseweb="input"] > div {
            background-color: rgba(255,255,255,0.04) !important;
            border: 1px solid rgba(255,255,255,0.07) !important;
            border-radius: 12px !important;
        }

        div[data-baseweb="select"] * {
            color: #ecf3fb !important;
        }

        /* ---------------------------------------------------------
           BUTTONS
        --------------------------------------------------------- */
        div.stButton > button {
            width: 100%;
            min-height: 2.9rem;
            border-radius: 12px;
            border: 1px solid rgba(20,184,166,0.30);
            background:
                linear-gradient(180deg, rgba(13,148,136,0.55), rgba(10,110,100,0.35));
            color: #f8fbff;
            font-weight: 700;
            transition: all 0.18s ease;
        }

        div.stButton > button:hover {
            border-color: rgba(94,234,212,0.60);
            box-shadow: 0 0 0 4px rgba(20,184,166,0.12);
            transform: translateY(-1px);
        }

        /* ---------------------------------------------------------
           DATAFRAMES
        --------------------------------------------------------- */
        div[data-testid="stDataFrame"] {
            border: 1px solid rgba(255,255,255,0.06);
            border-radius: 16px;
            overflow: hidden;
            background: rgba(0,0,0,0.35);
        }

        /* ---------------------------------------------------------
           SECTION SHELL
        --------------------------------------------------------- */
        .section-shell {
            background: rgba(0,0,0,0.28);
            border: 1px solid rgba(255,255,255,0.06);
            border-radius: 20px;
            padding: 1.25rem 1.35rem;
            margin-bottom: 1.2rem;
            backdrop-filter: blur(6px);
            box-shadow:
                0 6px 20px rgba(0,0,0,0.25),
                inset 0 1px 0 rgba(255,255,255,0.03);
            transition: all 0.18s ease;
        }

        /* ---------------------------------------------------------
           SECTION TITLE DIVIDER
        --------------------------------------------------------- */
        .section-title {
            position: relative;
            padding-bottom: 0.4rem;
        }

        .section-title::after {
            content: "";
            position: absolute;
            left: 0;
            bottom: 0;
            width: 40px;
            height: 2px;
            background: rgba(20,184,166,0.6);
            border-radius: 2px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str) -> None:
    """
    Render the branded page header.
    """
    st.markdown(
        f"""
        <div class="app-header">
            <div class="app-header-title">{title}</div>
            <div class="app-header-subtitle">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status_card(label: str, value: str, large_value: bool = False) -> None:
    """
    Render one status card.

    Args:
        label:
            Small uppercase label shown at the top of the card.

        value:
            Main displayed value.

        large_value:
            If True, applies a slightly larger value style.
    """
    value_class = "status-card-value status-card-value--large" if large_value else "status-card-value"

    st.markdown(
        f"""
        <div class="status-card">
            <div class="status-card-label">{label}</div>
            <div class="{value_class}">{value}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )