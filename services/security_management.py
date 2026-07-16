# ---------------------------------------------------------
# security_management.py
# ---------------------------------------------------------
"""
Purpose:
    Central security and access-control service for the generic multi-project data platform.

Why this file exists:
    As the platform grows, you need one clean place to evaluate:
        - whether a project can be accessed
        - whether a task is allowed
        - whether a dataset can be uploaded/edited
        - whether a dataset can be exported
        - whether the environment is configured safely
        - whether a project requires password authentication
        - whether an entered project password is valid

It does NOT:
    - render UI
    - authenticate users directly through a login provider
    - define project configs
    - run pipelines
    - create database engines

Instead, it provides reusable security checks that can be called by:
    - main_app.py
    - manage.py
    - future APIs
    - future schedulers
"""

import os
import secrets

from settings import settings


class SecurityManagement:
    """
    Central security management service.

    Current responsibilities:
        - validate whether a project exists and may be accessed
        - validate whether a task is allowed for a project
        - validate whether a dataset is allowed for upload/edit
        - validate whether a dataset is allowed for export
        - perform basic environment safety checks
        - evaluate project password requirements
        - validate entered project passwords
    """

    def __init__(self, all_projects: dict):
        """
        Parameters
        ----------
        all_projects : dict
            Dictionary of registered project configs from project_discovery.py

            Example:
                {
                    "example_project": <module ...>,
                    "finance_project": <module ...>,
                }
        """
        self.all_projects = all_projects

    # =========================================================
    # PROJECT ACCESS
    # =========================================================
    def project_exists(self, project_name: str) -> bool:
        """
        Check whether a project is registered in the platform.

        Why this matters:
            Before doing any project-specific action, the platform should confirm
            that the requested project key actually exists.

        Parameters
        ----------
        project_name : str
            Internal project key.

        Returns
        -------
        bool
            True if project is registered, else False.
        """
        return project_name in self.all_projects

    def can_access_project(
        self,
        project_name: str,
        user_context: dict | None = None,
    ) -> bool:
        """
        Determine whether the caller is allowed to access the project.

        Current starter behavior:
            - simply checks that the project exists

        Future expansion ideas:
            - user role checks
            - security groups
            - project owner restrictions
            - admin-only projects
            - environment-based restrictions

        Parameters
        ----------
        project_name : str
            Internal project key.

        user_context : dict | None
            Optional user/security context.
            Example future structure:
                {
                    "username": "alex",
                    "roles": ["admin", "analyst"],
                    "groups": ["finance_team"]
                }

        Returns
        -------
        bool
            True if access is allowed, else False.
        """
        return self.project_exists(project_name)

    # =========================================================
    # PROJECT PASSWORD AUTHENTICATION
    # =========================================================
    def project_requires_password(self, project_module) -> bool:
        """
        Determine whether a project requires password authentication.

        Expected project config fields
        ------------------------------
        PROJECT_REQUIRES_PASSWORD : bool
            Whether this project should be protected by a password.

        Parameters
        ----------
        project_module
            Imported project config module.

        Returns
        -------
        bool
            True if the project requires a password, else False.
        """
        return bool(getattr(project_module, "PROJECT_REQUIRES_PASSWORD", False))

    def get_expected_project_password(self, project_module) -> str | None:
        """
        Retrieve the configured password for a project from the environment.

        Expected project config field
        -----------------------------
        PROJECT_PASSWORD_ENV_VAR : str
            The name of the environment variable that stores the password.

        Example:
            PROJECT_PASSWORD_ENV_VAR = "PROJECT_ALPHA_PASSWORD"

        Parameters
        ----------
        project_module
            Imported project config module.

        Returns
        -------
        str | None
            The configured password value from the environment, or None
            if not configured.
        """
        env_var_name = getattr(project_module, "PROJECT_PASSWORD_ENV_VAR", None)

        if not env_var_name:
            return None

        return os.getenv(env_var_name)

    def validate_project_password(self, project_module, entered_password: str) -> bool:
        """
        Validate a user-entered password for the selected project.

        Current behavior:
            - if the project does not require a password, returns True
            - if the project requires a password but no env var is configured,
              returns False
            - otherwise compares the entered password to the expected value

        Parameters
        ----------
        project_module
            Imported project config module.

        entered_password : str
            Password entered by the user in the Streamlit UI.

        Returns
        -------
        bool
            True if the password is valid for the project, else False.
        """
        if not self.project_requires_password(project_module):
            return True

        expected_password = self.get_expected_project_password(project_module)

        if not expected_password:
            return False

        # compare_digest instead of == so comparison time does not depend on how
        # many leading characters matched.
        return secrets.compare_digest(str(entered_password), str(expected_password))

    # =========================================================
    # TASK ACCESS
    # =========================================================
    def can_run_task(
        self,
        project_name: str,
        task_name: str,
        user_context: dict | None = None,
    ) -> bool:
        """
        Determine whether a task may be run for a given project.

        Current starter behavior:
            - project must exist
            - task must be listed in the project's AVAILABLE_TASKS

        Future expansion ideas:
            - restrict certain tasks to admins
            - separate read-only users from editor users
            - restrict production sync actions
            - prevent dangerous tasks in lower environments

        Parameters
        ----------
        project_name : str
            Internal project key.

        task_name : str
            UI or CLI task label.
            Example:
                "Ingest Data"
                "Sync Data"
                "Edit Data"
                "Export Data"

        user_context : dict | None
            Optional caller/user metadata.

        Returns
        -------
        bool
            True if task is allowed for this project.
        """
        if not self.project_exists(project_name):
            return False

        project_module = self.all_projects[project_name]
        return task_name in getattr(project_module, "AVAILABLE_TASKS", [])

    # =========================================================
    # DATASET ACCESS
    # =========================================================
    def can_upload_dataset(
        self,
        project_name: str,
        dataset_name: str,
        user_context: dict | None = None,
    ) -> bool:
        """
        Determine whether a dataset may be uploaded into through the UI.

        Current starter behavior:
            - project must exist
            - dataset must be in USER_EDITABLE_DATASETS

        Why this matters:
            This prevents users from uploading directly into protected
            pipeline outputs unless the project explicitly allows it.

        Parameters
        ----------
        project_name : str
            Internal project key.

        dataset_name : str
            Dataset/table name chosen in the UI.

        user_context : dict | None
            Optional caller/user metadata.

        Returns
        -------
        bool
            True if upload/edit is allowed, else False.
        """
        if not self.project_exists(project_name):
            return False

        project_module = self.all_projects[project_name]
        editable_datasets = getattr(project_module, "USER_EDITABLE_DATASETS", [])

        return dataset_name in editable_datasets

    def can_export_dataset(
        self,
        project_name: str,
        dataset_name: str,
        user_context: dict | None = None,
    ) -> bool:
        """
        Determine whether a dataset may be exported through the UI.

        Current starter behavior:
            - project must exist
            - dataset must be in EXPORTABLE_ASSETS

        Why this matters:
            This prevents users from exporting raw or intermediate datasets
            unless the project explicitly marks them as exportable.

        Parameters
        ----------
        project_name : str
            Internal project key.

        dataset_name : str
            Dataset/table name chosen in the export workflow.

        user_context : dict | None
            Optional caller/user metadata.

        Returns
        -------
        bool
            True if export is allowed, else False.
        """
        if not self.project_exists(project_name):
            return False

        project_module = self.all_projects[project_name]
        exportable_assets = getattr(project_module, "EXPORTABLE_ASSETS", [])

        return dataset_name in exportable_assets

    def can_view_dataset(
        self,
        project_name: str,
        dataset_name: str,
        user_context: dict | None = None,
    ) -> bool:
        """
        Determine whether a dataset may be viewed.

        Current starter behavior:
            - project must exist
            - dataset must exist in the project's SCHEMA_MAP

        Future expansion ideas:
            - some datasets viewable, some hidden
            - row-level restrictions
            - curated-only exposure rules
            - user group scoping

        Parameters
        ----------
        project_name : str
            Internal project key.

        dataset_name : str
            Dataset/table name.

        user_context : dict | None
            Optional caller/user metadata.

        Returns
        -------
        bool
            True if dataset may be viewed, else False.
        """
        if not self.project_exists(project_name):
            return False

        project_module = self.all_projects[project_name]
        schema_map = getattr(project_module, "SCHEMA_MAP", {})

        return dataset_name in schema_map

    # =========================================================
    # ENVIRONMENT SAFETY CHECKS
    # =========================================================
    def validate_environment_safety(self) -> list[str]:
        """
        Run environment safety checks.

        Checks are tiered by environment:
            - All environments: APP_ENV and DATABASE_URI must exist.
            - Staging/prod: blocks localhost DB, placeholder passwords,
              default credentials, and overly verbose logging.

        Returns
        -------
        list[str]
            List of warning/error messages.
            Empty list means no issues detected.
        """
        issues = []

        # ---------------------------------------------------------
        # ALL ENVIRONMENTS: basic existence checks
        # ---------------------------------------------------------
        if not getattr(settings, "app_env", None):
            issues.append("APP_ENV is not configured.")

        if not getattr(settings, "database_uri", None):
            issues.append("DATABASE_URI is not configured.")

        # ---------------------------------------------------------
        # STAGING + PRODUCTION: stricter safety checks
        # ---------------------------------------------------------
        if getattr(settings, "is_production_like", False):
            # Block localhost databases in production-like environments.
            db_host = getattr(settings, "db_host", "")
            if db_host in ("localhost", "127.0.0.1", ""):
                issues.append(
                    f"APP_ENV is '{settings.app_env}' but DB_HOST is '{db_host}'. "
                    "Production environments should not use localhost."
                )

            # Block placeholder passwords.
            db_password = getattr(settings, "db_password", "")
            if db_password in ("your_password_here", "", "password", "postgres"):
                issues.append(
                    f"APP_ENV is '{settings.app_env}' but DB_PASSWORD appears to be "
                    "a default or placeholder. Use a strong, unique password."
                )

            # Block placeholder values in the full URI.
            database_uri = getattr(settings, "database_uri", "")
            if "your_password_here" in database_uri:
                issues.append(
                    "Production environment appears to be using a placeholder database password."
                )

            # Warn if logging is too verbose for production.
            log_level = getattr(settings, "log_level", "INFO").upper()
            if log_level in ("DEBUG",):
                issues.append(
                    f"APP_ENV is '{settings.app_env}' but LOG_LEVEL is '{log_level}'. "
                    "Production environments should use INFO or WARNING."
                )

            # The session cookie carrying project auth state is signed with this
            # key. Without a stable secret the Dash app would mint a new one per
            # restart (invalidating every session); with a guessable one an
            # attacker could forge an authenticated cookie outright.
            secret_key = getattr(settings, "secret_key", "")
            if not secret_key:
                issues.append(
                    f"APP_ENV is '{settings.app_env}' but CURIO_SECRET_KEY is not set. "
                    "Session authentication requires a strong, persistent secret."
                )
            elif len(secret_key) < 32:
                issues.append(
                    "CURIO_SECRET_KEY is shorter than 32 characters. "
                    "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(32))\""
                )

        return issues

    # =========================================================
    # PROJECT SECURITY SUMMARY
    # =========================================================
    def get_project_security_summary(self, project_name: str) -> dict:
        """
        Return a simple security-oriented summary of a project's allowed actions.

        Why this is useful:
            - debugging access behavior
            - powering admin views
            - CLI inspection commands
            - documenting allowed datasets/tasks

        Parameters
        ----------
        project_name : str
            Internal project key.

        Returns
        -------
        dict
            Example:
                {
                    "project_exists": True,
                    "available_tasks": [...],
                    "editable_datasets": [...],
                    "exportable_datasets": [...],
                    "defined_datasets": [...],
                    "project_requires_password": True
                }
        """
        if not self.project_exists(project_name):
            return {
                "project_exists": False,
                "available_tasks": [],
                "editable_datasets": [],
                "exportable_datasets": [],
                "defined_datasets": [],
                "project_requires_password": False,
            }

        project_module = self.all_projects[project_name]

        return {
            "project_exists": True,
            "available_tasks": getattr(project_module, "AVAILABLE_TASKS", []),
            "editable_datasets": getattr(project_module, "USER_EDITABLE_DATASETS", []),
            "exportable_datasets": getattr(project_module, "EXPORTABLE_ASSETS", []),
            "defined_datasets": list(getattr(project_module, "SCHEMA_MAP", {}).keys()),
            "project_requires_password": self.project_requires_password(project_module),
        }