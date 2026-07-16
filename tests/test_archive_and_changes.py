"""
Unit tests for archive naming convention and change summary computation.

These test pure logic with no database or Streamlit dependencies.
"""

from __future__ import annotations

import pandas as pd
import pytest

from services.data_registry import DataRegistry
from components.data_editor import _compute_change_summary


# =============================================================
# DataRegistry._archive_naming
# =============================================================

class TestArchiveNaming:
    """Tests for the archive naming convention."""

    def test_standard_naming(self):
        """Archive table stays in the same schema with _archived suffix."""
        schema, table = DataRegistry._archive_naming("project_alpha", "entities_raw")
        assert schema == "project_alpha"
        assert table == "entities_raw_archived"

    def test_different_project(self):
        """Works for any project schema name."""
        schema, table = DataRegistry._archive_naming("project_beta", "students")
        assert schema == "project_beta"
        assert table == "students_archived"

    def test_already_archived_name(self):
        """Archiving an already-archived table just appends again."""
        schema, table = DataRegistry._archive_naming("my_schema", "data_archived")
        assert schema == "my_schema"
        assert table == "data_archived_archived"


# =============================================================
# _compute_change_summary
# =============================================================

class TestComputeChangeSummary:
    """Tests for the data editor change summary logic."""

    def test_no_changes(self):
        """Identical DataFrames report no changes."""
        df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        result = _compute_change_summary(df, df.copy())

        assert result["rows_added"] == 0
        assert result["rows_deleted"] == 0
        assert result["rows_modified"] == 0
        assert result["has_changes"] is False

    def test_rows_added(self):
        """Detects added rows."""
        original = pd.DataFrame({"a": [1, 2]})
        edited = pd.DataFrame({"a": [1, 2, 3, 4]})
        result = _compute_change_summary(original, edited)

        assert result["rows_added"] == 2
        assert result["rows_deleted"] == 0
        assert result["has_changes"] is True

    def test_rows_deleted(self):
        """Detects deleted rows."""
        original = pd.DataFrame({"a": [1, 2, 3, 4]})
        edited = pd.DataFrame({"a": [1, 2]})
        result = _compute_change_summary(original, edited)

        assert result["rows_deleted"] == 2
        assert result["rows_added"] == 0
        assert result["has_changes"] is True

    def test_rows_modified(self):
        """Detects modified cell values."""
        original = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        edited = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "CHANGED", "z"]})
        result = _compute_change_summary(original, edited)

        assert result["rows_modified"] == 1
        assert result["rows_added"] == 0
        assert result["rows_deleted"] == 0
        assert result["has_changes"] is True

    def test_mixed_changes(self):
        """Additions and modifications detected together."""
        original = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        edited = pd.DataFrame({"a": [1, 2, 3], "b": ["CHANGED", "y", "z"]})
        result = _compute_change_summary(original, edited)

        assert result["rows_added"] == 1
        assert result["rows_modified"] == 1
        assert result["has_changes"] is True

    def test_empty_original(self):
        """Adding rows to an empty original."""
        original = pd.DataFrame({"a": []})
        edited = pd.DataFrame({"a": [1, 2]})
        result = _compute_change_summary(original, edited)

        assert result["rows_added"] == 2
        assert result["has_changes"] is True

    def test_both_empty(self):
        """Two empty DataFrames report no changes."""
        original = pd.DataFrame({"a": []})
        edited = pd.DataFrame({"a": []})
        result = _compute_change_summary(original, edited)

        assert result["has_changes"] is False

    def test_different_column_sets_handled(self):
        """Handles DataFrames where edited has an extra column gracefully."""
        original = pd.DataFrame({"a": [1, 2]})
        edited = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        result = _compute_change_summary(original, edited)

        # Same row count, only compares common columns — no modification detected
        assert result["rows_modified"] == 0
        assert result["has_changes"] is False
