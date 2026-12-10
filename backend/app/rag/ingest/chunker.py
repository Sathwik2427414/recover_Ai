"""
Text chunking for the ingestion pipeline - SPEC.md section 12.

Strategy: sliding window over sentences, capped at ~512 tokens.
Each chunk carries a char-level span for citation back to source.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


# Rough token estimate: 1 token ≈ 4 chars (English text)
_CHARS_PER_TOKEN = 4


@dataclass
class Chunk:
    index: int
    text: str
    char_start: int
    char_end: int
    metadata: dict = field(default_factory=dict)


def _split_sentences(text: str) -> list[tuple[str, int]]:
    """
    Split text into sentences, returning (sentence, start_offset) pairs.
    Uses a simple regex; good enough for e-commerce documents.
    """
    pattern = re.compile(r"(?<=[.!?])\s+")
    sentences: list[tuple[str, int]] = []
    pos = 0
    for m in pattern.finditer(text):
        sentence = text[pos:m.start() + 1].strip()
        if sentence:
            sentences.append((sentence, pos))
        pos = m.end()
    tail = text[pos:].strip()
    if tail:
        sentences.append((tail, pos))
    return sentences


def chunk_text(
    text: str,
    max_tokens: int = 512,
    overlap_tokens: int = 64,
    doc_metadata: dict | None = None,
) -> list[Chunk]:
    """
    Split `text` into overlapping chunks of at most `max_tokens` tokens.
    Chunks respect sentence boundaries where possible.

    Args:
        text: Full document text.
        max_tokens: Maximum tokens per chunk.
        overlap_tokens: Tokens of overlap between adjacent chunks.
        doc_metadata: Extra metadata to attach to each chunk.

    Returns:
        List of Chunk objects with index, text, char offsets, metadata.
    """
    max_chars = max_tokens * _CHARS_PER_TOKEN
    overlap_chars = overlap_tokens * _CHARS_PER_TOKEN
    metadata = doc_metadata or {}

    sentences = _split_sentences(text)
    if not sentences:
        return []

    chunks: list[Chunk] = []
    chunk_idx = 0
    i = 0  # sentence pointer

    while i < len(sentences):
        # Build a window of sentences up to max_chars
        window_sentences: list[tuple[str, int]] = []
        window_chars = 0

        j = i
        while j < len(sentences):
            s_text, s_pos = sentences[j]
            if window_chars + len(s_text) + 1 > max_chars and window_sentences:
                break
            window_sentences.append(sentences[j])
            window_chars += len(s_text) + 1
            j += 1

        if not window_sentences:
            # Single sentence exceeds max — take it anyway
            window_sentences = [sentences[i]]
            j = i + 1

        chunk_text_str = " ".join(s for s, _ in window_sentences)
        char_start = window_sentences[0][1]
        char_end = char_start + len(chunk_text_str)

        chunks.append(Chunk(
            index=chunk_idx,
            text=chunk_text_str,
            char_start=char_start,
            char_end=min(char_end, len(text)),
            metadata={**metadata, "sentence_count": len(window_sentences)},
        ))
        chunk_idx += 1

        # Advance by window size minus overlap
        overlap_sent = 0
        overlap_acc = 0
        for s_text, _ in reversed(window_sentences):
            if overlap_acc >= overlap_chars:
                break
            overlap_acc += len(s_text) + 1
            overlap_sent += 1

        advance = max(1, len(window_sentences) - overlap_sent)
        i += advance

    return chunks

