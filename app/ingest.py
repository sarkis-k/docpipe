"""Resumable, deduplicating document ingestion.

Re-running ingest on the same directory is always safe:
- unchanged files are skipped (sha256 already ingested)
- previously failed files are retried
- a crash mid-run loses only the file being processed, never the run
"""
import hashlib
import pathlib

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.embeddings import embed_texts
from app.models import Chunk, Document, utcnow

CHUNK_MAX_CHARS = 1000
NEAR_DUP_THRESHOLD = 0.97
ALLOWED_SUFFIXES = {".txt", ".md"}


def chunk_text(text: str, max_chars: int = CHUNK_MAX_CHARS) -> list[str]:
    """Merge paragraphs into chunks up to max_chars. Paragraph-aware beats
    fixed-width slicing: retrieval quality depends on chunks being coherent."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for p in paragraphs:
        if len(current) + len(p) + 2 <= max_chars:
            current = f"{current}\n\n{p}" if current else p
        else:
            if current:
                chunks.append(current)
            current = p[:max_chars]
    if current:
        chunks.append(current)
    return chunks


def find_near_duplicate(session: Session, mean_vec: list[float], exclude_id: int) -> tuple[int, float] | None:
    """Compare a document's mean embedding against existing docs.
    Catches re-uploaded content with cosmetic edits that hash dedup misses."""
    row = session.execute(
        select(
            Document.id,
            Document.mean_embedding.cosine_distance(mean_vec).label("dist"),
        )
        .where(Document.id != exclude_id, Document.mean_embedding.is_not(None))
        .order_by("dist")
        .limit(1)
    ).first()
    if row is not None and (1 - row.dist) >= NEAR_DUP_THRESHOLD:
        return row.id, round(1 - row.dist, 4)
    return None


def ingest_file(session: Session, path: pathlib.Path) -> str:
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()

    existing = session.scalar(select(Document).where(Document.sha256 == sha))
    if existing is not None and existing.status == "done":
        return "skipped"  # exact duplicate — resumability + dedup in one check
    if existing is None:
        doc = Document(path=str(path), sha256=sha, size_bytes=len(raw))
        session.add(doc)
        session.commit()
    else:
        doc = existing  # retry a previously failed file

    try:
        chunks = chunk_text(raw.decode("utf-8", errors="replace"))
        if not chunks:
            raise ValueError("no text content")
        vectors = embed_texts(chunks)
        session.query(Chunk).filter(Chunk.document_id == doc.id).delete()
        for i, (content, vec) in enumerate(zip(chunks, vectors)):
            session.add(
                Chunk(
                    document_id=doc.id,
                    chunk_index=i,
                    content=content,
                    embedding=vec,
                    meta={"source": path.name},
                )
            )
        doc.mean_embedding = np.mean(vectors, axis=0).tolist()
        doc.status, doc.error, doc.ingested_at = "done", None, utcnow()
        session.commit()

        audit.log(session, "ingest", {"path": str(path), "sha256": sha, "chunks": len(chunks)})
        dup = find_near_duplicate(session, doc.mean_embedding, doc.id)
        if dup:
            audit.log(
                session,
                "near_duplicate_suspected",
                {"document_id": doc.id, "similar_to": dup[0], "cosine": dup[1]},
            )
        return "ingested"
    except Exception as exc:
        session.rollback()
        doc = session.get(Document, doc.id)
        doc.status, doc.error = "failed", str(exc)[:500]
        session.commit()
        audit.log(session, "ingest_failed", {"path": str(path), "error": str(exc)[:200]})
        return "failed"


def ingest_directory(session: Session, directory: str) -> dict:
    counts = {"ingested": 0, "skipped": 0, "failed": 0}
    root = pathlib.Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(directory)
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() in ALLOWED_SUFFIXES and path.is_file():
            counts[ingest_file(session, path)] += 1
    audit.log(session, "ingest_run", {"directory": directory, **counts})
    return counts
