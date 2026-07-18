Bash Compare per-project task gating in Streamlit vs Dash
IN
cd "c:/Users/alexi/OneDrive/Desktop/repos/Curio" && echo "=== Streamlit: nav is driven by AVAILABLE_TASKS ===" && sed -n '30,45p' components/sidebar.py && echo && echo "=== Dash: what drives the nav? ===" && sed -n '40,57p' dash_app/layout.py && echo && echo "=== which Dash pages actually check can_run_task? ===" && for f in dash_app/pages/*.py; do n=$(grep -c "can_run_task" "$f"); echo "  $(basename $f): $n"; done

OUT
=== Streamlit: nav is driven by AVAILABLE_TASKS ===
        st.caption("Select a project and choose an available workflow.")

        selected_project_name = project_selector_component(all_projects)
        st.session_state["selected_project_name"] = selected_project_name

        project_module = all_projects.get(selected_project_name)

        if project_module:
            selected_task = task_selector_component(project_module.AVAILABLE_TASKS)
            st.session_state["selected_task"] = selected_task

            st.markdown("---")
            st.markdown("### Project Summary")
            # st.write(f"**Project:** {project_module.DISPLAY_NAME}")
            st.write(f"**Schema:** `{project_module.SCHEMA_NAME}`")
            st.write(f"**Editable Datasets:** {len(project_module.USER_EDITABLE_DATASETS)}")

=== Dash: what drives the nav? ===
    groups: dict[str, list] = {}
    for page in dash.page_registry.values():
        section = page.get("section") or "Pages"
        groups.setdefault(section, []).append(page)

    children = []
    for section, pages in groups.items():
        children.append(html.Div(section, className="curio-caption"))
        for page in sorted(pages, key=lambda p: p.get("order", 99)):
            children.append(
                dcc.Link(
                    page["name"],
                    href=page["relative_path"],
                    className="curio-nav-link",
                    id={"type": "nav-link", "path": page["relative_path"]},
                )
            )
    return children

=== which Dash pages actually check can_run_task? ===
  __init__.py: 0
  dashboard.py: 0
  edit.py: 3
  ingest.py: 0
Nothing changed, orphan removed, tests green. Now — your modularity instinct is exactly right, and checking it found a gap.

Curio already works the way you want
The pattern is already "declare it in config or it's off," and it fails closed:

config key	absent means
AVAILABLE_TASKS	workflow not permitted
SHEET_MAP	no multi-sheet Excel; every upload is single-table
MERGE_KEYS	upsert_archive isn't even offered
ENRICHMENT_COLUMNS	nothing preserved across syncs
EDITABLE_COLUMNS	grid is read-only
TRANSFORMATION_PIPELINES	no pipelines run
EXPORTABLE_ASSETS	nothing exportable
precious_metals would just not declare SHEET_MAP and drop "Ingest Data" from AVAILABLE_TASKS, and those turn off. No code involved. So new capabilities should follow the same rule — absent = off:


API_SOURCES = {...}   # absent -> no fetch, no button, no cron target
DASHBOARD   = build_dashboard   # absent -> "no dashboard configured for this project"
But the Dash port broke one of those switches
Streamlit gates its nav on your config:


selected_task = task_selector_component(project_module.AVAILABLE_TASKS)
Dash doesn't:


for page in dash.page_registry.values():   # every registered page, every project
So the Dash sidebar shows Ingest and Edit for every project regardless of AVAILABLE_TASKS. Worse, only edit.py re-checks can_run_task server-side — ingest.py doesn't check it at all. So today, a project that excludes "Ingest Data" still gets a working Ingest page in Dash.

That's your switch being ignored, and precious_metals is exactly where you'd notice: it'd show an Ingest page you never asked for.

The fix is small and is a strict improvement to Alpha too (it makes the config authoritative), but it is a change to shared files — layout.py and ingest.py. So it's your call, not mine to slip in:

_nav_links() takes the selected project and filters on AVAILABLE_TASKS (nav follows config)
ingest.py gets the same can_run_task guard edit.py already has (defence in depth — the nav is cosmetic, the guard is the boundary)
Where the design stands
Settled: one row per purchase · PURCHASE_TOTAL (total paid, premium included) · spot history appended per fetch · provider declared in config, not hardcoded · holdings and spot are separate tables joined by a transform.

Still open, all new-file work except one:

DASHBOARD dispatcher — the only shared-file change precious_metals genuinely requires, because otherwise your dashboard renders silently blank.
API_SOURCES shape — what a provider declaration needs to cover (auth, records path, field map, pagination).
precious_metals/config.py + transforms.py — entirely new files.
Composite-key question — spot history is keyed on (metal, as_of), but MERGE_KEYS is single-column. With append-per-fetch you may sidestep it; worth deciding.
Which of those do you want to work through next?