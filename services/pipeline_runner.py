
# ---------------------------------------------------------
"""
Generic pipeline execution service.

The runner is generic, while projects only define dependency maps and functions.

Features:
    - Topological sort: pipelines execute in correct dependency order.
    - Self-reference support: a pipeline can depend on its own previous output
      (e.g., master_roster reads the existing master for enrichment preservation).
    - Multi-table output: transform functions can return a dict of DataFrames.
    - Missing dependency handling: tables that don't exist yet get an empty DataFrame.
"""
# ---------------------------------------------------------

from __future__ import annotations

import logging
from collections import defaultdict, deque

from services.data_registry import DataRegistry

logger = logging.getLogger(__name__)


class PipelineRunner:
    """
    Executes project-defined pipelines in a generic way.

    The execution order is determined by a topological sort of the
    dependency graph — pipelines whose outputs are consumed by other
    pipelines run first.
    """

    def __init__(self, all_projects: dict):
        self.all_projects = all_projects
        self.data_registry = DataRegistry(all_projects=all_projects)

    # =============================================================
    # BUILD PLAN (DAG RESOLUTION)
    # =============================================================

    def get_build_plan(self, target_asset_ids: list[str]) -> list[str]:
        """
        Build a topologically sorted execution plan.

        How it works
        ------------
        1. Collect all pipeline output names from target_asset_ids.
        2. For each pipeline, check if its depends_on includes any other
           pipeline's output name (self-references are ignored).
        3. Build a directed graph of pipeline-to-pipeline dependencies.
        4. Topological sort using Kahn's algorithm (BFS).
        5. Return the sorted list — pipelines with no dependencies first.

        Parameters
        ----------
        target_asset_ids : list[str]
            Pipeline keys to include in the plan.

        Returns
        -------
        list[str]
            Pipeline keys in execution order.

        Raises
        ------
        ValueError
            If a circular dependency is detected.
        """
        if len(target_asset_ids) <= 1:
            return target_asset_ids

        # Gather all pipeline definitions across projects for the requested keys.
        pipeline_outputs = set(target_asset_ids)
        pipeline_deps: dict[str, set[str]] = {}

        for pipeline_key in target_asset_ids:
            depends_on = self._get_pipeline_depends_on(pipeline_key)
            if depends_on is None:
                continue

            # Find which dependencies are themselves pipeline outputs.
            # Exclude self-references (e.g., master_roster depending on master_roster).
            upstream_pipelines = set()
            for dep in depends_on:
                if dep in pipeline_outputs and dep != pipeline_key:
                    upstream_pipelines.add(dep)

            # Also check if any dependency is produced as a secondary output
            # by another pipeline's dict return (e.g., master_roster_deltas).
            # For now, we only track direct pipeline_key matches.

            pipeline_deps[pipeline_key] = upstream_pipelines

        # Ensure all keys are in the graph even if they have no dependencies.
        for key in target_asset_ids:
            if key not in pipeline_deps:
                pipeline_deps[key] = set()

        # ---------------------------------------------------------
        # Kahn's algorithm for topological sort
        # ---------------------------------------------------------
        in_degree: dict[str, int] = defaultdict(int)
        adjacency: dict[str, list[str]] = defaultdict(list)

        for node, deps in pipeline_deps.items():
            in_degree.setdefault(node, 0)
            for dep in deps:
                adjacency[dep].append(node)
                in_degree[node] += 1

        # Start with nodes that have no incoming edges (no pipeline dependencies).
        queue = deque(
            node for node in target_asset_ids if in_degree.get(node, 0) == 0
        )
        sorted_plan: list[str] = []

        while queue:
            node = queue.popleft()
            sorted_plan.append(node)

            for downstream in adjacency.get(node, []):
                in_degree[downstream] -= 1
                if in_degree[downstream] == 0:
                    queue.append(downstream)

        if len(sorted_plan) != len(target_asset_ids):
            missing = set(target_asset_ids) - set(sorted_plan)
            raise ValueError(
                f"Circular dependency detected among pipelines: {missing}. "
                "Check the depends_on fields in TRANSFORMATION_PIPELINES."
            )

        logger.info("Build plan resolved: %s", sorted_plan)
        return sorted_plan

    def _get_pipeline_depends_on(self, pipeline_key: str) -> list[str] | None:
        """Look up the depends_on list for a pipeline key across all projects."""
        for project_module in self.all_projects.values():
            pipelines = getattr(project_module, "TRANSFORMATION_PIPELINES", {})
            if pipeline_key in pipelines:
                return pipelines[pipeline_key].get("depends_on", [])
        return None

    # =============================================================
    # EXECUTION
    # =============================================================

    def execute_build_plan(self, build_plan: list[str]) -> None:
        """
        Execute each pipeline in order.

        The build_plan should already be topologically sorted by get_build_plan.
        """
        for pipeline_key in build_plan:
            self._execute_single_pipeline(pipeline_key)

    def _execute_single_pipeline(self, pipeline_key: str) -> None:
        """
        Find the matching project pipeline, fetch inputs,
        run the function, and save the result.
        """
        for project_name, project_module in self.all_projects.items():
            if pipeline_key in project_module.TRANSFORMATION_PIPELINES:
                pipeline_definition = project_module.TRANSFORMATION_PIPELINES[pipeline_key]

                input_data = {}
                for dependency_name in pipeline_definition["depends_on"]:
                    try:
                        input_data[dependency_name] = self.data_registry.get_asset(
                            schema_name=project_module.SCHEMA_NAME,
                            table_name=dependency_name,
                        )
                    except Exception:
                        # Table may not exist yet (e.g., first run where the
                        # pipeline output is also listed as a dependency for
                        # enrichment preservation). Pass an empty DataFrame.
                        import pandas as _pd
                        input_data[dependency_name] = _pd.DataFrame()
                        logger.info(
                            "Dependency '%s' not found — passing empty DataFrame",
                            dependency_name,
                        )

                logger.info("Running pipeline: %s", pipeline_key)

                # The project-specific function is executed here.
                # The runner itself stays fully generic.
                result = pipeline_definition["function"](**input_data)

                # A transform can return either:
                #   - a single DataFrame (saved as the pipeline_key table)
                #   - a dict of {table_name: DataFrame} (each saved separately)
                if isinstance(result, dict):
                    for output_name, output_df in result.items():
                        self.data_registry.save_asset(
                            schema_name=project_module.SCHEMA_NAME,
                            table_name=output_name,
                            df=output_df,
                            load_mode="replace",
                        )
                        logger.info("Saved pipeline output: %s", output_name)
                else:
                    self.data_registry.save_asset(
                        schema_name=project_module.SCHEMA_NAME,
                        table_name=pipeline_key,
                        df=result,
                        load_mode="replace",
                    )

                logger.info("Finished pipeline: %s", pipeline_key)
                return

        raise ValueError(f"No pipeline configuration found for: {pipeline_key}")
