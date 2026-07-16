# ---------------------------------------------------------
# settings.py
# ---------------------------------------------------------
"""
Global application settings.

This file is generic across all projects.
It should only contain environment/runtime settings that are shared
by the entire platform.

Do NOT put project-specific schema names, table names, or pipeline rules here.
Those belong inside each project's config.py.
"""
# ---------------------------------------------------------

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv
from sqlalchemy.engine import URL

load_dotenv()


@dataclass
class Settings:
    db_host: str = field(default_factory=lambda: os.getenv("DB_HOST", "localhost"))
    db_port: str = field(default_factory=lambda: os.getenv("DB_PORT", "5432"))
    db_name: str = field(default_factory=lambda: os.getenv("DB_NAME", "mydatabase"))
    db_user: str = field(default_factory=lambda: os.getenv("DB_USER", "postgres"))
    db_password: str = field(default_factory=lambda: os.getenv("DB_PASSWORD", "").strip())

    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "dev"))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    database_uri: str = field(init=False)

    def __post_init__(self) -> None:
        self.database_uri = str(
            URL.create(
                drivername="postgresql+psycopg2",
                username=self.db_user,
                password=self.db_password,
                host=self.db_host,
                port=int(self.db_port),
                database=self.db_name,
            )
        )

    # ---------------------------------------------------------
    # Environment helpers
    # ---------------------------------------------------------
    @property
    def is_dev(self) -> bool:
        return self.app_env.lower() == "dev"

    @property
    def is_test(self) -> bool:
        return self.app_env.lower() == "test"

    @property
    def is_staging(self) -> bool:
        return self.app_env.lower() == "staging"

    @property
    def is_prod(self) -> bool:
        return self.app_env.lower() == "prod"

    @property
    def is_production_like(self) -> bool:
        """True for staging and prod — environments where caution applies."""
        return self.app_env.lower() in ("staging", "prod")

    @property
    def schema_suffix(self) -> str:
        """Schema name suffix based on environment. Prod gets no suffix."""
        if self.is_prod:
            return ""
        return f"_{self.app_env.lower()}"


settings = Settings()

