from collections.abc import Generator

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.models import Base, SpendBudget

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def init_db() -> None:
    if settings.use_create_all_bootstrap:
        Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.scalar(select(SpendBudget).where(SpendBudget.id == 1)) is None:
            db.add(SpendBudget(id=1, cumulative_spend_usd=0.0))
            db.commit()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()