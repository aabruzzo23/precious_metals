# Annotated Source Trace — `dash_app/server.py`

> Symbol-by-symbol trace of the Flask + Dash application object. Same format as the
> other `TRACE_*.md` files. Low-altitude companion to `DEVELOPER.md` §5 (the two
> front-ends) & §9 (deployment).

## Overview

`dash_app/server.py` builds the two objects the whole Dash UI hangs off:

- `server` — an explicit **Flask** app (the WSGI callable production serves).
- `app` — the **Dash** app wrapped around that Flask server.

It is the Dash counterpart to the `st.set_page_config` / `configure_logging` /
`st.navigation` scaffolding at the top of `main_app.py`. The defining decision here
is that the Flask server is **created explicitly, not implicitly**: Dash would happily
make its own Flask server, but `dash_app/auth.py` needs the **Flask session** (a
signed cookie) to hold project-auth state, and that requires a configured secret key
and cookie policy — which can only be set on a server you own.

The module runs top-to-bottom **once per process, at import** (imported by
`dash_main.py` line 27 and by any WSGI host).

---

# Section 1 — Module docstring (lines 1–12)

- **What:** states the file's role and the key architectural choice.
- **Why it matters:** it records *why* the Flask server is explicit — the session
  (not a `dcc.Store`) is the right home for auth state, because a `dcc.Store` lives
  in the browser and is forgeable, while a signed session cookie is not. The full
  reasoning lives in `dash_app/auth.py`'s docstring; this file is where the cookie
  policy that makes the session trustworthy is configured.

---

# Section 2 — Imports (lines 14–23)

## `from __future__ import annotations` — line 14

- Lazy annotations; standard header. (Same as elsewhere.)

## `from datetime import timedelta` — line 16

- **What:** duration type.
- **Used in:** `PERMANENT_SESSION_LIFETIME=timedelta(hours=8)` — line 43.

## `from pathlib import Path` — line 17

- **What:** filesystem path type.
- **Used in:** computing `_REPO_ROOT` (line 27) → the Dash `assets_folder` (line 51).

## `import dash` — line 19

- **What:** the Dash framework.
- **Used in:** `dash.Dash(...)` — line 46.

## `from flask import Flask` — line 20

- **What:** the Flask app class.
- **Used in:** `server = Flask(__name__)` — line 29.
- **Why explicit:** so we can set `secret_key` and the `SESSION_COOKIE_*` policy
  before handing the server to Dash.

## `from core.logging_config import configure_logging` — line 22

- **What:** the root-logger setup function (see `TRACE_main_app.md` §1).
- **Used at:** line 25 — called immediately at import.

## `from settings import settings` — line 23

- **What:** the config singleton (see `TRACE_settings.md`).
- **Used in:** `get_or_create_secret_key()` (line 34) and `is_production_like`
  (line 42).

---

# Section 3 — `configure_logging()` (line 25)

```python
configure_logging()
```

- **What:** configures the root logger from `APP_ENV` / `LOG_LEVEL`.
- **Why here — at import, before anything logs:** `server.py` is imported very early
  (it's what `dash_main.py` pulls in to get `app`), so calling it here means logging
  is set up before the Dash app, the pages, or any callback can emit a line. This is
  the Dash equivalent of `main_app.py` calling `configure_logging()` at its line 51.
- **Idempotent:** the `if not root.handlers` guard inside `configure_logging` makes a
  second call harmless.

---

# Section 4 — `_REPO_ROOT` (line 27)

```python
_REPO_ROOT = Path(__file__).resolve().parent.parent
```

- **What:** the absolute path of the repository root.
- **How:** `__file__` is `.../dash_app/server.py`; `.resolve()` makes it absolute;
  `.parent.parent` climbs `server.py → dash_app/ → repo root`.
- **Used in:** `assets_folder=str(_REPO_ROOT / "assets")` — line 51.
- **Why it matters:** the stylesheet lives at the **repo-root** `assets/` (shared
  with the app), not inside `dash_app/`. Computing an absolute path makes asset
  serving independent of the working directory the app is launched from.

---

# Section 5 — The Flask server (lines 29–44)

## `server = Flask(__name__)` — line 29

- **What:** the explicit Flask application.
- **Why:** the object Dash will wrap, and the **WSGI callable** production targets
  (`dash_app.server:server`).

## `server.secret_key = settings.get_or_create_secret_key()` — line 34

```python
server.secret_key = settings.get_or_create_secret_key()
```

- **What:** the key Flask uses to **sign the session cookie** (tamper-evident, so a
  forged cookie is rejected).
- **What the value is:** in dev, possibly an **ephemeral** generated key (a fresh
  `secrets.token_urlsafe(32)` per restart — see `TRACE_settings.md`); in
  staging/prod, `CURIO_SECRET_KEY` **must** be set, which
  `SecurityManagement.validate_environment_safety()` enforces at startup.
- **Consequence of the ephemeral dev key:** restarting the dev server invalidates
  existing sessions (everyone must re-unlock) — an acceptable dev annoyance, and the
  reason a persistent key is mandatory in prod.

## `server.config.update(...)` — lines 36–44

```python
server.config.update(
    SESSION_COOKIE_HTTPONLY=True,                       # line 38
    SESSION_COOKIE_SAMESITE="Lax",                      # line 39
    SESSION_COOKIE_SECURE=settings.is_production_like,  # line 42
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),      # line 43
)
```

| Setting | Value | Why |
|---|---|---|
| `SESSION_COOKIE_HTTPONLY` | `True` | The cookie is auth state, **never read by our own JS** — so hide it from JS entirely, blunting XSS cookie theft. |
| `SESSION_COOKIE_SAMESITE` | `"Lax"` | Don't send the auth cookie on cross-site requests — CSRF mitigation, while still allowing top-level navigations. |
| `SESSION_COOKIE_SECURE` | `settings.is_production_like` | Send the cookie **only over HTTPS** where HTTPS is expected. Forcing it in dev would silently break auth on `http://localhost`; hence gated on staging/prod. |
| `PERMANENT_SESSION_LIFETIME` | `timedelta(hours=8)` | A session (and its unlocks) expires after 8 hours — a workday — so an unlocked project doesn't stay unlocked forever. |

- **Why it matters:** these four lines are what make the Flask session a **trustworthy
  place for auth state**. Together with the signed `secret_key`, they're the reason
  `dash_app/auth.py` can store "is this project unlocked?" in the session instead of a
  browser-forgeable `dcc.Store`.
- **Trace map:**
  ```
  settings.is_production_like ─► SESSION_COOKIE_SECURE
  settings.get_or_create_secret_key() ─► server.secret_key (signs the cookie)
       └─ Flask session  ← read/written by dash_app/auth.py (project unlock state)
  ```

---

# Section 6 — The Dash app (lines 46–55)

```python
app = dash.Dash(
    __name__,
    server=server,                      # line 48
    use_pages=True,                     # line 49
    pages_folder="pages",               # line 50
    assets_folder=str(_REPO_ROOT / "assets"),  # line 51
    title="Curio",                     # line 52
    update_title=None,                  # line 53
    suppress_callback_exceptions=True,  # line 54
)
```

| Argument | Value | Meaning |
|---|---|---|
| `server` | `server` | Wrap **our** Flask app rather than let Dash create one — the whole reason this file exists. |
| `use_pages` | `True` | Enable Dash Pages: modules under `pages_folder` self-register via `dash.register_page`. |
| `pages_folder` | `"pages"` | Auto-discover pages from `dash_app/pages/` (dashboard · ingest · edit · export). |
| `assets_folder` | `str(_REPO_ROOT / "assets")` | Serve CSS/static from the **repo-root** `assets/` (the design-token stylesheet), not `dash_app/assets/`. |
| `title` | `"Curio"` | Browser tab title (base). |
| `update_title` | `None` | Suppress the default "Updating..." title flicker on every callback — keep the tab title stable. |
| `suppress_callback_exceptions` | `True` | Allow callbacks that reference components not present in the *initial* layout — required because `serve_layout` builds the tree per request and pages inject their own components. **Its consequence:** the shell can hide pages, but their callbacks still fire, so **every data callback re-checks authorization itself** (`auth.authorized_project`). |

- **Why `suppress_callback_exceptions=True` matters most:** it's a correctness/security
  hinge. Because Dash no longer errors on "unknown component" callbacks, a page's
  callbacks can run even when the shell gate is hiding that page — so authorization
  cannot live only in the shell; it must be re-verified inside each callback. This is
  the Dash analogue of `main_app.py`'s funnel re-proving access on every rerun.
- **Trace map:**
  ```
  dash.Dash(server=server, use_pages=True, pages_folder="pages", ...)
   └─ app  → dash_main.py (app.layout = serve_layout; app.run)
        ├─ pages/ self-register (dashboard·ingest·edit·export)
        └─ assets/curio.css served automatically
  ```

---

# Appendix — Import-time order (what runs when this module loads)

```
import dash_app.server
  1. configure_logging()                          (line 25)  logging ready
  2. _REPO_ROOT = .../repo                         (line 27)
  3. server = Flask(__name__)                      (line 29)
  4. server.secret_key = get_or_create_secret_key()(line 34)  cookie signing
  5. server.config.update(SESSION_COOKIE_* ...)    (line 36)  cookie policy
  6. app = dash.Dash(server=server, use_pages=…)   (line 46)  pages auto-register
  → exports: server (WSGI), app (Dash)
```

Everything above happens **once per process**. `dash_main.py` then assigns
`app.layout = serve_layout` (a callable) so only the *layout* is re-evaluated per
request — the server, secret key, cookie policy, and Dash app are fixed for the life
of the process.

*Trust the symbol names over the line numbers if the file has moved.*
