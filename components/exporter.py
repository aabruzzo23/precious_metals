# ---------------------------------------------------------
# components/exporter.py
# ---------------------------------------------------------

"""
Purpose:
    Allow users to export curated datasets.
"""

import streamlit as st
import pandas as pd


def render_export_view(
    security,
    selected_project_name: str,
    project_module,
    data_registry,
):
    st.subheader("Export Data")
    st.caption("Download curated datasets for external use.")

    exportable_assets = getattr(project_module, "EXPORTABLE_ASSETS", [])

    if not exportable_assets:
        st.warning("No exportable datasets configured for this project.")
        return

    selected_asset = st.selectbox(
        "Select Dataset to Export",
        options=exportable_assets,
    )

    # ---------------------------------------------------------
    # SECURITY: Validate dataset-level export access
    # ---------------------------------------------------------
    if not security.can_export_dataset(selected_project_name, selected_asset):
        st.error("You are not allowed to export this dataset.")
        st.stop()

    file_format = st.selectbox(
        "Select Format",
        options=["csv", "excel"],
    )

    if st.button("Load Data"):
        try:
            df = data_registry.get_asset(
                schema_name=project_module.SCHEMA_NAME,
                table_name=selected_asset,
            )

            if df is None or df.empty:
                st.warning("Dataset is empty.")
                return

            st.success(f"Loaded {selected_asset}")
            st.dataframe(df.head(20), use_container_width=True)

            if file_format == "csv":
                csv_data = df.to_csv(index=False).encode("utf-8")

                st.download_button(
                    label="Download CSV",
                    data=csv_data,
                    file_name=f"{selected_asset}.csv",
                    mime="text/csv",
                )

            elif file_format == "excel":
                from io import BytesIO

                buffer = BytesIO()
                df.to_excel(buffer, index=False)

                st.download_button(
                    label="Download Excel",
                    data=buffer.getvalue(),
                    file_name=f"{selected_asset}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )

        except Exception as exc:
            st.error(f"Export failed: {exc}")