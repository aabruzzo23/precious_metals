"""
Shared pytest fixtures for the data-nexus test suite.

Fixtures here are available to all test files without explicit import.
"""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest


# ---------------------------------------------------------
# Sample DataFrames
# ---------------------------------------------------------

@pytest.fixture
def sample_entities_df() -> pd.DataFrame:
    """A small DataFrame matching the entities_raw schema."""
    return pd.DataFrame({
        "entity_id": [1, 2, 3],
        "entity_name": ["Alice", "Bob", "Charlie"],
        "category": ["Engineering", "Marketing", "Engineering"],
    })


@pytest.fixture
def sample_entities_schema() -> dict[str, str]:
    """The expected schema for entities_raw."""
    return {
        "entity_id": "int64",
        "entity_name": "object",
        "category": "object",
    }


# ---------------------------------------------------------
# Mock project module
# ---------------------------------------------------------

@pytest.fixture
def mock_project_module() -> SimpleNamespace:
    """
    A minimal project config module with all required attributes.
    Uses SimpleNamespace so attributes are accessible via dot notation.
    """
    return SimpleNamespace(
        DISPLAY_NAME="Test Project",
        SCHEMA_NAME="test_schema",
        AVAILABLE_TASKS=["Ingest Data", "Edit Data"],
        USER_EDITABLE_DATASETS=["entities_raw"],
        SCHEMA_MAP={
            "entities_raw": {
                "entity_id": "int64",
                "entity_name": "object",
                "category": "object",
            },
        },
        TRANSFORMATION_PIPELINES={},
        MERGE_KEYS={"entities_raw": "entity_id"},
        ENRICHMENT_COLUMNS={"entities_raw": {"course": "object"}},
        COLUMN_DROPDOWNS={"entities_raw": {"course": ["Math", "English"]}},
        EXPORTABLE_ASSETS=[],
        SHEET_MAP={},
        PROJECT_REQUIRES_PASSWORD=False,
    )
