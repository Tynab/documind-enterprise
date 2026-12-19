import logging
import uuid

from langchain_text_splitters import RecursiveCharacterTextSplitter
from sqlalchemy import delete, select, update

from app.config import settings
from app.database import SessionLocal
from app.models import Document, DocumentChunk, DocumentStatus
from app.services.embeddings import EmbeddingsUnavailableError, get_embeddings, validate_vector
from app.services.extractor import ExtractionLimitError, extract_text
from app.services.storage import get_storage

logger = logging.getLogger("documind.ingestion")


class IngestionError(Exception):
    """An error whose message is safe to show to users."""


def split_pages(pages) -> list[tuple[str, int | None, int]]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunk_payloads: list[tuple[str, int | None, int]] = []
    for page in pages:
        for chunk_text in splitter.split_text(page.text):
            chunk_text = chunk_text.strip()
            if not chunk_text:
                continue
            if len(chunk_payloads) >= settings.max_chunks_per_document:
                raise IngestionError(
                    "Tài liệu quá dài: vượt giới hạn "
                    f"{settings.max_chunks_per_document} đoạn. Hãy tách thành tệp nhỏ hơn."
                )
            chunk_payloads.append((chunk_text, page.page_number, len(chunk_payloads)))
    return chunk_payloads


def _set_status(document_id: uuid.UUID, status: str, message: str) -> None:
    with SessionLocal() as database:
        database.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(status=status, status_message=message)
        )
        database.commit()


def process_document(document_id: uuid.UUID) -> None:
    database = SessionLocal()
    try:
        document = database.scalar(select(Document).where(Document.id == document_id))
        if not document:
            return

        document.status = DocumentStatus.PROCESSING.value
        document.status_message = "Đang trích xuất và lập chỉ mục nội dung."
        database.commit()

        data = get_storage().download_bytes(document.s3_key)
        try:
            pages = extract_text(
                data,
                document.original_filename,
                max_characters=settings.max_extracted_characters,
            )
        except ExtractionLimitError as exc:
            raise IngestionError(str(exc)) from exc
        except Exception as exc:
            raise IngestionError(
                "Không đọc được nội dung tệp. Tệp có thể bị hỏng hoặc được bảo vệ."
            ) from exc
        pages_with_text = [page for page in pages if page.text.strip()]

        if not pages_with_text:
            document.status = DocumentStatus.NO_TEXT.value
            document.status_message = (
                "Không trích xuất được text. MVP hiện chưa hỗ trợ tài liệu scan/OCR."
            )
            document.page_count = len(pages)
            document.chunk_count = 0
            database.execute(
                delete(DocumentChunk).where(DocumentChunk.document_id == document.id)
            )
            database.commit()
            return

        chunk_payloads = split_pages(pages_with_text)
        embeddings = get_embeddings().embed_documents(
            [payload[0] for payload in chunk_payloads]
        )
        database.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document.id)
        )

        for (content, page_number, index), embedding in zip(
            chunk_payloads, embeddings, strict=True
        ):
            database.add(
                DocumentChunk(
                    document_id=document.id,
                    department_id=document.department_id,
                    chunk_index=index,
                    page_number=page_number,
                    content=content,
                    token_count=max(1, len(content) // 4),
                    embedding=validate_vector(embedding),
                    attributes={"source": document.original_filename},
                )
            )

        document.page_count = len(pages)
        document.chunk_count = len(chunk_payloads)
        document.status = DocumentStatus.READY.value
        document.status_message = "Tài liệu đã sẵn sàng để hỏi đáp."
        database.commit()
    except Exception as exc:
        database.rollback()
        if isinstance(exc, IngestionError):
            message = str(exc)
        elif isinstance(exc, EmbeddingsUnavailableError):
            message = "Chưa cấu hình dịch vụ embedding (OPENAI_API_KEY)."
        else:
            # Raw exceptions can include bucket names, SQL or provider details;
            # keep them in the server log, not in a message every reader sees.
            logger.exception("Ingestion failed for document %s", document_id)
            message = "Lập chỉ mục thất bại do lỗi hệ thống. Hãy thử xử lý lại sau."
        try:
            _set_status(document_id, DocumentStatus.FAILED.value, message)
        except Exception:
            logger.exception("Could not mark document %s as failed", document_id)
    finally:
        database.close()
