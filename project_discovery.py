# ---------------------------------------------------------
"""
Project discovery / registration.

This file tells the platform which projects are available.
In the future, you can upgrade this to auto-discover project folders dynamically.

"""
# ---------------------------------------------------------


# Import each project's config module here.
# Add new projects by creating a new folder under /projects
# and then importing that config module below.
from projects.project_alpha import config as project_alpha_config
from projects.precious_metals import config as precious_metals_config

# project_beta is intentionally not registered: it is an incomplete stub (missing
# the required SCHEMA_MAP / USER_EDITABLE_DATASETS / TRANSFORMATION_PIPELINES) and
# was already special-cased out of the smoke tests. Registering it made every
# `manage.py sync` fail on its validation before reaching the other projects. The
# folder remains on disk; add it back here once its config is filled in.

# Central dictionary of all available projects.
# Keys are stable internal project IDs.
# Values are imported project config modules.
ALL_PROJECTS = {
    "project_alpha": project_alpha_config,
    "precious_metals": precious_metals_config,
}