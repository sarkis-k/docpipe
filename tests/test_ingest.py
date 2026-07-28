"""Unit tests that don't need the database — run with: pytest"""
from app.ingest import chunk_text


def test_chunks_respect_max_chars():
    text = "\n\n".join(f"paragraph {i} " + "x" * 300 for i in range(10))
    chunks = chunk_text(text, max_chars=1000)
    assert all(len(c) <= 1000 for c in chunks)
    assert len(chunks) > 1


def test_paragraphs_kept_together_when_they_fit():
    chunks = chunk_text("short one\n\nshort two", max_chars=1000)
    assert chunks == ["short one\n\nshort two"]


def test_empty_input():
    assert chunk_text("") == []
    assert chunk_text("\n\n\n") == []


def test_oversized_paragraph_is_truncated_not_lost():
    chunks = chunk_text("x" * 5000, max_chars=1000)
    assert len(chunks) == 1
    assert len(chunks[0]) == 1000
