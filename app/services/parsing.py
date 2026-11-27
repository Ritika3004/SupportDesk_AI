"""Turn uploaded files into (page_number, text) pairs."""

import io
from dataclasses import dataclass

SUPPORTED = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "text/plain": "txt",
    "text/markdown": "txt",
}
EXTENSIONS = {".pdf": "pdf", ".docx": "docx", ".txt": "txt", ".md": "txt"}


class UnsupportedFileError(ValueError):
    pass


@dataclass
class Page:
    number: int | None
    text: str


def detect_kind(filename: str, content_type: str | None) -> str:
    lower = filename.lower()
    for ext, kind in EXTENSIONS.items():
        if lower.endswith(ext):
            return kind
    if content_type and content_type in SUPPORTED:
        return SUPPORTED[content_type]
    raise UnsupportedFileError(f"Unsupported file type: {filename} ({content_type})")


def parse_document(data: bytes, kind: str) -> list[Page]:
    if kind == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return [
            Page(number=i + 1, text=(page.extract_text() or "").strip())
            for i, page in enumerate(reader.pages)
        ]
    if kind == "docx":
        import docx

        d = docx.Document(io.BytesIO(data))
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return [Page(number=None, text="\n".join(parts))]
    if kind == "txt":
        return [Page(number=None, text=data.decode("utf-8", errors="replace"))]
    raise UnsupportedFileError(kind)
