"""
Unit tests for core/validators.py

Tests cover:
    - validate_dataframe_columns: exact column matching
    - validate_project_module: required config attribute checks
"""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from core.validators import validate_dataframe_columns, validate_project_module
from core.exceptions import SchemaValidationError, ProjectConfigError


# =============================================================
# validate_dataframe_columns
# =============================================================

class TestValidateDataframeColumns:
    """Tests for validate_dataframe_columns."""

    def test_exact_match_passes(self, sample_entities_df, sample_entities_schema):
        """No error when columns match exactly."""
        validate_dataframe_columns(sample_entities_df, sample_entities_schema)

    def test_missing_column_raises(self, sample_entities_schema):
        """SchemaValidationError when a required column is absent."""
        df = pd.DataFrame({
            "entity_id": [1],
            "entity_name": ["Alice"],
            # "category" is missing
        })

        with pytest.raises(SchemaValidationError, match="Missing required columns"):
            validate_dataframe_columns(df, sample_entities_schema)

    def test_extra_column_raises(self, sample_entities_df, sample_entities_schema):
        """SchemaValidationError when an unexpected column is present."""
        df = sample_entities_df.copy()
        df["unexpected_col"] = "extra"

        with pytest.raises(SchemaValidationError, match="Unexpected columns"):
            validate_dataframe_columns(df, sample_entities_schema)

    def test_missing_and_extra_reports_missing_first(self):
        """When both missing and extra exist, missing is raised first."""
        schema = {"col_a": "int64", "col_b": "object"}
        df = pd.DataFrame({"col_a": [1], "col_c": ["extra"]})

        with pytest.raises(SchemaValidationError, match="Missing required columns"):
            validate_dataframe_columns(df, schema)

    def test_empty_df_with_correct_columns_passes(self, sample_entities_schema):
        """An empty DataFrame with the right column names passes."""
        df = pd.DataFrame(columns=["entity_id", "entity_name", "category"])
        validate_dataframe_columns(df, sample_entities_schema)

    def test_empty_schema_with_empty_df_passes(self):
        """Both empty schema and empty DataFrame passes."""
        validate_dataframe_columns(pd.DataFrame(), {})

    def test_empty_schema_with_columns_raises(self):
        """Extra columns against an empty schema raises."""
        df = pd.DataFrame({"col_a": [1]})

        with pytest.raises(SchemaValidationError, match="Unexpected columns"):
            validate_dataframe_columns(df, {})

    def test_column_order_does_not_matter(self, sample_entities_schema):
        """Columns in a different order still pass."""
        df = pd.DataFrame({
            "category": ["Engineering"],
            "entity_id": [1],
            "entity_name": ["Alice"],
        })
        validate_dataframe_columns(df, sample_entities_schema)


# =============================================================
# validate_project_module
# =============================================================

class TestValidateProjectModule:
    """Tests for validate_project_module."""

    def test_valid_module_passes(self, mock_project_module):
        """No error when all required attributes exist."""
        validate_project_module("test_project", mock_project_module)

    def test_missing_display_name_raises(self, mock_project_module):
        """ProjectConfigError when DISPLAY_NAME is missing."""
        del mock_project_module.DISPLAY_NAME

        with pytest.raises(ProjectConfigError, match="DISPLAY_NAME"):
            validate_project_module("test_project", mock_project_module)

    def test_missing_schema_name_raises(self, mock_project_module):
        """ProjectConfigError when SCHEMA_NAME is missing."""
        del mock_project_module.SCHEMA_NAME

        with pytest.raises(ProjectConfigError, match="SCHEMA_NAME"):
            validate_project_module("test_project", mock_project_module)

    def test_missing_schema_map_raises(self, mock_project_module):
        """ProjectConfigError when SCHEMA_MAP is missing."""
        del mock_project_module.SCHEMA_MAP

        with pytest.raises(ProjectConfigError, match="SCHEMA_MAP"):
            validate_project_module("test_project", mock_project_module)

    def test_missing_multiple_attrs_reports_first(self):
        """When multiple attrs are missing, the first one is reported."""
        module = SimpleNamespace()

        with pytest.raises(ProjectConfigError, match="DISPLAY_NAME"):
            validate_project_module("empty_project", module)

    def test_optional_attrs_not_required(self, mock_project_module):
        """Optional attrs like MERGE_KEYS and ENRICHMENT_COLUMNS are not required."""
        del mock_project_module.MERGE_KEYS
        del mock_project_module.ENRICHMENT_COLUMNS
        del mock_project_module.COLUMN_DROPDOWNS

        validate_project_module("test_project", mock_project_module)
