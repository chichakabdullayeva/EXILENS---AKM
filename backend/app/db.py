from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Base


@lru_cache(maxsize=1)
def engine():
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def init_db() -> None:
    from app import (account_models, catalog_models, context_models, darkweb_models, expansion_models,  # noqa: F401
                     feature_models,
                     intel_models, notification_models, platform_models, profile_models)  # Additive tables.
    from app.migrations import archive_legacy_registry, migrate_workspaces

    with engine().begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(81254001)")
        elif connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        archive_legacy_registry(connection)
        Base.metadata.create_all(connection)
        migrate_workspaces(connection)


def get_session() -> Session:
    return Session(engine())
