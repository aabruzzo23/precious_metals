"""
Dash UI for Curio.

Mirrors the Streamlit UI in app_pages/ + components/ while the conversion is in
progress. Both UIs sit on the same services/, data_access/, and transforms/
layers — no business logic lives here.

Layout:
    server.py    — Flask + Dash app object, session config
    services.py  — process-wide cached service singletons
    auth.py      — project password gate, backed by the Flask session
    theme.py     — CSS and shared visual helpers
    pages/       — one module per page, each registering its own callbacks
"""
