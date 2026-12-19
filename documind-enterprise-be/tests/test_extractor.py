from io import BytesIO

import pytest
from docx import Document

from app.services.extractor import ExtractionLimitError, extract_text


def test_extract_utf8_text() -> None:
    pages = extract_text("Quy định nghỉ phép".encode(), "policy.txt")
    assert pages[0].text == "Quy định nghỉ phép"
    assert pages[0].page_number is None


def test_extract_docx_paragraphs() -> None:
    document = Document()
    document.add_paragraph("Điều 1. Phạm vi áp dụng")
    document.add_paragraph("Điều 2. Trách nhiệm thi hành")
    buffer = BytesIO()
    document.save(buffer)

    pages = extract_text(buffer.getvalue(), "regulation.docx")
    assert "Điều 1" in pages[0].text
    assert "Điều 2" in pages[0].text


def test_extract_docx_tables_in_order() -> None:
    document = Document()
    document.add_paragraph("Bảng phụ cấp")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Khoản"
    table.cell(0, 1).text = "Mức"
    table.cell(1, 0).text = "Ăn trưa"
    table.cell(1, 1).text = "900.000"
    document.add_paragraph("Hiệu lực từ 01/01/2026")
    buffer = BytesIO()
    document.save(buffer)

    text = extract_text(buffer.getvalue(), "allowance.docx")[0].text
    assert text.splitlines() == [
        "Bảng phụ cấp",
        "Khoản | Mức",
        "Ăn trưa | 900.000",
        "Hiệu lực từ 01/01/2026",
    ]


def test_extraction_stops_at_character_limit() -> None:
    with pytest.raises(ExtractionLimitError):
        extract_text(("a" * 5000).encode(), "big.txt", max_characters=1000)


def test_unsupported_extension_is_rejected() -> None:
    with pytest.raises(ValueError):
        extract_text(b"MZ", "tool.exe")
