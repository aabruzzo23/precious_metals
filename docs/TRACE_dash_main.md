# Annotated Source Trace — `dash_main.py`

> Symbol-by-symbol trace of the Dash entrypoint. Same format as the other
> `TRACE_*.md` files: **what / why / where created / constructed by / used in /
> why it matters / trace map**. Low-altitude companion to `DEVELOPER.md` §6 & §9.

## Overview

`dash_main.py` is the Dash entrypoint — the file you run with `python dash_main.py`.
Its most striking property is how **little** it does. Where the Streamlit entrypoint
(`main_app.py`) had to own page config, service caching, the environment guard,
project selection, the password gate, and navigation — because a Streamlit script is
the *only* place those can run — Dash lets each of those live where it belongs:

| Responsibility | Lives in |
|---|---|
| App object + session config | `dash_app/server.py` |
| Service caching | `dash_app/services.py` |
| Shell · env guard · project select · auth gate | `dash_app/layout.py` |
| Pages | `dash_app/pages/` (self-registering) |

So this file only does three things: import the app, point its layout at a
**callable**, and — when run directly — start the dev server.

---

# Section 1 — Module docstring (lines 1–20)

- **What:** documents that this is the Dash entrypoint, that the Streamlit
  entrypoint still works unchanged, and the run command.
- **Why it matters:** it records the conversion contract — **both UIs run against
  the same `services/` and `data_access/` layers**. It also enumerates the four
  places the old monolithic entrypoint's responsibilities now live (the table
  above), which is the mental model for reading the rest of `dash_app/`.

---

# Section 2 — Imports (lines 22–28)

## `from __future__ import annotations` — line 22

- **What:** makes all annotations lazy (strings), evaluated only if introspected.
- **Why:** cheap forward-compatibility; lets annotations reference types without
  import-order or runtime cost. Standard header across the codebase.

## `import logging` — line 24

- **What:** the standard library logging module.
- **Why:** to obtain a module logger (line 34) and emit the startup line (line 38).
- **Note:** logging is *configured* elsewhere — `configure_logging()` runs inside
  `dash_app/server.py` (line 25 there), which is imported below, so by the time this
  module's `logger` is used the handlers already exist.

## `from dash_app.layout import serve_layout` — line 26

- **What:** the **layout factory** — a zero-arg callable that returns the full page
  layout (shell + env guard + project selection + gated content).
- **Where created:** `dash_app/layout.py`.
- **Used in `dash_main.py`:** assigned to `app.layout` at line 32.
- **Why it matters:** it's a *function*, not a built tree — see Section 3.

## `from dash_app.server import app, server` — line 27

```python
from dash_app.server import app, server  # noqa: F401 — `server` is the WSGI entrypoint
```

- **What:** two objects from `server.py` —
  - `app` — the `dash.Dash` application (used here at line 32 and 39).
  - `server` — the underlying `Flask` object (the **WSGI callable** a production
    server targets as `dash_app.server:server`).
- **Where created:** `dash_app/server.py` — `server` line 29, `app` line 46.
- **Why the `# noqa: F401`:** `server` is imported but never referenced *in this
  file*. The linter would flag it as unused; the comment says "keep it" — importing
  it here means `import dash_main` also exposes `server`, but the real WSGI target is
  `dash_app.server:server` (see the deployment note). The import mainly triggers
  `server.py` to run (building the app) as a side effect of importing `app`.
- **Trace map:**
  ```
  import dash_app.server
   └─ runs server.py top-to-bottom: configure_logging() → Flask() → secret key
        → cookie policy → dash.Dash(app)
             └─ app, server  → dash_main.py
  ```

## `from settings import settings` — line 28

- **What:** the config singleton (see `TRACE_settings.md`).
- **Used in `dash_main.py`:**
  - `settings.app_env` — line 38, in the startup log line.
  - `settings.is_dev` — line 44, to decide the debug/reloader flag.

---

# Section 3 — `app.layout = serve_layout` (line 32)

```python
# A callable, not a value: re-evaluated per page load so the environment guard
# and project list reflect current state rather than import-time state.
app.layout = serve_layout
```

- **What:** points the Dash app's layout at the **function** `serve_layout` — not
  its return value.
- **Why a callable, not a value — the whole point:** if you assign
  `app.layout = serve_layout()` (calling it), Dash captures the tree **once at
  import** and serves that frozen snapshot forever. Assigning the *function* makes
  Dash call it **on every page load**, so the environment guard re-runs and the
  project list reflects current state each time — the Dash analogue of Streamlit
  re-running the script per interaction.
- **Where `serve_layout` is defined:** `dash_app/layout.py`.
- **Trace map:**
  ```
  browser requests a page
   └─ Dash calls serve_layout()   (fresh, every load)
        └─ env guard + project selection + gated shell  → HTML
  ```

## `logger = logging.getLogger(__name__)` — line 34

- **What:** a module-scoped logger named `"dash_main"`.
- **Why after the imports:** `dash_app.server` was already imported (line 27), which
  ran `configure_logging()` — so this logger inherits the configured root handlers.
- **Used at:** line 38.

---

# Section 4 — The entry guard (lines 37–45)

```python
if __name__ == "__main__":
    logger.info("Starting Curio (Dash) in %s", settings.app_env)
    app.run(
        host="127.0.0.1",
        port=8050,
        # Never leave the reloader/debugger exposed outside dev — the Werkzeug
        # debugger allows arbitrary code execution.
        debug=settings.is_dev,
    )
```

- **What:** runs the Flask/Werkzeug **development server** — only when the file is
  executed directly (`python dash_main.py`), never when imported.
- **`host="127.0.0.1"`:** binds to loopback only — not reachable from other machines.
- **`port=8050`:** Dash's default port → `http://127.0.0.1:8050`.
- **`debug=settings.is_dev`:** the safety-critical line. `debug=True` turns on the
  **auto-reloader and the Werkzeug interactive debugger**, and that debugger allows
  **arbitrary code execution** by anyone who can reach an error page. Gating it on
  `settings.is_dev` means it is on in dev and **off everywhere else**, even if this
  file were somehow run in prod.
- **Why this block is `if __name__ == "__main__"`:** importing `dash_main` (e.g. a
  WSGI server importing it to get `app`/`server`) must **not** start a dev server.
  Production serves `dash_app.server:server` through gunicorn/waitress instead — see
  `DEVELOPER.md` §9.
- **Trace map:**
  ```
  python dash_main.py
   └─ __name__ == "__main__"
        ├─ logger.info("Starting Curio (Dash) in <env>")
        └─ app.run(127.0.0.1:8050, debug=is_dev)   → Werkzeug dev server
                                                      (reloader/debugger ON only in dev)
  ```

---

# Appendix — Why the entrypoint is nearly empty

The contrast with `main_app.py` is the point. A Streamlit script *is* the app, so
its entrypoint must host every cross-cutting concern. A Dash app is an **object**
configured once and served by a WSGI host, so:

| Concern | Streamlit (`main_app.py`) | Dash |
|---|---|---|
| Page/app config | `st.set_page_config` in the script | `dash.Dash(...)` in `server.py` |
| Logging setup | `configure_logging()` in the script | `configure_logging()` in `server.py` |
| Per-request re-eval | whole script re-runs | `app.layout = serve_layout` (callable) |
| Auth/guard | funnel inside `main()` | `serve_layout` + per-callback checks |
| Serving | `streamlit run` | dev: `app.run`; prod: `dash_app.server:server` |

`dash_main.py` is therefore just the **dev launcher**: wire the callable layout,
start the dev server in dev. Everything real lives one import away.

*Trust the symbol names over the line numbers if the file has moved.*
