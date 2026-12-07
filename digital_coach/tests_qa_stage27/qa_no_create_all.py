"""pytest plugin used by H5: forbids SQLAlchemy create_all so a suite must run on the Alembic-migrated schema."""
import sqlalchemy.sql.schema as _schema


def _forbidden(self, *a, **kw):  # noqa: ARG001
    raise RuntimeError("QA H5: MetaData.create_all is forbidden in migrated-PostgreSQL mode (DC_TEST_SCHEMA=alembic)")


def pytest_configure(config):  # noqa: ARG001
    _schema.MetaData.create_all = _forbidden
