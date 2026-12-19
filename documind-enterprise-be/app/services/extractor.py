from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader


@dataclass(slots=True)
class ExtractedPage:
    text: str
    page_number: int | None


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}

# Content types are derived from the extension, never trusted from the client.
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
}


class ExtractionLimitError(ValueError):
    """Raised when a file expands to more text than the configured limit."""


def _docx_text(document) -> str:
    """Paragraphs and table cells in document order (tables hold a lot of the
    content in Vietnamese official documents)."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    lines: list[str] = []
    for block in document.element.body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            text = Paragraph(block, document).text.strip()
            if text:
                lines.append(text)
        elif tag == "tbl":
            for row in Table(block, document).rows:
                cells: list[str] = []
                for cell in row.cells:
                    value = cell.text.strip()
                    # Merged cells repeat; keep each value once per row.
                    if value and (not cells or cells[-1] != value):
                        cells.append(value)
                if cells:
                    lines.append(" | ".join(cells))
    return "\n".join(lines)


def extract_text(
    data: bytes, filename: str, max_characters: int | None = None
) -> list[ExtractedPage]:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError("Định dạng chưa được hỗ trợ. Chỉ chấp nhận PDF, DOCX và TXT.")

    pages: list[ExtractedPage] = []
    total = 0

    def add(text: str, page_number: int | None) -> None:
        nonlocal total
        total += len(text)
        if max_characters is not None and total > max_characters:
            raise ExtractionLimitError(
                "Tài liệu chứa quá nhiều nội dung để lập chỉ mục. "
                "Hãy tách thành các tệp nhỏ hơn."
            )
        pages.append(ExtractedPage(text=text, page_number=page_number))

    if extension == ".pdf":
        reader = PdfReader(BytesIO(data))
        for index, page in enumerate(reader.pages, start=1):
            add((page.extract_text() or "").strip(), index)
        return pages

    if extension == ".docx":
        add(_docx_text(DocxDocument(BytesIO(data))), None)
        return pages

    add(data.decode("utf-8-sig", errors="replace").replace("\x00", "").strip(), None)
    return pages
