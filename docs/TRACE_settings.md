# Annotated Source Trace — `settings.py`

> Symbol-by-symbol trace of the configuration singleton. Same format as
> `TRACE_main_app.md`: **what / why / where created / constructed by / used in /
> why it matters / trace map**. Low-altitude companion to `DEVELOPER.md` §8.

## Overview

`settings.py` turns the environment (`.env` + real environment variables) into one
typed, read-only object: `settings`. Everything in the platform that needs runtime
configuration — the database engine, the logger, the security gate, the session
cookie, each project's schema name — reads it from here. It is imported once per
process; **`.env` changes require a restart** to take effect.

The whole file is one dataclass and one line that instantiates it.

---

# Section 1 — Module-level imports (lines 16–20)

## `import os` — line 16

- **What:** the standard library OS module.
- **Why:** `os.getenv(...)` reads environment variables to populate every field.
- **Trace map:** `env vars → os.getenv → Settings fields`.

## `import secrets` — line 17

- **What:** the standard library cryptographic-tokens module.
- **Why:** `secrets.token_urlsafe(32)` generates an ephemeral session key in dev
  (see `get_or_create_secret_key`, line 58), and `secrets.compare_digest` is used
  elsewhere for password checks (not here).
- **Used in:** `get_or_create_secret_key()`, line 69.

## `from dataclasses import dataclass, field` — line 18

- **What:** dataclass machinery.
- **Why:** `Settings` is a `@dataclass`; `field(default_factory=…)` gives each
  config value a **dynamically computed default** (an `os.getenv` call evaluated at
  instantiation, not at class-definition time).
- **Why `default_factory` and not `default`:** `default=os.getenv(...)` would read
  the env var **once, when the class is defined**. `default_factory=lambda: …`
  defers the read to when `Settings()` is instantiated (line 103), which is *after*
  `load_dotenv()` (line 22) has populated `os.environ`.

## `from dotenv import load_dotenv` — line 19

- **What:** `python-dotenv`'s loader.
- **Why:** reads the `.env` file into `os.environ` so `os.getenv` sees those values.
- **Used at:** line 22 (module level, before the class is instantiated).

## `from sqlalchemy.engine import URL` — line 20

- **What:** SQLAlchemy's URL builder.
- **Why:** `URL.create(...)` assembles the canonical `database_uri` from the
  individual DB fields, correctly escaping the password.
- **Used in:** `__post_init__`, line 48.

---

# Section 2 — `load_dotenv()` (line 22)

- **What:** reads `.env` into `os.environ`.
- **Why here — before the class body runs and before `Settings()`:** every field's
  `default_factory` calls `os.getenv`, so the environment must be populated first.
  Ordering is the whole point: **line 22 must precede line 103.**
- **Trace map:**
  ```
  .env file → load_dotenv() → os.environ → (later) os.getenv in each field factory
  ```

---

# Section 3 — `class Settings` (lines 25–100)

```python
@dataclass
class Settings:
```

A frozen-in-practice (never reassigned) container of runtime config.

## Database fields — lines 27–31

```python
db_host: str = field(default_factory=lambda: os.getenv("DB_HOST", "localhost"))
db_port: str = field(default_factory=lambda: os.getenv("DB_PORT", "5432"))
db_name: str = field(default_factory=lambda: os.getenv("DB_NAME", "mydatabase"))
db_user: str = field(default_factory=lambda: os.getenv("DB_USER", "postgres"))
db_password: str = field(default_factory=lambda: os.getenv("DB_PASSWORD", "").strip())
```

- **What:** the five Postgres connection parameters.
- **Env var → field → default:** `DB_HOST`→`db_host`→`localhost`, etc. Note
  `db_password` is `.strip()`ped to tolerate trailing whitespace pasted into `.env`.
- **Used by:** `data_access/db.py :: get_engine()` reads these via `connect_args`
  (host/port/dbname/user/password passed directly to psycopg2 — **not** through
  `database_uri`, because URI-based auth had parsing issues; see that file's
  docstring). Also feed `database_uri` (below) and the safety checks.
- **Trace map:**
  ```
  DB_* env vars → os.getenv → settings.db_*  →  get_engine() connect_args → SQLAlchemy engine
  ```

## `app_env` / `log_level` — lines 33–34

```python
app_env:  str = field(default_factory=lambda: os.getenv("APP_ENV", "dev"))
log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
```

- **`app_env`:** the environment name — drives `schema_suffix`, the `is_*`
  properties, and the safety gate. Default `dev`.
- **`log_level`:** consumed by `core/logging_config.py`.
- **Used in:** `settings.app_env` at `main_app.py` line 155, `dash_app/layout.py`
  (env banner), and every `is_*` property below.

## `secret_key` — lines 40–42

```python
secret_key: str = field(
    default_factory=lambda: os.getenv("CURIO_SECRET_KEY", "").strip()
)
```

- **What:** the session-cookie signing key, from `CURIO_SECRET_KEY` (`""` if unset).
- **Used by:** `get_or_create_secret_key()` (below), which `dash_app/server.py`
  calls to sign the Flask session cookie; and `validate_environment_safety()`
  (checks it's set and ≥32 chars in prod).

## `database_uri` — line 44

```python
database_uri: str = field(init=False)
```

- **What:** the assembled `postgresql+psycopg2://…` URI.
- **`init=False`:** not a constructor argument — it's computed in `__post_init__`.
- **Used by:** `validate_environment_safety()` (placeholder-password check). The
  engine itself uses the individual fields, so `database_uri` is mostly the
  canonical/safety-check form.

## `__post_init__` — lines 46–56

```python
def __post_init__(self) -> None:
    self.database_uri = str(
        URL.create(
            drivername="postgresql+psycopg2",
            username=self.db_user, password=self.db_password,
            host=self.db_host, port=int(self.db_port), database=self.db_name,
        )
    )
```

- **What:** runs automatically after the dataclass fields are set; assembles
  `database_uri` from them.
- **Why:** `database_uri` depends on other fields, so it can't be a plain default —
  it's derived once, here. `int(self.db_port)` coerces the string port to an int.

## `get_or_create_secret_key()` — lines 58–69

```python
def get_or_create_secret_key(self) -> str:
    if self.secret_key:
        return self.secret_key
    return secrets.token_urlsafe(32)
```

- **What:** returns the configured secret, or generates an ephemeral one.
- **Why:** in dev, an unset key is tolerable — a throwaway key is generated per
  restart (so sessions don't survive a reload, an acceptable dev annoyance). In
  prod, an unset key is a hard failure, caught by `validate_environment_safety()`,
  not here. **The generated key is deliberately not persisted.**
- **Used by:** `dash_app/server.py` — `server.secret_key = settings.get_or_create_secret_key()`.

## Environment properties — lines 74–100

```python
@property
def is_dev(self) -> bool:            return self.app_env.lower() == "dev"       # 75–76
@property
def is_test(self) -> bool:           return self.app_env.lower() == "test"      # 79–80
@property
def is_staging(self) -> bool:        return self.app_env.lower() == "staging"   # 83–84
@property
def is_prod(self) -> bool:           return self.app_env.lower() == "prod"      # 87–88
@property
def is_production_like(self) -> bool: return self.app_env.lower() in ("staging","prod")  # 91–93
@property
def schema_suffix(self) -> str:                                                  # 95–100
    if self.is_prod: return ""
    return f"_{self.app_env.lower()}"
```

| Property | Returns | Consumed by |
|---|---|---|
| `is_dev` | `app_env == "dev"` | `dash_main.py` (`debug=is_dev`), logging defaults |
| `is_test` / `is_staging` | env name match | logging defaults, tests |
| `is_prod` | `app_env == "prod"` | env badge (`main_app.py` 154, `dash_app/layout.py`) |
| `is_production_like` | staging **or** prod | `dash_app/server.py` (cookie `Secure`), `validate_environment_safety` (stricter checks) |
| `schema_suffix` | `""` in prod, else `_dev`/`_staging` | every project's `SCHEMA_NAME` (`projects/*/config.py`) |

- **Why `schema_suffix` matters most:** it's what keeps environments isolated — a
  project's `SCHEMA_NAME = f"precious_metals{settings.schema_suffix}"` becomes
  `precious_metals_dev` in dev and `precious_metals` in prod, so a dev run can never
  write into production data.

---

# Section 4 — `settings = Settings()` (line 103)

```python
settings = Settings()
```

- **What:** the **module-level singleton** everything imports.
- **When it runs:** at import, right after `load_dotenv()` (line 22) — so the
  environment is already loaded when the field factories fire and `__post_init__`
  computes `database_uri`.
- **Trace map:**
  ```
  import settings → Settings() constructed once
       ├─ field factories read os.environ
       ├─ __post_init__ builds database_uri
       └─ `settings` singleton  → imported everywhere as `from settings import settings`
  ```

---

# Appendix — Who consumes `settings`

| Consumer | Reads |
|---|---|
| `data_access/db.py :: get_engine()` | `db_host`, `db_port`, `db_name`, `db_user`, `db_password` |
| `core/logging_config.py` | `app_env`, `log_level` |
| `dash_app/server.py` | `get_or_create_secret_key()`, `is_production_like` (cookie `Secure`) |
| `dash_main.py` | `is_dev` (dev server `debug`) |
| `main_app.py` | `is_prod`, `app_env` (env badge) |
| `dash_app/layout.py` | `is_prod`, `app_env` (env banner) |
| `services/security_management.py` | `app_env`, `db_host`, `db_password`, `database_uri`, `secret_key`, `is_production_like` (safety gate) |
| `projects/*/config.py` | `schema_suffix` (each `SCHEMA_NAME`) |

*Trust the symbol names over the line numbers if the file has moved.*
