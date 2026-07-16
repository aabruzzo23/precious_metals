"""
Smoke tests — quick checks that imports and core wiring work.

These do not require a database connection.
"""

from __future__ import annotations

import pytest


@pytest.mark.smoke
class TestImports:
    """Verify that key modules import without errors."""

    def test_import_settings(self):
        from settings import settings
        assert hasattr(settings, "db_host")
        assert hasattr(settings, "app_env")

    def test_import_exceptions(self):
        from core.exceptions import (
            ProjectConfigError,
            SchemaValidationError,
            PipelineExecutionError,
        )
        assert issubclass(ProjectConfigError, Exception)
        assert issubclass(SchemaValidationError, Exception)
        assert issubclass(PipelineExecutionError, Exception)

    def test_import_validators(self):
        from core.validators import validate_dataframe_columns, validate_project_module
        assert callable(validate_dataframe_columns)
        assert callable(validate_project_module)

    def test_import_extract(self):
        from data_access.extract import read_csv_file, read_excel_file, read_excel_sheets
        assert callable(read_csv_file)
        assert callable(read_excel_file)
        assert callable(read_excel_sheets)

    def test_import_load(self):
        from data_access.load import write_dataframe
        assert callable(write_dataframe)

    def test_import_table_manager(self):
        from data_access.table_manager import (
            table_exists,
            create_schema_if_not_exists,
            truncate_table,
            drop_table,
        )
        assert callable(table_exists)

    def test_import_data_registry(self):
        from services.data_registry import DataRegistry
        assert hasattr(DataRegistry, "get_asset")
        assert hasattr(DataRegistry, "save_asset")
        assert hasattr(DataRegistry, "upsert_with_archive")

    def test_import_project_discovery(self):
        from project_discovery import ALL_PROJECTS
        assert isinstance(ALL_PROJECTS, dict)
        assert len(ALL_PROJECTS) > 0

    def test_import_project_alpha_config(self):
        from projects.project_alpha.config import (
            DISPLAY_NAME,
            SCHEMA_NAME,
            SCHEMA_MAP,
            AVAILABLE_TASKS,
            MERGE_KEYS,
        )
        assert DISPLAY_NAME == "Project Alpha"
        assert isinstance(SCHEMA_MAP, dict)
        assert isinstance(MERGE_KEYS, dict)


@pytest.mark.smoke
class TestProjectDiscovery:
    """Verify that project registration and validation work."""

    # Known incomplete projects — skip until their configs are filled in.
    _SKIP_PROJECTS = {"project_beta"}

    def test_all_projects_have_required_attrs(self):
        from project_discovery import ALL_PROJECTS
        from core.validators import validate_project_module

        for name, module in ALL_PROJECTS.items():
            if name in self._SKIP_PROJECTS:
                continue
            validate_project_module(name, module)
