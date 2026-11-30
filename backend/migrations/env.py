from alembic import context
from sqlalchemy import engine_from_config, pool

from tabberhealth.config import get_settings
from tabberhealth.models import Base

config = context.config
# tabberhealth.upgrade can point a run at another database (its tests do); otherwise the configured one.
config.set_main_option("sqlalchemy.url", (config.attributes.get("url") or get_settings().db_url()).replace("%", "%%"))
target_metadata = Base.metadata


def run() -> None:
    connectable = engine_from_config(config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run()
