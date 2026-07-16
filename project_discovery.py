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
from projects.project_beta import config as project_beta_config

# Central dictionary of all available projects.
# Keys are stable internal project IDs.
# Values are imported project config modules.
ALL_PROJECTS = {
    "project_alpha": project_alpha_config,
    "project_beta": project_beta_config,
}