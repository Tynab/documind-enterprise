import zipfile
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
    """Raised when a file expands to more content than the configured limits."""


TOO_LARGE_MESSAGE = (
    "Tài liệu chứa quá nhiều nội dung để lập chỉ mục. Hãy tách thành các tệp nhỏ hơn."
)


def check_docx_archive(data: bytes, max_uncompressed_bytes: int) -> None:
    """Reject zip bombs before python-docx parses (and fully inflates) the XML.

    The sizes come from the zip's central directory, so this check reads no
    compressed data; the parser will refuse an entry whose real size differs.
    """
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            total = sum(item.file_size for item in archive.infolist())
            if len(archive.infolist()) > 2000 or total > max_uncompressed_bytes:
                raise ExtractionLimitError(TOO_LARGE_MESSAGE)
    except zipfile.BadZipFile as exc:
        raise ValueError("Tệp DOCX không hợp lệ.") from exc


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
    data: bytes,
    filename: str,
    max_characters: int | None = None,
    max_docx_bytes: int = 40 * 1024 * 1024,
    max_pdf_pages: int = 2000,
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
            raise ExtractionLimitError(TOO_LARGE_MESSAGE)
        pages.append(ExtractedPage(text=text, page_number=page_number))

    if extension == ".pdf":
        reader = PdfReader(BytesIO(data))
        if len(reader.pages) > max_pdf_pages:
            raise ExtractionLimitError(
                f"Tài liệu có hơn {max_pdf_pages} trang. Hãy tách thành các tệp nhỏ hơn."
            )
        for index, page in enumerate(reader.pages, start=1):
            add((page.extract_text() or "").strip(), index)
        return pages

    if extension == ".docx":
        check_docx_archive(data, max_docx_bytes)
        add(_docx_text(DocxDocument(BytesIO(data))), None)
        return pages

    add(data.decode("utf-8-sig", errors="replace").replace("\x00", "").strip(), None)
    return pages
