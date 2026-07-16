# ---------------------------------------------------------
"""
Shared framework contracts / typing helpers.

This file is generic because it defines the SHAPE of project configs,
not the actual business values.
"""
# ---------------------------------------------------------

from dataclasses import dataclass, field
from typing import Callable, Any


@dataclass
class PipelineDefinition:
    """
    Represents one pipeline output and how it is built.
    """
    depends_on: list[str]
    function: Callable[..., Any]


@dataclass
class ProjectDefinition:
    """
    Represents the minimum structure every project should expose.
    This is optional but helpful for validation/documentation.
    """
    display_name: str
    schema_name: str
    available_tasks: list[str] = field(default_factory=list)
    user_editable_datasets: list[str] = field(default_factory=list)
    schema_map: dict[str, dict[str, str]] = field(default_factory=dict)
    transformation_pipelines: dict[str, PipelineDefinition] = field(default_factory=dict)