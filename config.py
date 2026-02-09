"""
Configuration module for Azure FinOps Dashboard.
Loads settings from .env file and provides typed access.
"""

import os
from dotenv import load_dotenv

# Load .env file from project root
load_dotenv()


class AzureConfig:
    """Azure Service Principal credentials & subscription."""
    TENANT_ID: str = os.getenv("AZURE_TENANT_ID", "")
    CLIENT_ID: str = os.getenv("AZURE_CLIENT_ID", "")
    CLIENT_SECRET: str = os.getenv("AZURE_CLIENT_SECRET", "")
    SUBSCRIPTION_ID: str = os.getenv("AZURE_SUBSCRIPTION_ID", "")

    @classmethod
    def validate(cls) -> None:
        missing = []
        for field in ["TENANT_ID", "CLIENT_ID", "CLIENT_SECRET", "SUBSCRIPTION_ID"]:
            if not getattr(cls, field):
                missing.append(f"AZURE_{field}")
        if missing:
            raise EnvironmentError(
                f"Missing required Azure env vars: {', '.join(missing)}. "
                "Copy .env.example → .env and fill in the values."
            )


class DatabaseConfig:
    """PostgreSQL connection parameters."""
    HOST: str = os.getenv("PG_HOST", "localhost")
    PORT: int = int(os.getenv("PG_PORT", "5432"))
    DATABASE: str = os.getenv("PG_DATABASE", "finops")
    USER: str = os.getenv("PG_USER", "finops_user")
    PASSWORD: str = os.getenv("PG_PASSWORD", "")

    @classmethod
    def connection_string(cls) -> str:
        return (
            f"host={cls.HOST} port={cls.PORT} dbname={cls.DATABASE} "
            f"user={cls.USER} password={cls.PASSWORD}"
        )


class PipelineConfig:
    """Pipeline runtime settings."""
    LOOKBACK_DAYS: int = int(os.getenv("LOOKBACK_DAYS", "7"))
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
