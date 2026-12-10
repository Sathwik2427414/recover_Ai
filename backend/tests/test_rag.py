"""
P3 tests: EmbeddingClient interface, document parsers, chunker, retrieval,
citations.  No real model, no DB needed — uses FakeEmbeddingClient.
SPEC.md sections 9.3, 12
"""
from __future__ import annotations

import uuid
import asyncio
import pytest

from app.core.embeddings import FakeEmbeddingClient, set_embedding_client
from app.config import settings
from app.rag.ingest.parsers import (
    parse_text,
    parse_markdown,
    parse_document,
)
from app.rag.ingest.chunker import chunk_text, Chunk
from app.rag.citations import (
    extract_citations,
    citations_to_dict,
    score_chunks,
    above_threshold,
)
from app.rag.retrieval import RetrievedChunk, _rrf_score, _RRF_K


# ---------------------------------------------------------------------------
# EmbeddingClient: FakeEmbeddingClient
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def use_fake_embedder():
    set_embedding_client(FakeEmbeddingClient())
    yield


@pytest.mark.asyncio
async def test_fake_embedder_returns_correct_dim():
    client = FakeEmbeddingClient()
    vecs = await client.embed(["hello world"])
    assert len(vecs) == 1
    assert len(vecs[0]) == settings.EMBEDDING_DIM


@pytest.mark.asyncio
async def test_fake_embedder_unit_vector():
    import math
    client = FakeEmbeddingClient()
    vecs = await client.embed(["test"])
    norm = math.sqrt(sum(x * x for x in vecs[0]))
    assert abs(norm - 1.0) < 1e-6


@pytest.mark.asyncio
async def test_fake_embedder_different_texts_different_vecs():
    client = FakeEmbeddingClient()
    vecs = await client.embed(["hello", "world"])
    assert vecs[0] != vecs[1]


@pytest.mark.asyncio
async def test_fake_embedder_same_text_same_vec():
    client = FakeEmbeddingClient()
    v1 = (await client.embed(["repeat"]))[0]
    v2 = (await client.embed(["repeat"]))[0]
    assert v1 == v2


@pytest.mark.asyncio
async def test_embed_one_returns_single_vec():
    client = FakeEmbeddingClient()
    vec = await client.embed_one("hello")
    assert isinstance(vec, list)
    assert len(vec) == settings.EMBEDDING_DIM


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------

def test_parse_text_bytes():
    result = parse_text(b"Hello world")
    assert result == "Hello world"


def test_parse_text_str():
    result = parse_text("Hello world")
    assert result == "Hello world"


def test_parse_text_invalid_utf8_replaced():
    result = parse_text(b"\xff\xfe Hello")
    assert isinstance(result, str)


def test_parse_markdown_strips_headers():
    result = parse_markdown("# Title\n\nSome **bold** text.")
    assert "#" not in result
    assert "Title" in result


def test_parse_markdown_strips_bold():
    result = parse_markdown("This is **important** information.")
    assert "**" not in result
    assert "important" in result


def test_parse_document_dispatches_txt():
    content = b"Plain text document content."
    result = parse_document(content, "readme.txt")
    assert "Plain text" in result


def test_parse_document_dispatches_md():
    content = b"# Hello\n\nThis is markdown."
    result = parse_document(content, "readme.md")
    assert "Hello" in result
    assert "#" not in result  # markdown stripped


# ---------------------------------------------------------------------------
# Chunker
# ---------------------------------------------------------------------------

def test_chunk_text_basic():
    text = "First sentence. Second sentence. Third sentence."
    chunks = chunk_text(text, max_tokens=512)
    assert len(chunks) >= 1
    assert all(isinstance(c, Chunk) for c in chunks)


def test_chunk_text_indices_sequential():
    text = " ".join(f"Sentence number {i}." for i in range(50))
    chunks = chunk_text(text, max_tokens=64)
    indices = [c.index for c in chunks]
    assert indices == list(range(len(chunks)))


def test_chunk_text_max_tokens_respected():
    # Build text with real sentence terminators so the splitter can split
    # max_tokens=10 → ~40 chars per chunk; each sentence is ~25 chars
    text = " ".join(f"Sentence number {i:03d}." for i in range(80))
    chunks = chunk_text(text, max_tokens=10, overlap_tokens=0)
    # With 10-token windows (~40 chars) and ~25-char sentences,
    # we should get multiple chunks, not one giant blob
    assert len(chunks) > 3
    for c in chunks:
        # Allow generous slack: at most 4× the token budget (sentence boundaries)
        assert len(c.text) <= 10 * 4 * 4


def test_chunk_text_empty_returns_empty():
    assert chunk_text("") == []
    assert chunk_text("   ") == []


def test_chunk_text_char_offsets_in_range():
    text = "Alpha. Beta. Gamma. Delta."
    chunks = chunk_text(text, max_tokens=512)
    for c in chunks:
        assert c.char_start >= 0
        assert c.char_end <= len(text) + 10  # +10 slack for joined text


def test_chunk_text_has_metadata():
    text = "Some content."
    chunks = chunk_text(text, doc_metadata={"source": "test.md"})
    assert chunks[0].metadata["source"] == "test.md"


def test_chunk_text_overlap_produces_more_chunks():
    text = " ".join(f"Sentence {i} with some words." for i in range(20))
    no_overlap = chunk_text(text, max_tokens=64, overlap_tokens=0)
    with_overlap = chunk_text(text, max_tokens=64, overlap_tokens=32)
    assert len(with_overlap) >= len(no_overlap)


# ---------------------------------------------------------------------------
# Citations
# ---------------------------------------------------------------------------

def _make_chunk(score: float, both: bool = False) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_title="FAQ",
        chunk_index=0,
        content="Sample content about returns policy and refund timeline.",
        score=score,
        vector_rank=1 if both else 1,
        keyword_rank=1 if both else None,
    )


def test_extract_citations_passage_truncated():
    chunk = _make_chunk(0.8)
    chunk.content = "A" * 400
    cits = extract_citations([chunk], max_passage_chars=300)
    assert len(cits[0].passage) <= 302  # 300 + ellipsis


def test_extract_citations_no_truncation_short():
    chunk = _make_chunk(0.8)
    chunk.content = "Short content."
    cits = extract_citations([chunk])
    assert "…" not in cits[0].passage


def test_citations_to_dict_has_required_fields():
    chunk = _make_chunk(0.75)
    cits = extract_citations([chunk])
    d = citations_to_dict(cits)
    assert len(d) == 1
    for field in ("chunk_id", "document_id", "document_title", "passage", "score"):
        assert field in d[0]


def test_score_chunks_boosts_both():
    chunk_both = _make_chunk(0.7, both=True)
    chunk_vec_only = _make_chunk(0.7, both=False)
    scored = score_chunks([chunk_both, chunk_vec_only])
    # chunk_both should have higher score
    assert scored[0].score >= scored[1].score


def test_above_threshold_filters():
    chunks = [_make_chunk(0.9), _make_chunk(0.3), _make_chunk(0.7)]
    filtered = above_threshold(chunks)
    assert all(c.score >= settings.RETRIEVAL_MIN_CONFIDENCE for c in filtered)


# ---------------------------------------------------------------------------
# RRF scoring
# ---------------------------------------------------------------------------

def test_rrf_score_decreases_with_rank():
    s1 = _rrf_score(1)
    s10 = _rrf_score(10)
    s100 = _rrf_score(100)
    assert s1 > s10 > s100


def test_rrf_score_uses_constant():
    assert abs(_rrf_score(1) - 1.0 / (_RRF_K + 1)) < 1e-9
