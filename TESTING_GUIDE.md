# Curio - Testing Guide

## Quick Start

Run all tests from the project root:

```bash
cd Curio
python -m pytest tests/ projects/ -v
```

Expected output: `59 passed` with details for each test.

---

## How the Test Suite is Organized

Tests live in two locations — platform-level tests are generic and reusable, while project-level tests contain business-specific logic and test data.

```
tests/                                   # Platform-agnostic tests
├── conftest.py                          # Shared fixtures (sample data, mock configs)
├── test_validators.py                   # Column and config validation logic
├── test_archive_and_changes.py          # Archive naming + data editor change detection
├── test_extract.py                      # Multi-sheet Excel reading
└── test_smoke.py                        # Import checks + project discovery

projects/
└── project_alpha/
    └── tests/                           # Project-specific tests
        ├── test_transforms.py           # build_master_roster merge logic
        └── test_data/                   # Test Excel/CSV files
            ├── test_roster_week1.xlsx   # Week 1 initial drop
            ├── test_roster_week2.xlsx   # Week 2 updated drop
            ├── test_multi_sheet.xlsx    # Multi-sheet ingestion test
            ├── test_roster_v1.csv       # Upsert baseline test
            └── test_roster_v2.csv       # Upsert archive test
```

### Why Two Locations?

- **`tests/`** — tests for generic platform code (validators, extract, archive naming, imports). These don't reference any project-specific transform logic.
- **`projects/*/tests/`** — tests for project-specific business logic (merge rules, status assignment, enrichment preservation). When you add a new project, its tests come with it.

### Three Layers

| Layer | What It Tests | Needs Database? | Speed |
|-------|--------------|----------------|-------|
| **Unit** | Pure logic — validators, naming, change detection, transforms | No | < 1 second |
| **Smoke** | Imports, settings, project config wiring | No | < 1 second |
| **Integration** | DB reads/writes, upsert archive (future) | Yes | Slower |

Currently all 59 tests are unit or smoke — no database needed.

---

## What Each Test File Covers

### tests/test_validators.py (10 tests)

Tests `core/validators.py` — the functions that validate uploaded data and project configs.

**validate_dataframe_columns:**
- Exact column match passes
- Missing columns raise `SchemaValidationError`
- Extra columns raise `SchemaValidationError`
- When both missing and extra exist, missing is reported first
- Empty DataFrame with correct column names passes
- Column order doesn't matter

**validate_project_module:**
- Valid config module passes
- Missing any required attribute (`DISPLAY_NAME`, `SCHEMA_NAME`, `SCHEMA_MAP`, etc.) raises `ProjectConfigError`
- Optional attributes (`MERGE_KEYS`, `ENRICHMENT_COLUMNS`, `COLUMN_DROPDOWNS`) are not required

### tests/test_archive_and_changes.py (11 tests)

Tests pure logic with no database or Streamlit dependencies.

**DataRegistry._archive_naming:**
- Standard case: `("project_alpha", "entities_raw")` → `("project_alpha", "entities_raw_archived")`
- Archive table stays in the same schema as the source
- Works for any project/table name

**_compute_change_summary (from data_editor.py):**
- No changes → `has_changes: False`
- Rows added → counted correctly
- Rows deleted → counted correctly
- Cell modifications → detected by positional comparison
- Mixed changes (adds + modifications) → both counted
- Empty DataFrames handled gracefully
- Extra columns in edited df don't cause false positives

### tests/test_extract.py (5 tests)

Tests `data_access/extract.py` — the multi-sheet Excel reader.

- All mapped sheets found and returned as `{table_name: DataFrame}`
- Partial match: only matched sheets returned, unmatched skipped
- No matches raises `ValueError` with helpful message
- Sheet name matching is case-sensitive (`"roster"` ≠ `"Roster"`)
- Extra sheets in the file (not in `SHEET_MAP`) are silently ignored

Uses an in-memory Excel file (BytesIO) so no files are created on disk.

### tests/test_smoke.py (14 tests)

Verifies that the application can start without import errors.

**Import checks:**
- `settings.py` loads and has expected attributes
- All exception types are importable and are subclasses of `Exception`
- All validator functions are callable
- All extract functions are callable
- `DataRegistry` has the expected methods (`get_asset`, `save_asset`, `upsert_with_archive`)
- `ALL_PROJECTS` dict is populated

**Project discovery:**
- Every registered project (except known incomplete ones) passes `validate_project_module`
- `project_beta` is skipped as a known incomplete project

### projects/project_alpha/tests/test_transforms.py (19 tests)

Tests the `build_master_roster` transform function — the core ELT pipeline logic.

**Status assignment (4 tests):**
- OnHand personnel get STATUS = "OH"
- Inbound personnel get STATUS = "IN"
- Outbound overrides OnHand (person on both → "OUT")
- OnHand personnel not on outbound stay "OH"

**Status transitions (2 tests):**
- IN → OH when person appears on OnHand in a later week
- OH → OUT when person appears on Outbound
- Enrichment columns (course) preserved during transitions

**Inbound column matching (3 tests):**
- Shared columns between inbound and master are copied
- Non-shared columns (department, role) are left blank
- Person already on OnHand is not duplicated from inbound

**Deltas (3 tests):**
- Outbound person not found in master → added to deltas table
- Previous "OUT" with past departure_date, gone from all sheets → flagged as "Departed"
- No deltas when everything matches cleanly

**Enrichment preservation (2 tests):**
- Course values preserved across pipeline runs
- New personnel get blank enrichment columns

**First run with empty master (3 tests):**
- Creates master from all 3 sheets on first pipeline run
- Enrichment columns exist as blank
- Returns both master_roster and master_roster_deltas

**Test data file integration (2 tests):**
- Week 1 Excel file loads all 3 sheets correctly
- Week 1 pipeline produces correct master (5 rows) and deltas (Frank flagged)

---

## Key Concepts

### conftest.py — Shared Fixtures

Fixtures are reusable test inputs defined once and injected into any test that needs them:

```python
# In conftest.py
@pytest.fixture
def sample_entities_df():
    return pd.DataFrame({
        "entity_id": [1, 2, 3],
        "entity_name": ["Alice", "Bob", "Charlie"],
        "category": ["Engineering", "Marketing", "Engineering"],
    })

# In any test file — just add it as a parameter
def test_something(sample_entities_df):
    assert len(sample_entities_df) == 3
```

Available fixtures:
- `sample_entities_df` — small DataFrame matching `entities_raw` schema
- `sample_entities_schema` — the expected column schema dict
- `mock_project_module` — a complete project config with all required + optional attributes

### pytest.ini — Configuration

```ini
[pytest]
testpaths = tests projects    # Discovers tests in both locations
pythonpath = .                 # Add project root to Python path
markers =
    unit: Fast tests with no external dependencies
    integration: Tests that require a database connection
    smoke: Quick checks that imports and wiring work
```

### Running Specific Tests

```bash
# Run all tests (both platform and project-specific)
python -m pytest tests/ projects/ -v

# Run only platform tests
python -m pytest tests/ -v

# Run only project_alpha tests
python -m pytest projects/project_alpha/tests/ -v

# Run only one file
python -m pytest tests/test_validators.py -v

# Run only one test class
python -m pytest projects/project_alpha/tests/test_transforms.py::TestStatusAssignment -v

# Run only one specific test
python -m pytest projects/project_alpha/tests/test_transforms.py::TestDeltas::test_departed_detection -v

# Run by marker (when markers are applied)
python -m pytest -m smoke -v
python -m pytest -m unit -v

# Run with short traceback on failures
python -m pytest tests/ projects/ -v --tb=short

# Run and stop on first failure
python -m pytest tests/ projects/ -v -x
```

---

## Adding New Tests

### Where to Put Them

- **New generic platform feature** (validator, extract helper, service method) → `tests/test_<module>.py`
- **New project-specific transform or business logic** → `projects/<project>/tests/test_<feature>.py`
- **New project onboarding** → create `projects/<project>/tests/` with `__init__.py` and test files
- **Test data files** (Excel, CSV) → `projects/<project>/tests/test_data/`

### Test Naming Convention

```
# Platform tests
tests/test_<module_name>.py

# Project-specific tests
projects/<project>/tests/test_<feature>.py

class Test<FeatureName>:
    def test_<scenario>_<expected_behavior>(self):
```

Example:
```python
class TestStatusTransitions:
    def test_in_to_oh_when_person_appears_on_onhand(self):
        ...
```

### Using Fixtures

If your test needs sample data, add a fixture to the appropriate `conftest.py`:

- **Platform fixtures** → `tests/conftest.py` (shared across all tests)
- **Project fixtures** → `projects/<project>/tests/conftest.py` (project-specific only)

```python
@pytest.fixture
def my_new_fixture():
    return {"some": "data"}
```

Then use it in any test by adding it as a parameter — pytest injects it automatically.

---

## Test Data Files

Test data files for each project live in `projects/<project>/tests/test_data/`. These serve two purposes:

1. **Automated tests** reference them via `Path(__file__).parent / "test_data"` for file-based tests
2. **Manual testing** — you can upload them through the Streamlit UI to test the full workflow

Current test data for Project Alpha:

| File | Purpose |
|------|---------|
| `test_roster_week1.xlsx` | Week 1 initial drop (OnHand: 3, Inbound: 2, Outbound: 2) |
| `test_roster_week2.xlsx` | Week 2 updated drop (Diana arrives, Grace new, Charlie outbound) |
| `test_multi_sheet.xlsx` | Earlier multi-sheet ingestion test |
| `test_roster_v1.csv` | Upsert baseline (5 entities) |
| `test_roster_v2.csv` | Upsert archive test (2 removed, 1 added) |

---

## Known Gaps (Future Work)

| Area | What's Missing | Why It Matters |
|------|---------------|----------------|
| **Integration tests** | `DataRegistry` methods against a real test DB | Catches SQL/schema issues that unit tests can't |
| **Upsert logic** | End-to-end upsert_with_archive test | Most complex code path, highest risk |
| **Streamlit components** | No UI component tests | Hard to test (requires Streamlit test runner) |
| **manage.py CLI** | No subprocess tests for CLI commands | Would catch broken wiring in CLI layer |
| **Week 2 pipeline test** | Week 2 test data file exists but no automated test yet | Would verify status transitions + enrichment with real files |

Integration tests require Phase 2 (environment separation with a test database) before they can be safely implemented.
