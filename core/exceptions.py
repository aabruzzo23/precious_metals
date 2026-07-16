# ---------------------------------------------------------
"""
Custom exception types for the platform.
These are reusable across all projects.
"""
# ---------------------------------------------------------


class ProjectConfigError(Exception):
    """Raised when a project config is missing required fields."""


class SchemaValidationError(Exception):
    """Raised when uploaded data does not match expected schema."""


class PipelineExecutionError(Exception):
    """Raised when a pipeline fails during execution."""