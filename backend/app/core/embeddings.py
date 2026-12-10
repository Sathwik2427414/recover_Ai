"""
EmbeddingClient interface and default implementation using
sentence-transformers BAAI/bge-small-en-v1.5 (384 dims).

SPEC.md section 4: "behind an EmbeddingClient interface … swappable."
All code calls this interface — never sentence_transformers directly.
"""
from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from typing import Sequence

from app.config import settings


class EmbeddingClient(ABC):
    """Abstract embedding interface."""

    @abstractmethod
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one embedding vector per text."""

    async def embed_one(self, text: str) -> list[float]:
        results = await self.embed([text])
        return results[0]

    @property
    @abstractmethod
    def dim(self) -> int:
        """Embedding dimension."""


class SentenceTransformerClient(EmbeddingClient):
    """
    Real implementation using sentence-transformers.
    Loaded lazily so tests that inject a fake don't pay the import cost.
    """

    _model = None

    def __init__(self, model_name: str | None = None) -> None:
        self._model_name = model_name or settings.EMBEDDING_MODEL

    def _get_model(self):
        if SentenceTransformerClient._model is None:
            from sentence_transformers import SentenceTransformer  # noqa: PLC0415
            SentenceTransformerClient._model = SentenceTransformer(self._model_name)
        return SentenceTransformerClient._model

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        import asyncio  # noqa: PLC0415
        model = self._get_model()
        loop = asyncio.get_event_loop()
        # run_in_executor to avoid blocking the event loop
        vecs = await loop.run_in_executor(None, lambda: model.encode(list(texts), normalize_embeddings=True))
        return [v.tolist() for v in vecs]

    @property
    def dim(self) -> int:
        return settings.EMBEDDING_DIM


class FakeEmbeddingClient(EmbeddingClient):
    """
    Deterministic fake for unit tests.
    Hashes the text into a 384-dim float vector — reproducible, no model needed.
    """

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        results = []
        for text in texts:
            h = hashlib.sha256(text.encode()).digest()
            # Expand 32 bytes → 384 floats in [0, 1)
            floats = []
            for _ in range(settings.EMBEDDING_DIM):
                floats.append((h[0] ^ h[1]) / 255.0)
                h = hashlib.sha256(h).digest()
            # Normalise to unit vector
            norm = sum(x * x for x in floats) ** 0.5 or 1.0
            results.append([x / norm for x in floats])
        return results

    @property
    def dim(self) -> int:
        return settings.EMBEDDING_DIM


# ---------------------------------------------------------------------------
# Module-level singleton — override in tests or at startup
# ---------------------------------------------------------------------------
_client: EmbeddingClient | None = None


def get_embedding_client() -> EmbeddingClient:
    import importlib.util  # noqa: PLC0415

    global _client
    if _client is None:
        if importlib.util.find_spec("sentence_transformers") is not None:
            _client = SentenceTransformerClient()
        else:
            _client = FakeEmbeddingClient()
    return _client


def set_embedding_client(client: EmbeddingClient) -> None:
    """Inject a custom client (used in tests and demo mode)."""
    global _client
    _client = client
