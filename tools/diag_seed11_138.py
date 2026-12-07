"""Why does the 11.0 seed report new test rows after a full initialisation?"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.database import connection
from backend.database.tables import Base, DiseaseTest, run_safe_migrations

tmp = Path(tempfile.mkdtemp()) / "seed11.db"
engine = connection.create_engine(
    f"sqlite:///{tmp.as_posix()}", connect_args={"check_same_thread": False})
connection.engine = engine
connection.SessionLocal = connection.sessionmaker(
    bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)
run_safe_migrations()

from backend.database.connection import init_db
from backend.database.clinical_seed_11 import seed_clinical_intelligence_11

init_db()
db = connection.SessionLocal()
print("tests before:", db.query(DiseaseTest).count())
counts = seed_clinical_intelligence_11(db)
db.commit()
print("seed_11 counts:", counts)
print("tests after:", db.query(DiseaseTest).count())
db.close()
