from fastembed import TextEmbedding

_model: TextEmbedding | None = None


def get_model() -> TextEmbedding:
    global _model
    if _model is None:
        _model = TextEmbedding("BAAI/bge-small-en-v1.5")  # 384-dim, runs on CPU
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    return [e.tolist() for e in get_model().embed(texts)]


def embed_query(q: str) -> list[float]:
    return embed_texts([q])[0]
