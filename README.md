# Curio

*A personal data platform where curiosity becomes pipelines.*

A UI-driven data platform that supports multiple projects through authenticated access and centralized database connectivity, enabling users to ingest or connect datasets that are automatically routed through configurable pipelines for validation, transformation, and enrichment, producing governed outputs for export and visualization.

## Running

The UI is mid-conversion from Streamlit to Dash. Both entrypoints run against the
same `services/`, `data_access/`, and `transforms/` layers, so they show the same
data and either one is safe to use.

```bash
pip install -r requirements.txt
cp .env.example .env        # then fill in DB credentials + CURIO_SECRET_KEY

streamlit run main_app.py   # Streamlit UI — all pages
python dash_main.py         # Dash UI — http://127.0.0.1:8050
```

### Conversion status

| Page | Streamlit | Dash |
| --- | --- | --- |
| Dashboard | `app_pages/dashboard.py` | `dash_app/pages/dashboard.py` |
| Ingest | `app_pages/ingest.py` | `dash_app/pages/ingest.py` |
| Sync | `app_pages/sync.py` | not yet ported |
| Edit | `app_pages/edit.py` | not yet ported |
| Export | `app_pages/export.py` | not yet ported |

Shared, UI-agnostic logic extracted during the port lives in `core/dag.py` and
`core/dashboard_data.py` — both UIs import it, so the numbers cannot drift.

The Ingest port is the exception: `workflows/ingest.py` interleaves its logic with
Streamlit calls, so `dash_app/pages/ingest.py` re-implements the enrichment and
upsert rules rather than importing them. Change one and you must change the other,
until that logic is extracted to `core/` the way the dashboard's was.

## Adding a project

Projects are configuration, not code — a project is a folder under `projects/`
whose `config.py` declares its schema, tables, and pipelines. `projects/_template/`
is a blank config with every available option documented inline.

```bash
cp -r projects/_template projects/your_project
# fill in projects/your_project/config.py, write transforms.py,
# then register it in project_discovery.py:
#     from projects.your_project import config as your_project_config
#     ALL_PROJECTS = {..., "your_project": your_project_config}

python manage.py validate
python manage.py show-project your_project
```

`manage.py validate` only checks that the six required attributes are *present*,
not that they are filled in — a blank config passes. It catches a missing setting,
not an unfinished one.

### CURIO_SECRET_KEY

The Dash UI keeps project authentication in a signed Flask session cookie rather
than a `dcc.Store`, because a `dcc.Store` lives in the browser and could be
edited to bypass the password gate. `CURIO_SECRET_KEY` is what signs that cookie.

Unset is tolerated in dev (a throwaway key is generated per restart, so you get
logged out on reload). It is required in staging/prod, where the startup
environment guard refuses to serve pages without it. Generate one with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
