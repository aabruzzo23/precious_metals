# ---------------------------------------------------------
"""
Central service for physical data access.

This class is generic:
- it does not know business rules
- it uses project config definitions supplied at runtime

Supported write modes:
- append, replace, fail, truncate_append  (via save_asset)
- upsert_archive  (via upsert_with_archive)
"""
# ---------------------------------------------------------

from __future__ import annotations

import logging
import pandas as pd
from sqlalchemy import inspect
from datetime import datetime, timezone, timedelta

# US Eastern Standard Time (UTC-5).
# Change this if the platform operates in a different timezone.
_EST = timezone(timedelta(hours=-5))
from core.exceptions import SchemaValidationError
from data_access.db import get_engine
from data_access.load import write_dataframe
from data_access.table_manager import (
    create_schema_if_not_exists,
    table_exists,
)

logger = logging.getLogger(__name__)


class DataRegistry:
    """
    Handles:
    - schema creation
    - table initialization
    - table reads
    - table writes
    """

    def __init__(self, all_projects: dict):
        self.engine = get_engine()
        self.all_projects = all_projects

    def ensure_all_physical_tables_exist(self) -> None:
        """
        Create missing schemas and starter tables for all registered projects.

        This implementation creates empty tables using each project's SCHEMA_MAP.
        That keeps table definitions project-specific while the process remains generic.
        """
        for project_name, project_module in self.all_projects.items():
            schema_name = project_module.SCHEMA_NAME
            create_schema_if_not_exists(self.engine, schema_name)

            for table_name, schema_def in project_module.SCHEMA_MAP.items():
                if not inspect(self.engine).has_table(table_name, schema=schema_name):
                    empty_df = pd.DataFrame(
                        {
                            column_name: pd.Series(dtype=dtype)
                            for column_name, dtype in schema_def.items()
                        }
                    )

                    # save_asset() always stamps an updated_at column on write, so
                    # the created table must have it — otherwise an append into a
                    # sync-created table (e.g. an API fetch, load_mode="append")
                    # fails with 'column "updated_at" does not exist'. replace
                    # mode never hit this because it drops and recreates the table
                    # from the DataFrame, which already carries the stamp.
                    # tz-aware so it maps to TIMESTAMPTZ, matching the tz-aware
                    # value save_asset writes. Kept out of SCHEMA_MAP because it is
                    # a system column, not part of the user-validated schema.
                    empty_df["updated_at"] = pd.Series(dtype="datetime64[ns, UTC]")

                    empty_df.to_sql(
                        name=table_name,
                        con=self.engine,
                        schema=schema_name,
                        if_exists="replace",
                        index=False,
                    )

                    logger.info("Created table: %s.%s", schema_name, table_name)

    def get_asset(self, schema_name: str, table_name: str) -> pd.DataFrame:
        """
        Read/retrieve a database table into a pandas DataFrame.

        Parameters
        ----------
        schema_name : str
            Database schema name (e.g., 'personnel_readiness').

        table_name : str
            Table name to retrieve (e.g., 'curated_readiness').

        Returns
        -------
        pandas.DataFrame
            The full table loaded into memory.

        Notes
        -----
        This method is used by:
        - Export workflows
        - Edit workflows
        - Future dataset browsing features
        """
        
        full_table_name = f'"{schema_name}"."{table_name}"'
        query = f"SELECT * FROM {full_table_name}"
        return pd.read_sql(query, self.engine)

    def save_asset(
        self,
        schema_name: str,
        table_name: str,
        df: pd.DataFrame,
        load_mode: str = "replace",
    ) -> None:
        """
        Save a DataFrame into the target table.

        This method ensures the target schema exists before attempting to write.

        Why this matters
        ----------------
        New projects may reference schemas that have not yet been manually created.
        By creating the schema dynamically here, the ingestion workflow becomes
        more self-sufficient and easier to onboard.

        Supported load modes
        --------------------
        append
            Add rows to an existing table.

        replace
            Replace the target table completely.

        fail
            Raise an error if the target table already exists.

        truncate_append
            Starter implementation currently behaves like replace.
            This can later be expanded to an explicit truncate + append pattern.
        """
        # ---------------------------------------------------------
        # Ensure the target schema exists before writing.
        # This allows first-time ingestion into a brand-new project schema.
        # ---------------------------------------------------------
        create_schema_if_not_exists(self.engine, schema_name)

        df_to_save = df.copy()  # avoid mutating upstream DataFrame

        # Always stamp ingestion time
        df_to_save["updated_at"] = datetime.now(_EST)

        if load_mode == "truncate_append":
            # Starter implementation:
            # behaves like replace for now.
            write_dataframe(
                df_to_save,
                self.engine,
                table_name,
                schema_name,
                if_exists="replace",
            )

        elif load_mode in {"append", "replace", "fail"}:
            write_dataframe(
                df_to_save,
                self.engine,
                table_name,
                schema_name,
                if_exists=load_mode,
            )

        else:
            raise ValueError(f"Unsupported load mode: {load_mode}")
        
    
    def get_last_updated_timestamp(self, schema_name: str, table_name: str):
        """
        Returns the most recent update timestamp for a table.

        Assumes table has a column called 'updated_at'.
        """
        full_table_name = f'"{schema_name}"."{table_name}"'
        query = f"SELECT MAX(updated_at) AS last_updated FROM {full_table_name}"

        try:
            result = pd.read_sql(query, self.engine)

            if not result.empty and result["last_updated"].iloc[0] is not None:
                return result["last_updated"].iloc[0]

        except Exception:
            return None

        return None

    # =============================================================
    # UPSERT WITH ARCHIVE
    # =============================================================

    @staticmethod
    def _archive_naming(schema_name: str, table_name: str) -> tuple[str, str]:
        """
        Derive archive schema and table names from the source names.

        Convention:
            schema  -> same as source (keeps everything in one project schema)
            table   -> {table_name}_archived
        """
        return schema_name, f"{table_name}_archived"

    def _ensure_archive_table_exists(
        self,
        archive_schema: str,
        archive_table: str,
        source_df: pd.DataFrame,
    ) -> None:
        """
        Dynamically create the archive schema and table on first use.

        The table structure is inferred from the live source DataFrame
        (not from SCHEMA_MAP) so enrichment columns are included automatically.
        An extra ``archived_at`` timestamp column is appended.
        """
        create_schema_if_not_exists(self.engine, archive_schema)

        if not table_exists(self.engine, archive_table, archive_schema):
            empty = source_df.head(0).copy()
            empty["archived_at"] = pd.Series(dtype="datetime64[ns, UTC]")
            empty.to_sql(
                name=archive_table,
                con=self.engine,
                schema=archive_schema,
                if_exists="fail",
                index=False,
            )
            logger.info(
                "Created archive table: %s.%s", archive_schema, archive_table
            )

    def _load_archive(
        self,
        archive_schema: str,
        archive_table: str,
    ) -> pd.DataFrame | None:
        """
        Load the archive table if it exists, otherwise return None.
        """
        if not table_exists(self.engine, archive_table, archive_schema):
            return None
        return self.get_asset(archive_schema, archive_table)

    def upsert_with_archive(
        self,
        schema_name: str,
        table_name: str,
        uploaded_df: pd.DataFrame,
        key_column: str,
        enrichment_columns: dict[str, str] | None = None,
    ) -> dict[str, int]:
        """
        Upsert uploaded data into the active table with archival of missing rows
        and automatic re-activation of returning records.

        Parameters
        ----------
        schema_name : str
            Database schema of the active table.

        table_name : str
            Active table name.

        uploaded_df : pd.DataFrame
            Newly uploaded data to merge in.

        key_column : str
            Column used to match rows between upload and existing data.

        enrichment_columns : dict[str, str] | None
            Column names that were manually enriched (e.g., {"course": "object"}).
            These are preserved on update and restored from archive on re-activation.

        Returns
        -------
        dict[str, int]
            Summary with keys: updated, archived, reactivated, new.
        """
        preserve_cols = set((enrichment_columns or {}).keys())
        archive_schema, archive_table = self._archive_naming(schema_name, table_name)

        # ---------------------------------------------------------
        # Load existing active data
        # ---------------------------------------------------------
        create_schema_if_not_exists(self.engine, schema_name)

        if table_exists(self.engine, table_name, schema_name):
            existing_df = self.get_asset(schema_name, table_name)
        else:
            existing_df = pd.DataFrame()

        # ---------------------------------------------------------
        # Categorise rows
        # ---------------------------------------------------------
        if key_column not in uploaded_df.columns:
            raise SchemaValidationError(
                f"Merge key '{key_column}' is not a column of the uploaded data "
                f"(found: {list(uploaded_df.columns)}). Check that MERGE_KEYS "
                f"matches the casing in SCHEMA_MAP for '{table_name}'."
            )

        uploaded_keys = set(uploaded_df[key_column].dropna())

        # A missing key column on a populated table must not be read as "there
        # is nothing here". Step 4 rebuilds the active table from upload-derived
        # rows only, so an empty existing_keys means every existing row is
        # dropped — and because keys_to_archive is also empty, they are dropped
        # WITHOUT being archived. That is unrecoverable data loss reported as a
        # successful upsert (archived: 0). Fail loudly instead.
        if not existing_df.empty:
            if key_column not in existing_df.columns:
                raise SchemaValidationError(
                    f"Merge key '{key_column}' is not a column of the existing "
                    f"{schema_name}.{table_name} (found: {list(existing_df.columns)}). "
                    f"Refusing to upsert: all {len(existing_df)} existing row(s) "
                    f"would be replaced without being archived. This usually means "
                    f"the table's column casing does not match MERGE_KEYS/SCHEMA_MAP."
                )
            existing_keys = set(existing_df[key_column].dropna())
        else:
            existing_keys = set()

        keys_to_archive = existing_keys - uploaded_keys
        keys_to_update = existing_keys & uploaded_keys
        keys_to_insert = uploaded_keys - existing_keys

        # ---------------------------------------------------------
        # 1. Archive departing rows
        # ---------------------------------------------------------
        archived_count = 0
        if keys_to_archive and not existing_df.empty:
            rows_to_archive = existing_df[
                existing_df[key_column].isin(keys_to_archive)
            ].copy()
            rows_to_archive["archived_at"] = datetime.now(_EST)

            self._ensure_archive_table_exists(
                archive_schema, archive_table, existing_df,
            )
            write_dataframe(
                rows_to_archive,
                self.engine,
                archive_table,
                archive_schema,
                if_exists="append",
            )
            archived_count = len(rows_to_archive)
            logger.info(
                "Archived %d row(s) to %s.%s",
                archived_count, archive_schema, archive_table,
            )

        # ---------------------------------------------------------
        # 2. Update existing active rows (preserve enrichment columns)
        # ---------------------------------------------------------
        updated_rows = pd.DataFrame()
        if keys_to_update and not existing_df.empty:
            # Start from the existing active rows (has enrichment values).
            active_match = existing_df[
                existing_df[key_column].isin(keys_to_update)
            ].copy()
            upload_match = uploaded_df[
                uploaded_df[key_column].isin(keys_to_update)
            ].copy()

            # Overwrite non-enrichment columns from the upload.
            active_indexed = active_match.set_index(key_column)
            upload_indexed = upload_match.set_index(key_column)

            update_cols = [
                c for c in upload_indexed.columns
                if c not in preserve_cols and c != "updated_at"
            ]
            for col in update_cols:
                if col in active_indexed.columns:
                    active_indexed.loc[
                        active_indexed.index.isin(upload_indexed.index), col
                    ] = upload_indexed[col]

            updated_rows = active_indexed.reset_index()

        # ---------------------------------------------------------
        # 3. Handle inserts — split into re-activations vs brand new
        # ---------------------------------------------------------
        reactivated_rows = pd.DataFrame()
        brand_new_rows = pd.DataFrame()
        reactivated_count = 0

        if keys_to_insert:
            insert_df = uploaded_df[
                uploaded_df[key_column].isin(keys_to_insert)
            ].copy()

            # Check archive for returning records.
            archive_df = self._load_archive(archive_schema, archive_table)

            if archive_df is not None and not archive_df.empty:
                # Get the most recent archive record per key.
                latest_archive = (
                    archive_df
                    .sort_values("archived_at", ascending=False)
                    .drop_duplicates(subset=[key_column])
                )
                archive_keys = set(latest_archive[key_column].dropna())
                returning_keys = keys_to_insert & archive_keys

                if returning_keys:
                    # Re-activating rows: raw columns from upload,
                    # enrichment columns restored from archive.
                    returning_upload = insert_df[
                        insert_df[key_column].isin(returning_keys)
                    ].copy()
                    returning_archive = latest_archive[
                        latest_archive[key_column].isin(returning_keys)
                    ].copy()

                    # Build re-activated rows.
                    reactivated = returning_upload.set_index(key_column)
                    archive_indexed = returning_archive.set_index(key_column)

                    for col in preserve_cols:
                        if col in archive_indexed.columns:
                            reactivated[col] = archive_indexed[col]

                    # Drop archive-only columns (e.g., archived_at).
                    for col in ["archived_at"]:
                        if col in reactivated.columns:
                            reactivated = reactivated.drop(columns=[col])

                    reactivated_rows = reactivated.reset_index()
                    reactivated_count = len(reactivated_rows)

                    # Brand new = insert keys minus returning keys.
                    brand_new_keys = keys_to_insert - returning_keys
                    brand_new_rows = insert_df[
                        insert_df[key_column].isin(brand_new_keys)
                    ].copy()
                else:
                    brand_new_rows = insert_df.copy()
            else:
                brand_new_rows = insert_df.copy()

            # Ensure enrichment columns exist on brand new rows (as null).
            for col in preserve_cols:
                if col not in brand_new_rows.columns:
                    brand_new_rows[col] = pd.NA

        # ---------------------------------------------------------
        # 4. Rebuild and save active roster
        # ---------------------------------------------------------
        parts = [
            df for df in [updated_rows, reactivated_rows, brand_new_rows]
            if not df.empty
        ]

        if parts:
            active_roster = pd.concat(parts, ignore_index=True)
        else:
            active_roster = pd.DataFrame(columns=uploaded_df.columns)

        # Save via the standard path (stamps updated_at, handles schema).
        self.save_asset(
            schema_name=schema_name,
            table_name=table_name,
            df=active_roster,
            load_mode="replace",
        )

        summary = {
            "updated": len(keys_to_update),
            "archived": archived_count,
            "reactivated": reactivated_count,
            "new": len(brand_new_rows),
        }

        logger.info(
            "Upsert complete for %s.%s: %s",
            schema_name, table_name, summary,
        )

        return summary