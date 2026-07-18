"""
manage.py

Purpose:
    Command-line control panel for the generic multi-project data platform.

Why this file exists:
    Not every platform action should happen through the Streamlit UI.
    This file gives developers/operators a clean operational interface for:
        - validating project configs
        - syncing schemas/tables
        - listing registered projects
        - running pipelines from the command line

How to use:
    python manage.py --help
    python manage.py list-projects
    python manage.py validate
    python manage.py sync
    python manage.py run-project example_project
    python manage.py run-all

Important design rule:
    manage.py should call services.
    It should NOT contain:
        - transform logic
        - schema definitions
        - project business rules
        - direct UI code
"""

import os

import typer

from project_discovery import ALL_PROJECTS
from data_access.db import get_engine
from services.project_registrar import ProjectRegistrar
from services.data_registry import DataRegistry
from services.pipeline_runner import PipelineRunner

# Create the Typer application.
# Typer gives you a clean CLI similar to how frameworks expose command utilities.
app = typer.Typer(
    help="CLI management tool for the generic multi-project data platform."
)


@app.command("list-projects")
def list_projects():
    """
    Print all registered projects.

    Why this command is useful:
        - confirms project_discovery.py is working
        - helps operators know which internal project key to use
        - useful before running project-specific commands
    """
    typer.echo("Registered projects:\n")

    if not ALL_PROJECTS:
        typer.secho("No projects are currently registered.", fg=typer.colors.YELLOW)
        raise typer.Exit(code=0)

    for project_name, project_module in ALL_PROJECTS.items():
        display_name = getattr(project_module, "DISPLAY_NAME", "(missing DISPLAY_NAME)")
        schema_name = getattr(project_module, "SCHEMA_NAME", "(missing SCHEMA_NAME)")

        typer.echo(f"- {project_name}")
        typer.echo(f"    DISPLAY_NAME: {display_name}")
        typer.echo(f"    SCHEMA_NAME : {schema_name}")
        typer.echo("")


@app.command()
def fetch(
    project_name: str,
    table: str = typer.Option(None, help="Fetch only this one target table."),
):
    """
    Fetch a project's API-sourced tables (e.g. spot prices).

    Reads the project's API_SOURCES, pulls each source, validates the result
    against SCHEMA_MAP — the same check an uploaded file passes — and writes it
    with the source's load_mode ("append" for price history).

    The API key is read from the env var each source names (auth_env_var), never
    stored in config. This command is what a scheduler runs; the UI fetch button
    is a manual override of the same path.

    More detail:
    fetch loops over your API_SOURCES, and precious_metals has one source (spot_prices_raw).
    That source makes a single requests.get to MetalpriceAPI's /latest, which returns all metals 
    in one response (base=USD gives you the whole rates dict).
    The symbol_map (XAU→Gold, XAG→Silver) then just reads gold and silver out of that one response
     — no extra calls per metal.

        python manage.py fetch precious_metals
    """
    from data_access.api import fetch_spot_source, ApiFetchError
    from core.validators import normalize_columns_to_schema, validate_dataframe_columns

    project_module = ALL_PROJECTS.get(project_name)
    if project_module is None:
        typer.secho(f"Unknown project '{project_name}'.", fg=typer.colors.RED)
        raise typer.Exit(code=1)

    sources = getattr(project_module, "API_SOURCES", {})
    if not sources:
        typer.secho(
            f"'{project_name}' has no API_SOURCES configured — nothing to fetch.",
            fg=typer.colors.YELLOW,
        )
        raise typer.Exit(code=0)

    registry = DataRegistry(all_projects=ALL_PROJECTS)
    schema_name = project_module.SCHEMA_NAME
    schema_map = getattr(project_module, "SCHEMA_MAP", {})

    any_run = False
    for target_table, source_config in sources.items():
        if table and target_table != table:
            continue
        any_run = True

        typer.echo(f"Fetching {target_table} from {source_config.get('url', '?')} ...")
        api_key = os.getenv(source_config.get("auth_env_var", ""), "").strip()

        try:
            df = fetch_spot_source(source_config, api_key)
        except ApiFetchError as exc:
            typer.secho(f"  Fetch failed: {exc}", fg=typer.colors.RED)
            raise typer.Exit(code=1)

        # Same gate an uploaded file passes: normalize casing, then validate the
        # columns against the declared schema before anything is written.
        expected = schema_map.get(target_table, {})
        if expected:
            df = normalize_columns_to_schema(df, expected)
            try:
                validate_dataframe_columns(df, expected)
            except Exception as exc:
                typer.secho(f"  Validation failed: {exc}", fg=typer.colors.RED)
                raise typer.Exit(code=1)

        load_mode = source_config.get("load_mode", "append")
        registry.save_asset(
            schema_name=schema_name,
            table_name=target_table,
            df=df,
            load_mode=load_mode,
        )
        typer.secho(
            f"  Wrote {len(df)} row(s) to {schema_name}.{target_table} "
            f"(load_mode='{load_mode}').",
            fg=typer.colors.GREEN,
        )

    if table and not any_run:
        typer.secho(
            f"No API source named '{table}' for '{project_name}'.",
            fg=typer.colors.YELLOW,
        )
        raise typer.Exit(code=1)


@app.command()
def validate():
    """
    Validate all registered project config modules.

    What this does:
        - loops through ALL_PROJECTS
        - checks that each project config exposes required attributes
        - fails fast if a project is misconfigured

    Why this matters:
        - catches mistakes early
        - useful after adding a new project
        - should be run before sync or pipeline execution in many workflows
    """
    typer.echo("Validating project configurations...\n")

    # Get a DB engine because the registrar accepts one.
    # Even if validation does not use DB actions today, keeping the signature
    # consistent makes the service easier to evolve later.
    engine = get_engine()

    for project_name, project_module in ALL_PROJECTS.items():
        typer.echo(f"Validating: {project_name}")

        registrar = ProjectRegistrar(
            project_name=project_name,
            project_module=project_module,
            engine=engine,
        )

        registrar.validate_project_config()

    typer.secho("\nAll project configs are valid.", fg=typer.colors.GREEN)


@app.command()
def sync():
    """
    Perform a full platform sync.

    This starter sync does three things:
        1. validates all project configs
        2. registers project metadata (placeholder / future expansion point)
        3. ensures physical schemas/tables exist in the database

    Why this command is useful:
        - first-time environment setup
        - after adding new tables to a project's SCHEMA_MAP
        - after adding a new project
    """
    typer.echo("Starting full platform sync...\n")

    engine = get_engine()

    # ---------------------------------------------------------
    # Step 1: validate project configs
    # ---------------------------------------------------------
    typer.echo("Step 1/3: Validating project configurations...")
    for project_name, project_module in ALL_PROJECTS.items():
        registrar = ProjectRegistrar(
            project_name=project_name,
            project_module=project_module,
            engine=engine,
        )
        registrar.validate_project_config()

    typer.secho("Validation complete.\n", fg=typer.colors.GREEN)

    # ---------------------------------------------------------
    # Step 2: register project metadata
    # ---------------------------------------------------------
    # This is currently a placeholder in the service layer, but it is a good
    # architectural hook for future growth such as:
    #   - metadata tables
    #   - lineage inventory
    #   - project registry tables
    typer.echo("Step 2/3: Registering project metadata...")
    for project_name, project_module in ALL_PROJECTS.items():
        registrar = ProjectRegistrar(
            project_name=project_name,
            project_module=project_module,
            engine=engine,
        )
        registrar.register_project_metadata()

    typer.secho("Metadata registration complete.\n", fg=typer.colors.GREEN)

    # ---------------------------------------------------------
    # Step 3: ensure schemas/tables exist
    # ---------------------------------------------------------
    typer.echo("Step 3/3: Ensuring physical schemas/tables exist...")
    data_registry = DataRegistry(all_projects=ALL_PROJECTS)
    data_registry.ensure_all_physical_tables_exist()

    typer.secho("\nFull platform sync complete.", fg=typer.colors.GREEN)


@app.command("run-project")
def run_project(project_name: str):
    """
    Run all configured pipelines for one selected project.

    Parameters
    ----------
    project_name : str
        Internal project key from ALL_PROJECTS.
        Example:
            python manage.py run-project example_project

    What this does:
        - finds the selected project
        - gathers all output pipeline keys from that project's config
        - builds a plan
        - executes the plan

    Important:
        The actual pipeline definitions come from:
            projects/<project_name>/config.py

        The actual transform logic comes from:
            projects/<project_name>/transforms.py

        This command only triggers the generic runner.
    """
    if project_name not in ALL_PROJECTS:
        typer.secho(
            f"Project '{project_name}' is not registered.",
            fg=typer.colors.RED,
        )
        typer.echo("\nUse `python manage.py list-projects` to see valid project names.")
        raise typer.Exit(code=1)

    project_module = ALL_PROJECTS[project_name]

    typer.echo(f"Running pipelines for project: {project_name}")
    typer.echo(f"Display name: {project_module.DISPLAY_NAME}")
    typer.echo(f"Schema name : {project_module.SCHEMA_NAME}\n")

    # Gather all defined pipeline output keys for this project.
    # Example:
    #   TRANSFORMATION_PIPELINES = {
    #       "customer_summary": {...},
    #       "customer_kpis": {...}
    #   }
    target_asset_ids = list(project_module.TRANSFORMATION_PIPELINES.keys())

    if not target_asset_ids:
        typer.secho(
            f"No pipelines are defined for project '{project_name}'.",
            fg=typer.colors.YELLOW,
        )
        raise typer.Exit(code=0)

    typer.echo("Pipeline outputs to build:")
    for asset_id in target_asset_ids:
        typer.echo(f"- {asset_id}")
    typer.echo("")

    pipeline_runner = PipelineRunner(all_projects=ALL_PROJECTS)

    build_plan = pipeline_runner.get_build_plan(target_asset_ids=target_asset_ids)

    typer.echo("Executing build plan...\n")
    pipeline_runner.execute_build_plan(build_plan)

    typer.secho(
        f"\nFinished running pipelines for project '{project_name}'.",
        fg=typer.colors.GREEN,
    )


@app.command("run-all")
def run_all():
    """
    Run pipelines for every registered project.

    Why this command is useful:
        - batch refresh across all projects
        - scheduler entrypoint
        - operational maintenance runs

    Caution:
        If some projects are heavy and others are light, you may eventually
        prefer project-specific scheduling instead of one giant run-all.
    """
    typer.echo("Running pipelines for all registered projects...\n")

    pipeline_runner = PipelineRunner(all_projects=ALL_PROJECTS)

    for project_name, project_module in ALL_PROJECTS.items():
        typer.echo(f"Project: {project_name}")
        typer.echo(f"Display name: {project_module.DISPLAY_NAME}")
        typer.echo(f"Schema name : {project_module.SCHEMA_NAME}")

        target_asset_ids = list(project_module.TRANSFORMATION_PIPELINES.keys())

        if not target_asset_ids:
            typer.secho("  No pipelines defined. Skipping.\n", fg=typer.colors.YELLOW)
            continue

        typer.echo("  Outputs to build:")
        for asset_id in target_asset_ids:
            typer.echo(f"  - {asset_id}")

        build_plan = pipeline_runner.get_build_plan(target_asset_ids=target_asset_ids)
        typer.echo("  Executing...\n")
        pipeline_runner.execute_build_plan(build_plan)

        typer.secho(f"  Completed {project_name}.\n", fg=typer.colors.GREEN)

    typer.secho("All project pipeline runs complete.", fg=typer.colors.GREEN)


@app.command("show-project")
def show_project(project_name: str):
    """
    Show detailed project configuration summary.

    This is useful for debugging and understanding how a project is wired.

    Example:
        python manage.py show-project example_project
    """
    if project_name not in ALL_PROJECTS:
        typer.secho(
            f"Project '{project_name}' is not registered.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

    project_module = ALL_PROJECTS[project_name]

    typer.echo(f"Project key        : {project_name}")
    typer.echo(f"Display name       : {project_module.DISPLAY_NAME}")
    typer.echo(f"Schema name        : {project_module.SCHEMA_NAME}")
    typer.echo(f"Available tasks    : {project_module.AVAILABLE_TASKS}")
    typer.echo(f"Editable datasets  : {project_module.USER_EDITABLE_DATASETS}")
    typer.echo("\nSCHEMA_MAP tables:")
    for table_name in project_module.SCHEMA_MAP.keys():
        typer.echo(f"  - {table_name}")

    typer.echo("\nTRANSFORMATION_PIPELINES:")
    for output_name, pipeline_def in project_module.TRANSFORMATION_PIPELINES.items():
        depends_on = pipeline_def.get("depends_on", [])
        function_name = getattr(pipeline_def.get("function"), "__name__", "unknown_function")

        typer.echo(f"  - {output_name}")
        typer.echo(f"      depends_on: {depends_on}")
        typer.echo(f"      function  : {function_name}")


if __name__ == "__main__":
    app()