"""
Document parsers for the ingestion pipeline - SPEC.md section 12.
Supports: PDF, DOCX, Markdown, plain text.
Each parser returns plain text; chunking is separate.
"""
from __future__ import annotations

import io
import re
from pathlib import Path


def parse_text(content: bytes | str) -> str:
    """Plain text — decode if bytes."""
    if isinstance(content, bytes):
        return content.decode("utf-8", errors="replace")
    return content


def parse_markdown(content: bytes | str) -> str:
    """Strip markdown syntax, return plain text."""
    text = parse_text(content)
    try:
        import markdown as md  # noqa: PLC0415
        from html.parser import HTMLParser  # noqa: PLC0415

        class _Stripper(HTMLParser):
            def __init__(self):
                super().__init__()
                self._parts: list[str] = []

            def handle_data(self, data: str):
                self._parts.append(data)

            def get_text(self) -> str:
                return " ".join(self._parts)

        html = md.markdown(text)
        s = _Stripper()
        s.feed(html)
        return s.get_text()
    except ImportError:
        # Fallback: strip common markdown syntax with regex
        text = re.sub(r"#{1,6}\s+", "", text)       # headers
        text = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", text)  # bold/italic
        text = re.sub(r"`[^`]+`", "", text)          # inline code
        text = re.sub(r"!\[[^\]]*\]\([^\)]*\)", "", text)  # images
        text = re.sub(r"\[[^\]]*\]\([^\)]*\)", "", text)   # links
        return text.strip()


def parse_pdf(content: bytes) -> str:
    """Extract text from a PDF binary."""
    try:
        from pypdf import PdfReader  # noqa: PLC0415
        reader = PdfReader(io.BytesIO(content))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(pages)
    except ImportError:
        raise RuntimeError(
            "pypdf is required for PDF parsing. Install it: pip install pypdf"
        )


def parse_docx(content: bytes) -> str:
    """Extract text from a DOCX binary."""
    try:
        from docx import Document  # noqa: PLC0415
        doc = Document(io.BytesIO(content))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return "\n\n".join(paragraphs)
    except ImportError:
        raise RuntimeError(
            "python-docx is required for DOCX parsing. Install it: pip install python-docx"
        )


def parse_document(content: bytes, filename: str) -> str:
    """
    Dispatch to the appropriate parser based on file extension.
    Returns clean plain text suitable for chunking.
    """
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return parse_pdf(content)
    elif ext in (".docx", ".doc"):
        return parse_docx(content)
    elif ext in (".md", ".markdown"):
        return parse_markdown(content)
    else:
        return parse_text(content)

