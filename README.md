# docpipe

Document ingestion + semantic search on PostgreSQL/pgvector. Built to be boring and correct: resumable ingestion, deduplication, metadata-filtered vector search, and an append-only audit trail enforced at the database level.

## What it does

- **Ingest** a directory of `.txt`/`.md` files: paragraph-aware chunking, local embeddings (fastembed, no API keys), stored in Postgres with pgvector.
- **Resumable & deduplicating**: files are tracked by sha256. Re-running ingest skips ingested files, retries failed ones, and a crash mid-run never corrupts state.
- **Near-duplicate detection**: each document's mean embedding is compared against existing documents; suspected near-dupes (cosine ≥ 0.97) are flagged in the audit log — catches re-uploads with cosmetic edits that hash comparison misses.
- **Search**: HNSW cosine similarity with optional metadata filtering, via explicit SQL.
- **Audit log**: every ingest, failure, and search is recorded. The table is append-only, enforced by a Postgres trigger — the application *cannot* rewrite history, by construction.

## Run it

```bash
docker compose up -d          # Postgres 16 + pgvector on :5433
python -m venv .venv && .venv\Scripts\activate   # (Windows)
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Then:

```bash
curl -X POST localhost:8000/ingest -H "Content-Type: application/json" -d "{\"directory\": \"sample_docs\"}"
curl "localhost:8000/search?q=how+are+repair+measurements+documented&k=3"
curl localhost:8000/audit
```

Interactive docs at `localhost:8000/docs`.

## Design notes

**Why chunks are paragraph-aware.** Retrieval quality depends more on chunk coherence than on model choice. Fixed-width slicing cuts sentences in half; merging whole paragraphs up to a size cap keeps retrieved context readable and self-contained.

**Why the audit log is a trigger, not app code.** Append-only guarantees that live in the application are promises; guarantees that live in the database are properties. A buggy deploy or a compromised client still can't rewrite the trail.

**Why HNSW.** Good recall/latency balance without tuning, and index build cost is irrelevant at this scale. At much larger scale you'd evaluate IVFFlat (cheaper build, needs list tuning) and measure recall against a ground-truth set instead of trusting defaults.

**Why raw SQL for search.** SQLAlchemy could express it, but the HNSW query plan plus metadata filter is exactly the kind of query you want to see and control explicitly. ORM for bookkeeping, SQL for the hot path.

**Why local embeddings.** fastembed (bge-small, 384-dim) runs on CPU with no keys and no cost. Swapping in an API model is a one-file change (`app/embeddings.py`); the schema stores dimension-fixed vectors, so a dimension change is a migration — noted as a real tradeoff, not hidden.

## Tests

```bash
pytest
```

Covers chunking behavior including edge cases (empty input, oversized paragraphs). Integration tests against a throwaway Postgres are the obvious next step.

## Background

Built by [Sarkis Karapetyan](https://linkedin.com/in/sarkisk) — 4 years as sole developer of production Django/PostgreSQL systems and ETL pipelines at American Honda. This project applies the same reliability patterns (resumability, failure handling, audit trails) to the retrieval stack.
