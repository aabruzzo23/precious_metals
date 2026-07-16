"""
Project-specific tests for Project Alpha's build_master_roster transform.

Tests cover:
    - Status assignment (OH, IN, OUT)
    - Status transitions (IN -> OH, OH -> OUT)
    - Inbound column matching (only shared columns copied)
    - Outbound found in master vs not found (deltas)
    - Departed detection (DEPARTURE_DATE in past, gone from all sheets)
    - Enrichment column preservation across pipeline runs
    - First run with empty master
    - Deltas table structure
    - Column harmonization (aliases → canonical UPPERCASE)

Note on casing conventions:
    - Raw source fixtures use lowercase column names (entity_id, department, ...)
      because that's how upload files typically arrive. These get auto-converted
      to UPPERCASE canonical form by the harmonize_columns step in the transform.
    - Existing-master fixtures use UPPERCASE (ENTITY_ID, DEPARTMENT, ...) because
      they simulate the state of the master table, which stores canonical form.
    - Assertions on master output check UPPERCASE column names.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from projects.project_alpha.transforms import build_master_roster, harmonize_columns
from projects.project_alpha.config import MASTER_COLUMN_ALIASES


# Path to test data files relative to this test file.
TEST_DATA = Path(__file__).parent / "test_data"


# ---------------------------------------------------------
# Helpers
# ---------------------------------------------------------

def _empty_master() -> pd.DataFrame:
    """An empty DataFrame simulating first-run master."""
    return pd.DataFrame()


def _make_onhand(**overrides) -> pd.DataFrame:
    """Raw OnHand source (lowercase — gets harmonized to UPPERCASE)."""
    base = {
        "entity_id": [1, 2, 3],
        "entity_name": ["Alice", "Bob", "Charlie"],
        "department": ["Engineering", "Marketing", "Engineering"],
        "role": ["Developer", "Manager", "Lead"],
        "hire_date": ["2024-01-15", "2023-06-01", "2022-11-20"],
    }
    base.update(overrides)
    return pd.DataFrame(base)


def _make_inbound(**overrides) -> pd.DataFrame:
    """Raw Inbound source (lowercase — gets harmonized to UPPERCASE)."""
    base = {
        "entity_id": [4, 5],
        "entity_name": ["Diana", "Eve"],
        "origin_location": ["West Office", "South Campus"],
        "expected_arrival": ["2026-05-01", "2026-04-20"],
    }
    base.update(overrides)
    return pd.DataFrame(base)


def _make_outbound(**overrides) -> pd.DataFrame:
    """Raw Outbound source (lowercase — gets harmonized to UPPERCASE)."""
    base = {
        "entity_id": [2],
        "entity_name": ["Bob"],
        "destination": ["East Office"],
        "departure_date": ["2026-04-15"],
    }
    base.update(overrides)
    return pd.DataFrame(base)


def _empty_df_with_cols(cols: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=cols)


# =============================================================
# Column Harmonization (UPPERCASE refactor)
# =============================================================

class TestHarmonizeColumns:
    """Verify harmonize_columns renames source columns to canonical UPPERCASE."""

    def test_lowercase_alias_renamed_to_uppercase(self):
        df = pd.DataFrame({"entity_id": [1], "entity_name": ["Alice"]})
        result = harmonize_columns(df, MASTER_COLUMN_ALIASES)
        assert "ENTITY_ID" in result.columns
        assert "ENTITY_NAME" in result.columns
        assert "entity_id" not in result.columns

    def test_already_canonical_passes_through(self):
        df = pd.DataFrame({"ENTITY_ID": [1], "ENTITY_NAME": ["Alice"]})
        result = harmonize_columns(df, MASTER_COLUMN_ALIASES)
        assert "ENTITY_ID" in result.columns

    def test_mixed_case_alias_renamed(self):
        # "Entity_Id" is in the alias list for ENTITY_ID.
        df = pd.DataFrame({"Entity_Id": [1], "Name": ["Alice"]})
        result = harmonize_columns(df, MASTER_COLUMN_ALIASES)
        assert "ENTITY_ID" in result.columns
        assert "ENTITY_NAME" in result.columns

    def test_unknown_column_passes_through(self):
        df = pd.DataFrame({"entity_id": [1], "unknown_column": ["x"]})
        result = harmonize_columns(df, MASTER_COLUMN_ALIASES)
        assert "ENTITY_ID" in result.columns
        assert "unknown_column" in result.columns  # unchanged


# =============================================================
# Status Assignment
# =============================================================

class TestStatusAssignment:
    """Verify STATUS is set correctly based on source sheet."""

    def test_onhand_gets_oh(self):
        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            _empty_df_with_cols(["entity_id"]), _empty_master(),
        )
        master = result["master_roster"]
        alice = master[master["ENTITY_ID"] == 1].iloc[0]
        assert alice["STATUS"] == "OH"

    def test_inbound_gets_in(self):
        result = build_master_roster(
            _empty_df_with_cols(["entity_id", "entity_name", "department", "role", "hire_date"]),
            _make_inbound(), _empty_df_with_cols(["entity_id"]), _empty_master(),
        )
        master = result["master_roster"]
        diana = master[master["ENTITY_ID"] == 4].iloc[0]
        assert diana["STATUS"] == "IN"

    def test_outbound_overrides_oh(self):
        """A person on both OnHand and Outbound should be OUT."""
        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            _make_outbound(), _empty_master(),
        )
        master = result["master_roster"]
        bob = master[master["ENTITY_ID"] == 2].iloc[0]
        assert bob["STATUS"] == "OUT"

    def test_onhand_not_on_outbound_stays_oh(self):
        """A person on OnHand but NOT on Outbound stays OH."""
        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            _make_outbound(), _empty_master(),
        )
        master = result["master_roster"]
        alice = master[master["ENTITY_ID"] == 1].iloc[0]
        assert alice["STATUS"] == "OH"


# =============================================================
# Status Transitions
# =============================================================

class TestStatusTransitions:
    """Verify status changes across weekly pipeline runs."""

    def test_in_to_oh_when_person_appears_on_onhand(self):
        """Diana was IN last week. This week she's on OnHand -> OH."""
        # Simulate existing master with Diana as IN (UPPERCASE canonical form).
        existing = pd.DataFrame({
            "ENTITY_ID": [4],
            "ENTITY_NAME": ["Diana"],
            "DEPARTMENT": [pd.NA],
            "ROLE": [pd.NA],
            "HIRE_DATE": [pd.NA],
            "ORIGIN_LOCATION": ["West Office"],
            "EXPECTED_ARRIVAL": ["2026-05-01"],
            "DESTINATION": [pd.NA],
            "DEPARTURE_DATE": [pd.NA],
            "STATUS": ["IN"],
            "COURSE": ["Math 101"],
        })

        # This week Diana is on OnHand (raw lowercase).
        onhand = pd.DataFrame({
            "entity_id": [4],
            "entity_name": ["Diana"],
            "department": ["Sales"],
            "role": ["Analyst"],
            "hire_date": ["2026-05-01"],
        })

        result = build_master_roster(
            onhand, _empty_df_with_cols(["entity_id"]),
            _empty_df_with_cols(["entity_id"]), existing,
        )
        master = result["master_roster"]
        diana = master[master["ENTITY_ID"] == 4].iloc[0]

        assert diana["STATUS"] == "OH"
        assert diana["DEPARTMENT"] == "Sales"
        assert diana["COURSE"] == "Math 101"  # enrichment preserved

    def test_oh_to_out_when_person_appears_on_outbound(self):
        """Charlie was OH. This week he's on both OnHand and Outbound -> OUT."""
        result = build_master_roster(
            _make_onhand(),
            _empty_df_with_cols(["entity_id"]),
            pd.DataFrame({
                "entity_id": [3],
                "entity_name": ["Charlie"],
                "destination": ["West Office"],
                "departure_date": ["2026-05-20"],
            }),
            _empty_master(),
        )
        master = result["master_roster"]
        charlie = master[master["ENTITY_ID"] == 3].iloc[0]
        assert charlie["STATUS"] == "OUT"
        assert charlie["DESTINATION"] == "West Office"


# =============================================================
# Inbound Column Matching
# =============================================================

class TestInboundColumnMatching:
    """Verify inbound rows only copy shared columns to master."""

    def test_shared_columns_copied(self):
        result = build_master_roster(
            _empty_df_with_cols(["entity_id", "entity_name", "department", "role", "hire_date"]),
            _make_inbound(), _empty_df_with_cols(["entity_id"]), _empty_master(),
        )
        master = result["master_roster"]
        diana = master[master["ENTITY_ID"] == 4].iloc[0]

        assert diana["ENTITY_NAME"] == "Diana"
        assert diana["ORIGIN_LOCATION"] == "West Office"

    def test_nonshared_columns_are_blank(self):
        result = build_master_roster(
            _empty_df_with_cols(["entity_id", "entity_name", "department", "role", "hire_date"]),
            _make_inbound(), _empty_df_with_cols(["entity_id"]), _empty_master(),
        )
        master = result["master_roster"]
        diana = master[master["ENTITY_ID"] == 4].iloc[0]

        assert pd.isna(diana["DEPARTMENT"])
        assert pd.isna(diana["ROLE"])

    def test_inbound_already_on_onhand_skipped(self):
        """If entity_id is on both OnHand and Inbound, OnHand wins (OH)."""
        inbound_with_overlap = pd.DataFrame({
            "entity_id": [1],  # Alice is already on OnHand
            "entity_name": ["Alice"],
            "origin_location": ["Somewhere"],
            "expected_arrival": ["2026-06-01"],
        })
        result = build_master_roster(
            _make_onhand(), inbound_with_overlap,
            _empty_df_with_cols(["entity_id"]), _empty_master(),
        )
        master = result["master_roster"]

        # Alice should appear once with OH, not duplicated.
        alice_rows = master[master["ENTITY_ID"] == 1]
        assert len(alice_rows) == 1
        assert alice_rows.iloc[0]["STATUS"] == "OH"


# =============================================================
# Deltas
# =============================================================

class TestDeltas:
    """Verify deltas table captures anomalies correctly."""

    def test_outbound_not_in_master_creates_delta(self):
        """Frank is on Outbound but not on OnHand -> delta."""
        outbound_with_unknown = pd.DataFrame({
            "entity_id": [6],
            "entity_name": ["Frank"],
            "destination": ["North Branch"],
            "departure_date": ["2026-03-01"],
        })
        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            outbound_with_unknown, _empty_master(),
        )
        deltas = result["master_roster_deltas"]

        assert len(deltas) == 1
        assert deltas.iloc[0]["ENTITY_ID"] == 6
        assert deltas.iloc[0]["SOURCE_SHEET"] == "outbound"
        assert "Not found" in deltas.iloc[0]["ISSUE"]

    def test_departed_detection(self):
        """Previous OUT with past DEPARTURE_DATE, gone from all sheets -> delta."""
        existing = pd.DataFrame({
            "ENTITY_ID": [99],
            "ENTITY_NAME": ["Gone Gary"],
            "DEPARTMENT": [pd.NA],
            "ROLE": [pd.NA],
            "HIRE_DATE": [pd.NA],
            "ORIGIN_LOCATION": [pd.NA],
            "EXPECTED_ARRIVAL": [pd.NA],
            "DESTINATION": ["Far Away"],
            "DEPARTURE_DATE": ["2020-01-01"],  # in the past
            "STATUS": ["OUT"],
        })

        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            _empty_df_with_cols(["entity_id"]), existing,
        )
        deltas = result["master_roster_deltas"]

        departed = deltas[deltas["ENTITY_ID"] == 99]
        assert len(departed) == 1
        assert "Departed" in departed.iloc[0]["ISSUE"]

    def test_no_deltas_when_clean(self):
        """No deltas when everything matches cleanly."""
        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            _make_outbound(),  # Bob is on both OnHand and Outbound — matches
            _empty_master(),
        )
        deltas = result["master_roster_deltas"]
        assert len(deltas) == 0


# =============================================================
# Enrichment Preservation
# =============================================================

class TestEnrichmentPreservation:
    """Verify manually-entered columns survive pipeline runs."""

    def test_course_preserved_across_runs(self):
        existing = pd.DataFrame({
            "ENTITY_ID": [1, 2, 3],
            "ENTITY_NAME": ["Alice", "Bob", "Charlie"],
            "DEPARTMENT": ["Engineering", "Marketing", "Engineering"],
            "ROLE": ["Developer", "Manager", "Lead"],
            "HIRE_DATE": ["2024-01-15", "2023-06-01", "2022-11-20"],
            "ORIGIN_LOCATION": [pd.NA, pd.NA, pd.NA],
            "EXPECTED_ARRIVAL": [pd.NA, pd.NA, pd.NA],
            "DESTINATION": [pd.NA, pd.NA, pd.NA],
            "DEPARTURE_DATE": [pd.NA, pd.NA, pd.NA],
            "STATUS": ["OH", "OH", "OH"],
            "COURSE": ["Math 101", "English 201", pd.NA],
        })

        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            _empty_df_with_cols(["entity_id"]), existing,
        )
        master = result["master_roster"]

        alice = master[master["ENTITY_ID"] == 1].iloc[0]
        bob = master[master["ENTITY_ID"] == 2].iloc[0]
        charlie = master[master["ENTITY_ID"] == 3].iloc[0]

        assert alice["COURSE"] == "Math 101"
        assert bob["COURSE"] == "English 201"
        assert pd.isna(charlie["COURSE"])

    def test_new_person_gets_blank_enrichment(self):
        result = build_master_roster(
            _make_onhand(), _make_inbound(),
            _empty_df_with_cols(["entity_id"]), _empty_master(),
        )
        master = result["master_roster"]
        diana = master[master["ENTITY_ID"] == 4].iloc[0]
        assert pd.isna(diana["COURSE"])


# =============================================================
# First Run (Empty Master)
# =============================================================

class TestFirstRun:
    """Verify behavior when master_roster is empty (first pipeline run)."""

    def test_first_run_creates_master_from_all_sheets(self):
        result = build_master_roster(
            _make_onhand(), _make_inbound(), _make_outbound(), _empty_master(),
        )
        master = result["master_roster"]

        # OnHand: 3, Inbound: 2, Bob is on both OnHand+Outbound = 5 unique
        assert len(master) == 5

        ids = set(master["ENTITY_ID"])
        assert ids == {1, 2, 3, 4, 5}

    def test_first_run_enrichment_columns_exist_as_blank(self):
        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            _empty_df_with_cols(["entity_id"]), _empty_master(),
        )
        master = result["master_roster"]
        assert "COURSE" in master.columns

    def test_returns_both_master_and_deltas(self):
        result = build_master_roster(
            _make_onhand(), _empty_df_with_cols(["entity_id"]),
            _empty_df_with_cols(["entity_id"]), _empty_master(),
        )
        assert "master_roster" in result
        assert "master_roster_deltas" in result


# =============================================================
# Test Data Files (integration-style with real Excel)
# =============================================================

class TestWithTestDataFiles:
    """Tests using the actual test Excel files in test_data/."""

    def test_week1_file_loads_all_sheets(self):
        from data_access.extract import read_excel_sheets

        sheet_map = {
            "OnHand": "onhand_raw",
            "Inbound": "inbound_raw",
            "Outbound": "outbound_raw",
        }
        path = TEST_DATA / "test_roster_week1.xlsx"
        result = read_excel_sheets(path, sheet_map)

        assert set(result.keys()) == {"onhand_raw", "inbound_raw", "outbound_raw"}
        assert len(result["onhand_raw"]) == 3
        assert len(result["inbound_raw"]) == 2
        assert len(result["outbound_raw"]) == 2

    def test_week1_pipeline_produces_correct_master(self):
        from data_access.extract import read_excel_sheets

        sheet_map = {
            "OnHand": "onhand_raw",
            "Inbound": "inbound_raw",
            "Outbound": "outbound_raw",
        }
        tables = read_excel_sheets(TEST_DATA / "test_roster_week1.xlsx", sheet_map)

        result = build_master_roster(
            tables["onhand_raw"], tables["inbound_raw"],
            tables["outbound_raw"], _empty_master(),
        )
        master = result["master_roster"]
        deltas = result["master_roster_deltas"]

        # 5 in master (Alice OH, Bob OUT, Charlie OH, Diana IN, Eve IN)
        assert len(master) == 5

        bob = master[master["ENTITY_ID"] == 2].iloc[0]
        assert bob["STATUS"] == "OUT"

        # Frank should be in deltas (outbound, not in master)
        frank_delta = deltas[deltas["ENTITY_ID"] == 6]
        assert len(frank_delta) == 1
