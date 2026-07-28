import os

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.environ.get(
    "DOCPIPE_DB", "postgresql+psycopg://docpipe:docpipe@localhost:5433/docpipe"
)

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)

AUDIT_GUARD = """
CREATE OR REPLACE FUNCTION audit_no_touch() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS audit_guard ON audit_log;
CREATE TRIGGER audit_guard
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_no_touch();
"""


def init_db() -> None:
    from app import models  # noqa: F401  (register models)

    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    models.Base.metadata.create_all(engine)
    with engine.begin() as conn:
        # append-only enforcement lives in the DB, not the app:
        # even a buggy or malicious client cannot rewrite history.
        conn.execute(text(AUDIT_GUARD))
        conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS chunks_embedding_idx ON chunks "
                "USING hnsw (embedding vector_cosine_ops)"
            )
        )
