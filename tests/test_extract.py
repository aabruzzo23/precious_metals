"""
Unit tests for data_access/extract.py

Tests cover:
    - read_excel_sheets: multi-sheet mapping and error handling
"""

from __future__ import annotations

from io import BytesIO

import pandas as pd
import pytest

from data_access.extract import read_excel_sheets


def _make_excel_bytes(sheet_data: dict[str, pd.DataFrame]) -> BytesIO:
    """Helper: create an in-memory Excel file from a dict of sheet DataFrames."""
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for sheet_name, df in sheet_data.items():
            df.to_excel(writer, sheet_name=sheet_name, index=False)
    buf.seek(0)
    return buf


class TestReadExcelSheets:
    """Tests for read_excel_sheets."""

    def test_all_sheets_matched(self):
        """All mapped sheets found and returned."""
        excel = _make_excel_bytes({
            "Roster": pd.DataFrame({"id": [1, 2]}),
            "Grades": pd.DataFrame({"score": [90, 85]}),
        })
        sheet_map = {"Roster": "students_raw", "Grades": "grades_raw"}

        result = read_excel_sheets(excel, sheet_map)

        assert set(result.keys()) == {"students_raw", "grades_raw"}
        assert len(result["students_raw"]) == 2
        assert len(result["grades_raw"]) == 2

    def test_partial_match(self):
        """Only matched sheets are returned; unmatched are skipped."""
        excel = _make_excel_bytes({
            "Roster": pd.DataFrame({"id": [1]}),
            "OtherSheet": pd.DataFrame({"data": [99]}),
        })
        sheet_map = {"Roster": "students_raw", "Attendance": "attendance_raw"}

        result = read_excel_sheets(excel, sheet_map)

        assert set(result.keys()) == {"students_raw"}
        assert "attendance_raw" not in result

    def test_no_match_raises(self):
        """ValueError when no sheet names match the map."""
        excel = _make_excel_bytes({
            "Sheet1": pd.DataFrame({"id": [1]}),
        })
        sheet_map = {"Roster": "students_raw"}

        with pytest.raises(ValueError, match="No matching sheets found"):
            read_excel_sheets(excel, sheet_map)

    def test_case_sensitive_matching(self):
        """Sheet name matching is case-sensitive."""
        excel = _make_excel_bytes({
            "roster": pd.DataFrame({"id": [1]}),
        })
        sheet_map = {"Roster": "students_raw"}

        with pytest.raises(ValueError, match="No matching sheets found"):
            read_excel_sheets(excel, sheet_map)

    def test_extra_sheets_in_file_ignored(self):
        """Sheets in the file but not in the map are silently ignored."""
        excel = _make_excel_bytes({
            "Roster": pd.DataFrame({"id": [1]}),
            "Notes": pd.DataFrame({"text": ["hello"]}),
            "Summary": pd.DataFrame({"total": [100]}),
        })
        sheet_map = {"Roster": "students_raw"}

        result = read_excel_sheets(excel, sheet_map)

        assert set(result.keys()) == {"students_raw"}
