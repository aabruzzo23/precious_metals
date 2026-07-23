# Annotated Source Trace — `services/security_management.py`

> Symbol-by-symbol trace of the access authority. Same format as the other
> `TRACE_*.md` files: **what / why / where created / constructed by / used in /
> why it matters / trace map**. Low-altitude companion to `DEVELOPER.md` §5 (the
> three shared services) & §9 (the startup safety gate).

## Overview

`SecurityManagement` is the platform's **"may I?" authority** — the one place every
access question is answered:

- may this project be **accessed**?
- may this **task** run for it?
- may this dataset be **uploaded/edited**, **exported**, **viewed**?
- does this project require a **password**, and is an entered one **valid**?
- is the **environment** configured safely enough to serve at all?

Two properties define the whole file:

1. **It is pure boolean logic — no side effects.** No UI, no database engine, no
   login provider, no pipelines. Every method reads config and returns a `bool`,
   `list[str]`, or `dict`. That's what makes it cheap to call on every rerun / every
   callback, and safe to cache once per process.
2. **It is config-driven and fail-closed.** Almost every check is a `getattr(project_module, "SOME_KEY", <empty default>)`
   followed by a membership test. An **absent config key defaults to the empty/denied
   case** — the "feature off = omit the key" contract, enforced at the security
   boundary.

The service is constructed once (`SecurityManagement(all_projects=ALL_PROJECTS)`) and
handed the project registry; every method resolves a project by looking it up there.

---

# Section 1 — Module docstring (lines 1–30)

- **What:** states the purpose (central access-control service) and, crucially, an
  explicit **"It does NOT"** list — no UI, no login provider, no config definitions,
  no pipelines, no DB engines.
- **Why it matters:** that negative space is the design. By refusing side effects,
  the service stays a **stateless decision function** callable from `main_app.py`,
  `manage.py`, future APIs, and schedulers alike (the docstring names all four).

---

# Section 2 — Imports (lines 32–35)

## `import os` — line 32

- **What:** standard library OS access.
- **Used in:** `get_expected_project_password()` — `os.getenv(env_var_name)` (line
  181). Passwords live in the environment, never in config.

## `import secrets` — line 33

- **What:** cryptographic helpers.
- **Used in:** `validate_project_password()` — `secrets.compare_digest(...)` (line
  216), a **constant-time** comparison.

## `from settings import settings` — line 35

- **What:** the config singleton (see the settings trace).
- **Used in:** `validate_environment_safety()` only — it reads `app_env`,
  `database_uri`, `is_production_like`, `db_host`, `db_password`, `log_level`,
  `secret_key`. The per-project methods read the **project module**, not `settings`.

---

# Section 3 — `class SecurityManagement` & `__init__` (lines 38–65)

```python
def __init__(self, all_projects: dict):
    self.all_projects = all_projects
```

- **What:** stores the project registry (`ALL_PROJECTS`) as `self.all_projects`.
- **Constructor does:** **nothing else** — no DB connection, no I/O, no validation.
  This is why the docstring for `main_app.py`'s `get_shared_services()` can call it
  "stateless" and cache it for the whole process.
- **Where constructed:** `main_app.py` line 71, `dash_app/services.py` (the Dash
  equivalent), and `manage.py` — each passing `ALL_PROJECTS`.
- **Trace map:**
  ```
  ALL_PROJECTS ─► SecurityManagement(all_projects=…)
                     └─ self.all_projects   (every method resolves projects from here)
  ```

---

# Section 4 — Project access (lines 70–127)

## `project_exists(project_name)` — lines 70–88

```python
return project_name in self.all_projects
```

- **What:** the base predicate — is this key registered?
- **Why it matters:** it is the **first guard in almost every other method**. If a
  project isn't in `ALL_PROJECTS`, no other question about it is even asked.

## `can_access_project(project_name, user_context=None)` — lines 90–127

```python
return self.project_exists(project_name)
```

- **What:** the public "may the caller open this project?" check.
- **Current behavior:** currently identical to `project_exists` — "exists ⇒ allowed."
- **Why the `user_context` parameter exists now:** it's an **unused hook**. The
  signature already accepts roles/groups/owner context so that future role checks
  slot in here **without changing any caller**. Documented, not yet enforced.
- **Called from:** `main_app.py` line 126 (sidebar project gate).

---

# Section 5 — Project password authentication (lines 132–216)

The three methods form the password gate, split so each does one thing.

## `project_requires_password(project_module)` — lines 132–151

```python
return bool(getattr(project_module, "PROJECT_REQUIRES_PASSWORD", False))
```

- **What:** does this project opt into a password? Reads `PROJECT_REQUIRES_PASSWORD`,
  **defaulting to `False`** — omit the key ⇒ no gate.

## `get_expected_project_password(project_module)` — lines 153–181

```python
env_var_name = getattr(project_module, "PROJECT_PASSWORD_ENV_VAR", None)
if not env_var_name:
    return None
return os.getenv(env_var_name)
```

- **What:** fetches the configured password **from the environment**.
- **The indirection that matters:** config stores the **name** of an env var
  (`PROJECT_PASSWORD_ENV_VAR = "PROJECT_ALPHA_PASSWORD"`), never the password itself.
  The value lives in `.env`. So a project config can be committed to git without
  leaking a secret.
- **Returns `None`** if the config names no env var (or the env var is unset).

## `validate_project_password(project_module, entered_password)` — lines 183–216

```python
if not self.project_requires_password(project_module):
    return True
expected_password = self.get_expected_project_password(project_module)
if not expected_password:
    return False
return secrets.compare_digest(str(entered_password), str(expected_password))
```

- **What:** the actual verdict on an entered password, in three tiers:
  1. project doesn't require a password → **`True`** (open).
  2. requires one but **none is configured** → **`False`** (fail-closed — a project
     that asked for protection but has no password is locked, not open).
  3. otherwise → **constant-time compare**.
- **Why `secrets.compare_digest`, not `==`:** `==` on strings can short-circuit on
  the first differing character, leaking match length through **timing**.
  `compare_digest` takes the same time regardless, defeating timing attacks. The
  `str(...)` coercions guard against a non-string input reaching the comparator.
- **Called from:** `components/auth.py` (Streamlit) and `dash_app/auth.py` (Dash),
  behind their respective unlock prompts.
- **Trace map:**
  ```
  entered password ─► validate_project_password(project_module, pw)
     ├─ project_requires_password?  no ─► True
     ├─ get_expected_project_password() → env value;  missing ─► False
     └─ secrets.compare_digest(entered, expected)  → bool   (constant-time)
  ```

---

# Section 6 — Task & dataset access (lines 221–393)

Four methods share **one shape**: guard on `project_exists`, then test membership in
a config allowlist read via `getattr(..., <KEY>, [])`. The default `[]` is the
fail-closed case — **no key ⇒ nothing allowed.**

| Method | Lines | Reads config key | Allows when |
|---|---|---|---|
| `can_run_task(project, task)` | 221–265 | `AVAILABLE_TASKS` | task ∈ AVAILABLE_TASKS |
| `can_upload_dataset(project, ds)` | 270–309 | `USER_EDITABLE_DATASETS` | ds ∈ USER_EDITABLE_DATASETS |
| `can_export_dataset(project, ds)` | 311–350 | `EXPORTABLE_ASSETS` | ds ∈ EXPORTABLE_ASSETS |
| `can_view_dataset(project, ds)` | 352–393 | `SCHEMA_MAP` (keys) | ds ∈ SCHEMA_MAP |

- **Why the allowlist pattern matters:**
  - `can_upload_dataset` prevents a user from writing **directly into a protected
    pipeline output** — only datasets the project explicitly marks editable can be
    hand-edited/uploaded.
  - `can_export_dataset` prevents exporting raw/intermediate tables unless the
    project explicitly marks them exportable.
  - `can_view_dataset` scopes visibility to tables the project actually defines
    (`SCHEMA_MAP`).
- **The common guard:** each begins `if not self.project_exists(project_name): return False`,
  then `project_module = self.all_projects[project_name]` — so an unregistered project
  can never pass any of them.
- **`user_context` again:** every one accepts it and ignores it — the same
  future-proofing hook as `can_access_project`.
- **Trace map (shared):**
  ```
  can_<x>(project, item)
     ├─ project_exists?  no ─► False
     ├─ project_module = all_projects[project]
     └─ item in getattr(project_module, "<KEY>", [])  → bool
  ```

---

# Section 7 — `validate_environment_safety()` (lines 398–475)

The most consequential method: the **fail-closed startup gate**. Returns a
`list[str]` of problems — **empty means safe**. Callers that receive a non-empty list
refuse to serve (Streamlit `st.stop()`s; Dash blocks the layout).

**Tier 1 — all environments (lines 418–422):**

| Check | Fires when |
|---|---|
| `APP_ENV is not configured.` | `settings.app_env` is falsy |
| `DATABASE_URI is not configured.` | `settings.database_uri` is falsy |

**Tier 2 — staging/prod only (`if settings.is_production_like`, lines 427–473):**

| Check | Fires when | Why |
|---|---|---|
| localhost DB | `db_host ∈ {localhost, 127.0.0.1, ""}` | prod must not point at a local dev DB |
| placeholder password | `db_password ∈ {your_password_here, "", password, postgres}` | catches default/blank creds |
| placeholder in URI | `"your_password_here" in database_uri` | second net for the same mistake |
| verbose logging | `log_level == "DEBUG"` | prod should be INFO/WARNING (avoid leaking data to logs) |
| missing secret key | `not secret_key` | the session cookie can't be signed safely |
| short secret key | `len(secret_key) < 32` | too weak to resist forgery; msg includes the generator command |

- **Why the secret-key checks matter (lines 459–473):** the session cookie carrying
  project-auth state is signed with `CURIO_SECRET_KEY`. Without a **stable** key the
  Dash app mints a new one per restart (invalidating every session); with a
  **guessable** one an attacker could **forge an authenticated cookie outright**. So
  in prod the key must be both present and ≥32 chars.
- **Why tiered:** dev intentionally runs on localhost with a weak/blank password and
  DEBUG logging — flagging those in dev would be noise. The strict checks apply only
  where `is_production_like` is true.
- **Called from:** the environment guard on **every** page load / rerun
  (`main_app.py` line 161; the Dash layout). It runs continuously, not just once.
- **Trace map:**
  ```
  validate_environment_safety()
     ├─ tier 1: app_env? database_uri?                         → issues[]
     └─ if settings.is_production_like:
          tier 2: localhost DB · placeholder pw · uri pw ·
                  DEBUG logging · secret_key present & ≥32      → issues[]
     └─ return issues   (empty ⇒ safe; non-empty ⇒ caller halts)
  ```

---

# Section 8 — `get_project_security_summary(project_name)` (lines 480–527)

```python
return {
    "project_exists": True,
    "available_tasks": getattr(project_module, "AVAILABLE_TASKS", []),
    "editable_datasets": getattr(project_module, "USER_EDITABLE_DATASETS", []),
    "exportable_datasets": getattr(project_module, "EXPORTABLE_ASSETS", []),
    "defined_datasets": list(getattr(project_module, "SCHEMA_MAP", {}).keys()),
    "project_requires_password": self.project_requires_password(project_module),
}
```

- **What:** a read-only rollup of a project's allowed actions in one dict — the same
  config keys the per-action methods consult, gathered for inspection.
- **Unregistered project:** returns the all-empty/`False` shape (lines 508–516) —
  never raises.
- **Why it's useful:** debugging access behavior, powering admin views, CLI
  inspection (`manage.py show-project`), and documenting a project's surface without
  calling each `can_*` method individually.

---

# Appendix A — Which config key each method reads

| Config key (on the project module) | Consumed by | Default when absent |
|---|---|---|
| `PROJECT_REQUIRES_PASSWORD` | `project_requires_password` | `False` (no gate) |
| `PROJECT_PASSWORD_ENV_VAR` | `get_expected_project_password` | `None` (no password) |
| `AVAILABLE_TASKS` | `can_run_task`, summary | `[]` (no tasks) |
| `USER_EDITABLE_DATASETS` | `can_upload_dataset`, summary | `[]` (nothing editable) |
| `EXPORTABLE_ASSETS` | `can_export_dataset`, summary | `[]` (nothing exportable) |
| `SCHEMA_MAP` | `can_view_dataset`, summary | `{}` (nothing viewable) |

Every default is the **denied / empty** case — the security boundary encodes
"absent = off."

# Appendix B — What this service deliberately never does

No `import`s of the database, UI, or pipeline layers appear in this file. It reads
`settings` and project modules, and returns verdicts. That isolation is what lets it
be:

- **called anywhere** (UI, CLI, future API/scheduler),
- **cached once per process** as a stateless singleton,
- **unit-tested without a database** — pass a fake `all_projects` dict and assert on
  the booleans.

*Trust the symbol names over the line numbers if the file has moved.*
