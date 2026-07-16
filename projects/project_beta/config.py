from settings import settings


# ---------------------------------------------------------
# Project access control
# ---------------------------------------------------------

PROJECT_REQUIRES_PASSWORD = True
PROJECT_PASSWORD_ENV_VAR = "PROJECT_BETA_PASSWORD"

DISPLAY_NAME = "Project Beta"
SCHEMA_NAME = f"project_beta{settings.schema_suffix}"

AVAILABLE_TASKS = [
    "Ingest Data",
    "Sync Data",
    "Edit Data",
    "Export Data",
]
