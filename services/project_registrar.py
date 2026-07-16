# ---------------------------------------------------------
"""
Project registration / validation service.

This service validates project definitions before the app uses them.

Why this exists:
    - Centralizes project config validation
    - Prevents bad project configs from breaking execution
    - Provides future hook for metadata registry tables
"""
# ---------------------------------------------------------

from core.validators import validate_project_module


class ProjectRegistrar:
    """
    Validates project definitions and optionally registers metadata.

    In a more advanced platform, this class could write to metadata tables such as:
    - project_registry
    - asset_registry
    - pipeline_registry
    - dependency_registry
    """

    def __init__(self, project_name: str, project_module, engine):
        self.project_name = project_name
        self.project_module = project_module
        self.engine = engine

    def validate_project_config(self) -> None:
        """
        Validate that the project exposes the required config attributes.
        """
        validate_project_module(self.project_name, self.project_module)

    def register_project_metadata(self) -> None:
        """
        Placeholder for future metadata registration.
        Right now it just prints a message.
        """
        print(f"Registering metadata for project: {self.project_name}")