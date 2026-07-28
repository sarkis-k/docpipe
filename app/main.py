from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session

from app import audit
from app.db import SessionLocal, init_db
from app.embeddings import embed_query
from app.ingest import ingest_directory
from app.models import AuditLog, Chunk, Document

app = FastAPI(title="docpipe", description="Document ingestion + pgvector semantic search")


@app.on_event("startup")
def startup() -> None:
    init_db()


def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


class IngestRequest(BaseModel):
    directory: str


@app.post("/ingest")
def ingest(req: IngestRequest, session: Session = Depends(get_session)):
    try:
        return ingest_directory(session, req.directory)
    except FileNotFoundError:
        raise HTTPException(404, f"directory not found: {req.directory}")


@app.get("/search")
def search(
    q: str,
    k: int = Query(5, ge=1, le=50),
    source: str | None = None,
    session: Session = Depends(get_session),
):
    qvec = embed_query(q)
    # pgvector's SQLAlchemy type binds the list natively — no string casting.
    # cosine_distance maps to the <=> operator and uses the HNSW index.
    distance = Chunk.embedding.cosine_distance(qvec)
    stmt = (
        select(
            Chunk.content,
            Chunk.meta,
            Document.path,
            (1 - distance).label("score"),
        )
        .join(Document, Document.id == Chunk.document_id)
        .order_by(distance)
        .limit(k)
    )
    if source is not None:
        # meta is JSON; ->> 'source' as text, compared to the filter value
        stmt = stmt.where(cast(Chunk.meta["source"], String) == source)
    rows = session.execute(stmt).mappings().all()
    audit.log(session, "search", {"q": q, "k": k, "source": source, "results": len(rows)}, actor="api")
    return {"query": q, "results": [dict(r) for r in rows]}


@app.get("/documents")
def documents(session: Session = Depends(get_session)):
    docs = session.scalars(select(Document).order_by(Document.id)).all()
    return [
        {"id": d.id, "path": d.path, "status": d.status, "error": d.error, "size": d.size_bytes}
        for d in docs
    ]


@app.get("/audit")
def audit_trail(limit: int = Query(50, ge=1, le=500), session: Session = Depends(get_session)):
    rows = session.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
    return [{"ts": str(r.ts), "actor": r.actor, "action": r.action, "detail": r.detail} for r in rows]
