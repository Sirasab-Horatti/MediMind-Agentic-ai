"""
MediMind backend - SQLAlchemy engine, session factory and Base declarative class.

MediMind 8.0: PostgreSQL is the PREFERRED production database
(`DATABASE_URL=postgresql+psycopg://...`). SQLite remains the zero-config
development fallback. The engine configures proper connection pooling for
server databases and per-dialect pragmas for SQLite. No destructive
migration is ever performed - `run_safe_migrations` only adds.
"""

from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from backend.config import settings


def _is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


_IS_SQLITE = _is_sqlite(settings.DATABASE_URL)

# SQLite needs a thread-locality exception because FastAPI serves requests
# across threads; server databases (MySQL/PostgreSQL) do not need this.
connect_args = {}
if _IS_SQLITE:
    connect_args["check_same_thread"] = False

# 8.0 §2: proper pooling for server databases. QueuePool defaults apply;
# the sizes below suit the small request volume of MediMind deployments
# and are overridable via environment (config.py).
engine_kwargs: dict = {
    "pool_pre_ping": True,
    "echo": False,
}
if not _IS_SQLITE:
    engine_kwargs.update(
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_recycle=settings.DB_POOL_RECYCLE,
    )

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs,
)

if _IS_SQLITE:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _connection_record):
        """SQLite integrity: enforce FKs + WAL for concurrent readers."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """Base class for all ORM models."""


def get_db():
    """FastAPI dependency yielding a database session per request.

    13.3: a request that raises after partial writes must not leave an open
    transaction holding SQLite/PostgreSQL locks. Roll back before closing,
    then always close so the connection returns to the pool.
    """
    db = SessionLocal()
    try:
        yield db
    except Exception:
        try:
            db.rollback()
        except Exception:  # the connection may already be unusable
            pass
        raise
    finally:
        try:
            db.close()
        except Exception:
            pass


def init_db() -> None:
    """Create all tables (development convenience; use migrations in prod)."""
    from backend import models  # noqa: F401  (ensures models are registered)
    # 8.0: ORM models must be IMPORTED before create_all - backend.models
    # alone only registers Pydantic schemas, not the SQLAlchemy metadata.
    from backend.database import tables  # noqa: F401  (registers ORM models)

    Base.metadata.create_all(bind=engine)

    # Safe in-place schema upgrade for databases created by MediMind 3.0
    # (adds e.g. users.role without ever dropping or rewriting data).
    from backend.database.tables import run_safe_migrations

    applied = run_safe_migrations()
    if applied:
        print(f"Applied safe migrations: {', '.join(applied)}")

    # MediMind 8.0: catalog seeds + clinical data backfill (idempotent,
    # never destructive - runs after schema so tables/columns exist).
    try:
        from backend.database.catalogs import seed_catalogs
        from backend.database.migrations_8 import backfill_clinical_data

        with SessionLocal() as db:
            seed_catalogs(db)
        with SessionLocal() as db:
            backfill_clinical_data(db)

        # MediMind 9.0: controlled clinical knowledge seed (sources,
        # diseases/ICD-11, provenanced relationships, red flags, ranges,
        # conflicts, hospital registry) - idempotent, never destructive.
        from backend.database.clinical_seed import seed_clinical_knowledge

        with SessionLocal() as db:
            counts = seed_clinical_knowledge(db)
            changed = sum(counts.values())
            if changed:
                print(f"MediMind 9.0 clinical knowledge seed: {counts}")

        # MediMind 9.1: disease knowledge expansion, symptom concept
        # metadata and report-integration parameter definitions. Additive
        # and idempotent - it never overwrites curated rows.
        from backend.database.clinical_seed_expansion import seed_clinical_expansion

        with SessionLocal() as db:
            counts = seed_clinical_expansion(db)
            changed = sum(counts.values())
            if changed:
                print(f"MediMind 9.1 disease knowledge expansion: {counts}")

        # MediMind 10.0: evidence-based clinical intelligence batch. Adds
        # official febrile/respiratory/diarrhoeal sources, six new disease
        # profiles, structured discrimination rules (PENDING_REVIEW) and
        # diagnostic-test interpretation detail. Additive and idempotent.
        from backend.database.clinical_seed_10 import seed_clinical_intelligence_10

        with SessionLocal() as db:
            counts = seed_clinical_intelligence_10(db)
            changed = sum(counts.values())
            if changed:
                print(f"MediMind 10.0 evidence knowledge seed: {counts}")

        # MediMind 11.0: knowledge-quality and coverage batch. Adds nine
        # URL-verified official sources, nine profiles, test interpretation
        # for legacy investigations, rules for previously rule-less profiles
        # and verified ICD-11 backfill. Additive and idempotent.
        from backend.database.clinical_seed_11 import seed_clinical_intelligence_11

        with SessionLocal() as db:
            counts = seed_clinical_intelligence_11(db)
            changed = sum(counts.values())
            if changed:
                print(f"MediMind 11.0 knowledge quality seed: {counts}")

        # MediMind 13.8: comprehensive symptom-disease knowledge expansion.
        # 26 additional profiles, structured relationship metadata and the
        # six narrative profile sections. Every new row is PENDING_REVIEW; no
        # profile, rule or source is approved automatically.
        from backend.database.clinical_seed_13_8 import seed_clinical_intelligence_13_8

        with SessionLocal() as db:
            counts = seed_clinical_intelligence_13_8(db)
            changed = sum(counts.values())
            if changed:
                print(f"MediMind 13.8 disease knowledge expansion: {counts}")

        # MediMind 9.2: safe medicine & healthcare guidance. Five supported
        # conditions, sourced non-medicine advice and two generic medicine
        # entries seeded PENDING clinical review (never auto-approved).
        from backend.database.medicine_seed import seed_health_guidance

        with SessionLocal() as db:
            counts = seed_health_guidance(db)
            changed = sum(counts.values())
            if changed:
                print(f"MediMind 9.2 health guidance seed: {counts}")
    except Exception as exc:  # data layer must never block startup
        print(f"WARNING: 8.0 data migration deferred: {exc}")
