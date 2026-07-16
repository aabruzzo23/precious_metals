"""
dash_main.py

Dash entrypoint for Curio. The Streamlit entrypoint (main_app.py) still works
and is unchanged — both UIs run against the same services/ and data_access/
layers while the conversion is in progress.

Run:
    python dash_main.py              # http://127.0.0.1:8050

Compared to main_app.py, this file does almost nothing. Streamlit's entrypoint
had to own page config, service caching, the environment guard, sidebar project
selection, the password gate, and navigation registration, because that was the
only place they could run. Here those responsibilities live where they belong:

    dash_app/server.py    — app + session config
    dash_app/services.py  — service caching
    dash_app/layout.py    — shell, env guard, project selection, auth gate
    dash_app/pages/       — self-registering pages
"""

from __future__ import annotations

import logging

from dash_app.layout import serve_layout
from dash_app.server import app, server  # noqa: F401 — `server` is the WSGI entrypoint
from settings import settings

# A callable, not a value: re-evaluated per page load so the environment guard
# and project list reflect current state rather than import-time state.
app.layout = serve_layout

logger = logging.getLogger(__name__)


if __name__ == "__main__":
    logger.info("Starting Curio (Dash) in %s", settings.app_env)
    app.run(
        host="127.0.0.1",
        port=8050,
        # Never leave the reloader/debugger exposed outside dev — the Werkzeug
        # debugger allows arbitrary code execution.
        debug=settings.is_dev,
    )
