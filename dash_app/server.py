"""
Flask + Dash application object.

Streamlit equivalent: the st.set_page_config / configure_logging / st.navigation
scaffolding at the top of main_app.py.

The Dash app is deliberately constructed around an explicit Flask server rather
than letting Dash create one implicitly. dash_app/auth.py needs the Flask
session to hold project auth state, and that requires a configured secret key
and cookie policy — see the module docstring there for why the session, and not
a dcc.Store, is the right home for it.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import dash
from flask import Flask

from core.logging_config import configure_logging
from settings import settings

configure_logging()

_REPO_ROOT = Path(__file__).resolve().parent.parent

server = Flask(__name__)

# Signs the session cookie. In dev this may be an ephemeral generated value;
# staging/prod require CURIO_SECRET_KEY to be set, which
# SecurityManagement.validate_environment_safety() enforces at startup.
server.secret_key = settings.get_or_create_secret_key()

server.config.update(
    # The session cookie is auth state, never read by our own JS.
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Only send the cookie over HTTPS where HTTPS is actually expected; forcing
    # this in dev would silently break auth on http://localhost.
    SESSION_COOKIE_SECURE=settings.is_production_like,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)

app = dash.Dash(
    __name__,
    server=server,
    use_pages=True,
    pages_folder="pages",
    assets_folder=str(_REPO_ROOT / "assets"),
    title="Curio",
    update_title=None,
    suppress_callback_exceptions=True,
)
