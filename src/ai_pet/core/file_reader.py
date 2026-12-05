"""Safe read-only file parser for drag-and-drop summarization and multimodal analysis.

This module is strictly headless and must NEVER import PySide6 or execute dropped files.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Literal

FileKind = Literal["text", "code", "pdf", "image"]

TEXT_EXTENSIONS: frozenset[str] = frozenset({
    ".txt",
    ".md",
    ".markdown",
    ".log",
    ".csv",
    ".rst",
    ".ini",
    ".cfg",
})

CODE_EXTENSIONS: frozenset[str] = frozenset({
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".html",
    ".css",
    ".sql",
    ".sh",
    ".ps1",
    ".bat",
    ".c",
    ".cpp",
    ".h",
    ".java",
    ".go",
    ".rs",
    ".xml",
})

IMAGE_MIME_BY_EXT: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
}

SUPPORTED_EXTENSIONS: frozenset[str] = (
    TEXT_EXTENSIONS | CODE_EXTENSIONS | frozenset({".pdf"}) | frozenset(IMAGE_MIME_BY_EXT.keys())
)

DEFAULT_MAX_CHARS = 12_000
DEFAULT_MAX_TEXT_BYTES = 2 * 1024 * 1024  # 2 MB
DEFAULT_MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB
DEFAULT_MAX_PDF_BYTES = 12 * 1024 * 1024  # 12 MB


class FileReadError(ValueError):
    """Raised when a dropped file cannot be safely read or is unsupported."""

    def __init__(self, message: str, *, code: str = "unreadable") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class DroppedFileContent:
    """Normalized, size-bounded representation of a user-dropped local file."""

    file_name: str
    extension: str
    kind: FileKind
    text_content: str = ""
    image_bytes: bytes = b""
    mime_type: str = ""
    truncated: bool = False
    size_bytes: int = 0


def _decode_text_bytes(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp950", "gb18030", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_pdf_text_fallback(raw: bytes) -> str:
    """Best-effort text extraction for simple uncompressed PDF text operators."""
    decoded = raw.decode("latin-1", errors="ignore")
    chunks: list[str] = []
    for match in re.finditer(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", decoded):
        token = match.group(1)
        token = token.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
        cleaned = token.strip()
        if cleaned:
            chunks.append(cleaned)
    return "\n".join(chunks).strip()


def _read_pdf_text(path: Path, raw: bytes) -> str:
    try:
        import pypdf  # type: ignore[import-not-found]

        reader = pypdf.PdfReader(str(path))
        pages_text: list[str] = []
        for page in reader.pages:
            extracted = (page.extract_text() or "").strip()
            if extracted:
                pages_text.append(extracted)
        combined = "\n\n".join(pages_text).strip()
        if combined:
            return combined
    except ImportError:
        pass
    except Exception as exc:
        raise FileReadError(f"Failed to read PDF: {exc}", code="pdf_unreadable") from exc

    fallback = _extract_pdf_text_fallback(raw)
    if fallback:
        return fallback
    raise FileReadError(
        "Unable to extract text from this PDF (it may be scanned or compressed without pypdf).",
        code="pdf_no_text",
    )


def read_dropped_file(
    file_path: str | Path,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    max_image_bytes: int = DEFAULT_MAX_IMAGE_BYTES,
) -> DroppedFileContent:
    """Safely inspect and read a user-dropped local file without executing it."""
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise FileReadError(f"File not found: {path}", code="not_found")

    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise FileReadError(
            f"Unsupported file extension: {ext or '(none)'}",
            code="unsupported",
        )

    size_bytes = path.stat().st_size
    if size_bytes == 0:
        raise FileReadError(f"File is empty: {path.name}", code="empty")

    char_limit = max(200, int(max_chars))

    # Image files -> raw bytes for multimodal vision analysis
    if ext in IMAGE_MIME_BY_EXT:
        if size_bytes > max_image_bytes:
            raise FileReadError(
                f"Image exceeds limit ({size_bytes} > {max_image_bytes} bytes).",
                code="too_large",
            )
        image_bytes = path.read_bytes()
        return DroppedFileContent(
            file_name=path.name,
            extension=ext,
            kind="image",
            image_bytes=image_bytes,
            mime_type=IMAGE_MIME_BY_EXT[ext],
            truncated=False,
            size_bytes=size_bytes,
        )

    # PDF files -> extracted text
    if ext == ".pdf":
        if size_bytes > DEFAULT_MAX_PDF_BYTES:
            raise FileReadError(
                f"PDF exceeds limit ({size_bytes} > {DEFAULT_MAX_PDF_BYTES} bytes).",
                code="too_large",
            )
        raw = path.read_bytes()
        text = _read_pdf_text(path, raw)
        truncated = len(text) > char_limit
        if truncated:
            text = text[:char_limit]
        return DroppedFileContent(
            file_name=path.name,
            extension=ext,
            kind="pdf",
            text_content=text,
            mime_type="application/pdf",
            truncated=truncated,
            size_bytes=size_bytes,
        )

    # Plain text / code files -> bounded read + UTF-8 decode + char cap
    read_cap = min(size_bytes, DEFAULT_MAX_TEXT_BYTES)
    with path.open("rb") as handle:
        raw = handle.read(read_cap)

    text = _decode_text_bytes(raw)
    if not text.strip():
        raise FileReadError(f"File contains no readable text: {path.name}", code="empty")

    truncated = (size_bytes > read_cap) or (len(text) > char_limit)
    if len(text) > char_limit:
        text = text[:char_limit]

    kind: FileKind = "code" if ext in CODE_EXTENSIONS else "text"
    return DroppedFileContent(
        file_name=path.name,
        extension=ext,
        kind=kind,
        text_content=text,
        mime_type="text/plain",
        truncated=truncated,
        size_bytes=size_bytes,
    )


__all__ = [
    "CODE_EXTENSIONS",
    "DEFAULT_MAX_CHARS",
    "DEFAULT_MAX_IMAGE_BYTES",
    "DroppedFileContent",
    "FileKind",
    "FileReadError",
    "IMAGE_MIME_BY_EXT",
    "SUPPORTED_EXTENSIONS",
    "TEXT_EXTENSIONS",
    "read_dropped_file",
]
