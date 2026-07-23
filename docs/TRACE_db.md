# Annotated Source Trace — `data_access/db.py`

> Symbol-by-symbol trace of the engine factory. Same format as the other
> `TRACE_*.md` files. Low-altitude companion to `DEVELOPER.md` §2 (architecture) &
> §8 (configuration).

## Overview

`data_access/db.py` is the **single place a database engine is created**. It exposes
one function, `get_engine()`, that builds a SQLAlchemy engine from `settings`. Every
other layer that touches the database (only `DataRegistry`, really) gets its engine
from here — nothing constructs its own.

Two decisions define the file, both from hard-won experience:

1. **Credentials go through `connect_args`, not a URI.** URI-based connection strings
   caused PostgreSQL auth failures despite valid credentials; passing them straight to
   psycopg2 fixed it.
2. **The engine is built in a function, not at import.** Lazy, testable, and free of
   import-time connection attempts.

---

# Section 1 — Module docstring (lines 4–76)

The docstring is unusually long because it encodes the *why*. Four rationales:

| # | Rationale | Takeaway |
|---|---|---|
| 1 | **Explicit `connect_args`** (lines 18–33) | URI parsing passed credentials in a way psycopg2 rejected; `connect_args` matches a verified `psycopg2.connect`, eliminating the edge case. |
| 2 | **Function-based creation** (lines 35–44) | No import side effects, lazy init, mockable in tests, no stray connection on startup. |
| 3 | **Centralized access** (lines 46–51) | One source of truth — all DB access retrieves the engine here, never builds its own. |
| 4 | **Production-safe defaults** (lines 53–61) | `pool_pre_ping=True` refreshes stale connections; `future=True` opts into SQLAlchemy 2.x behavior. |

- **Why it matters:** the "Notes" (lines 70–74) are standing rules — *do not construct
  engines elsewhere*, *do not reintroduce URI strings without validation*. This trace
  exists partly to keep those decisions from being silently undone.

---

# Section 2 — Imports (lines 79–80)

```python
from sqlalchemy import create_engine
from settings import settings
```

- `create_engine` — the SQLAlchemy factory.
- `settings` — the config singleton (see the settings trace); supplies host, port,
  name, user, password.

---

# Section 3 — `get_engine()` (lines 83–97)

```python
def get_engine():
    engine = create_engine(
        "postgresql+psycopg2://",          # driver only — no credentials in the URI
        connect_args={
            "host": settings.db_host,
            "port": int(settings.db_port),
            "dbname": settings.db_name,
            "user": settings.db_user,
            "password": settings.db_password,
        },
        pool_pre_ping=True,
        future=True,
    )
    return engine
```

- **The empty-URI + `connect_args` pattern:** the first argument names only the
  **driver** (`postgresql+psycopg2://`) with no user/password/host. The actual
  credentials are handed to psycopg2 via `connect_args`, exactly as a direct
  `psycopg2.connect(...)` would receive them — which is what sidesteps the URI-parsing
  auth failures.
- **`int(settings.db_port)`:** `db_port` is stored as a string (see the settings
  trace); psycopg2 wants an int.
- **`pool_pre_ping=True`:** before handing out a pooled connection, SQLAlchemy pings
  it and transparently replaces it if dead — essential for long-running apps where a
  connection can go stale between interactions.
- **`future=True`:** SQLAlchemy 2.x-style API/behavior.
- **Lazy by construction:** creating the engine builds the **pool object** but opens
  **no socket** — the first real connection happens on the first query. This is why
  `DataRegistry.__init__` can call `get_engine()` eagerly without a DB round-trip at
  startup.
- **Where called:** `DataRegistry.__init__` (`self.engine = get_engine()`), and
  transitively everywhere a registry is built. Nothing else calls it.
- **Trace map:**
  ```
  settings.db_host / db_port / db_name / db_user / db_password
     └─ get_engine()  → create_engine(driver, connect_args=…, pool_pre_ping, future)
          └─ SQLAlchemy engine (pooled, lazy)  → DataRegistry.self.engine
  ```

*Trust the symbol names over the line numbers if the file has moved.*
