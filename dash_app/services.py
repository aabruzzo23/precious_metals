"""
Shared service instances for the Dash app.

Streamlit equivalent: the @st.cache_resource block in main_app.py /
app_pages/context.py. Dash has no cache_resource, so we use lru_cache to get
the same behavior — one instance per process, built lazily on first use.

Note the difference in scope. st.cache_resource is keyed per Streamlit server
and shared across sessions; lru_cache here is shared across every request and
worker thread in the process. These services are stateless request-wise (they
hold config and a SQLAlchemy engine), so sharing is correct — but do not add
per-user state to them.
"""

from __future__ import annotations

from functools import lru_cache

from project_discovery import ALL_PROJECTS
from services.data_registry import DataRegistry
from services.pipeline_runner import PipelineRunner
from services.security_management import SecurityManagement


@lru_cache(maxsize=1)
def get_security() -> SecurityManagement:
    return SecurityManagement(all_projects=ALL_PROJECTS)


@lru_cache(maxsize=1)
def get_data_registry() -> DataRegistry:
    return DataRegistry(all_projects=ALL_PROJECTS)


@lru_cache(maxsize=1)
def get_pipeline_runner() -> PipelineRunner:
    return PipelineRunner(all_projects=ALL_PROJECTS)


def get_project_module(project_name: str | None):
    """Resolve a project key to its config module, or None if unknown."""
    if not project_name:
        return None
    return ALL_PROJECTS.get(project_name)
