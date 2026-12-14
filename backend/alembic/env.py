import os

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.config import settings
from app.db import Base
import app.models  # noqa: F401

target_metadata = Base.metadata
URL = os.environ.get("ALEMBIC_URL") or settings.database_url


def run_migrations_online():
    engine = create_engine(URL, poolclass=pool.NullPool)
    with engine.connect() as conn:
        conn.execute(text("CREATE SCHEMA IF NOT EXISTS biometric"))
        conn.commit()
        context.configure(connection=conn, target_metadata=target_metadata, include_schemas=True, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
