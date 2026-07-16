"""
Dash pages.

Each module here calls dash.register_page(...) at import time, which is how it
appears in dash.page_registry and therefore in the sidebar nav. This replaces
the explicit st.Page / st.navigation dict that main_app.py had to maintain by
hand — adding a page is now a matter of adding a module.

Converted so far:
    dashboard.py  — port of app_pages/dashboard.py

Still Streamlit-only (app_pages/): ingest, sync, edit, export.
"""
