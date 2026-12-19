import hashlib
import logging
import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import joinedload, selectinload

from app.access import can_manage_document, document_access_filter
from app.config import settings
from app.dependencies import CurrentUser, DatabaseDependency
from app.models import (
    AuditLog,
    Department,
    Document,
    DocumentPermission,
    DocumentStatus,
    DocumentVisibility,
    PermissionLevel,
    User,
    UserRole,
)
from app.rate_limit import SlidingWindowLimiter, enforce
from app.schemas import (
    DocumentListResponse,
    DocumentRead,
    DocumentShareGrant,
    DocumentShareRead,
    DocumentShareUpdate,
    DownloadUrlResponse,
)
from app.seed import stale_before
from app.services.extractor import CONTENT_TYPES, SUPPORTED_EXTENSIONS
from app.services.ingestion import process_document
from app.services.storage import get_storage
from app.text_search import escape_like

logger = logging.getLogger("documind.documents")

router = APIRouter(prefix="/documents", tags=["Documents"])

DOCUMENT_TYPES = {"incoming", "outgoing", "policy", "contract", "report", "other"}
SECURITY_LEVELS = {"internal", "confidential", "restricted"}
BUSY_STATUSES = {DocumentStatus.UPLOADED.value, DocumentStatus.PROCESSING.value}
# Confidential and restricted documents may not be published company-wide.
COMPANY_WIDE_LEVELS = {"internal"}

# Uploads and reprocessing each cost an embedding run.
upload_limiter = SlidingWindowLimiter(settings.upload_rate_limit_per_minute)


def _with_can_manage(user: User, document: Document) -> Document:
    document.can_manage = can_manage_document(user, document)
    return document


def _clean_optional(value: str | None, max_length: int, label: str) -> str | None:
    if value is None or not value.strip():
        return None
    value = value.strip()
    if len(value) > max_length:
        raise HTTPException(
            status_code=422, detail=f"{label} không được dài quá {max_length} ký tự."
        )
    return value


def _get_accessible_document(
    database: DatabaseDependency,
    current_user: CurrentUser,
    document_id: uuid.UUID,
) -> Document:
    result = database.execute(
        select(Document)
        .options(
            joinedload(Document.department),
            joinedload(Document.owner).joinedload(User.department),
            joinedload(Document.permissions),
        )
        .where(Document.id == document_id, document_access_filter(current_user))
    )
    document = result.unique().scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài liệu.")
    return _with_can_manage(current_user, document)


@router.get("", response_model=DocumentListResponse)
def list_documents(
    database: DatabaseDependency,
    current_user: CurrentUser,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
    status: str | None = None,
    department_id: uuid.UUID | None = None,
) -> DocumentListResponse:
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    filters = [document_access_filter(current_user)]
    if search and search.strip():
        term = f"%{escape_like(search.strip()[:200])}%"
        filters.append(
            Document.title.ilike(term, escape="\\")
            | Document.document_number.ilike(term, escape="\\")
        )
    if status:
        if status not in {item.value for item in DocumentStatus}:
            raise HTTPException(status_code=422, detail="Trạng thái không hợp lệ.")
        filters.append(Document.status == status)
    if department_id:
        filters.append(Document.department_id == department_id)

    total = database.scalar(select(func.count(Document.id)).where(*filters)) or 0
    items = list(
        database.scalars(
            select(Document)
            .options(
                joinedload(Document.department),
                joinedload(Document.owner).joinedload(User.department),
                selectinload(Document.permissions),
            )
            .where(*filters)
            .order_by(Document.created_at.desc(), Document.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return DocumentListResponse(
        items=[
            DocumentRead.model_validate(_with_can_manage(current_user, item)) for item in items
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=DocumentRead, status_code=202)
def upload_document(
    background_tasks: BackgroundTasks,
    database: DatabaseDependency,
    current_user: CurrentUser,
    file: UploadFile = File(...),
    title: str = Form(...),
    document_number: str | None = Form(None),
    document_type: str = Form("other"),
    security_level: str = Form("internal"),
    visibility: str = Form(DocumentVisibility.DEPARTMENT.value),
    department_id: uuid.UUID | None = Form(None),
    issued_at: date | None = Form(None),
    received_at: date | None = Form(None),
    due_at: date | None = Form(None),
) -> Document:
    # A plain ``def`` handler runs in the threadpool, so the blocking S3 upload
    # and database calls below do not stall other requests.
    enforce(upload_limiter, str(current_user.id))
    extension = Path(file.filename or "").suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Chỉ hỗ trợ PDF có text, DOCX và TXT. MVP chưa hỗ trợ OCR.",
        )

    clean_title = _clean_optional(title, 500, "Tiêu đề")
    if not clean_title:
        raise HTTPException(status_code=422, detail="Tiêu đề tài liệu không được để trống.")
    clean_number = _clean_optional(document_number, 150, "Số hiệu")
    if document_type not in DOCUMENT_TYPES:
        raise HTTPException(status_code=422, detail="Loại tài liệu không hợp lệ.")
    if security_level not in SECURITY_LEVELS:
        raise HTTPException(status_code=422, detail="Mức độ bảo mật không hợp lệ.")
    if visibility not in {item.value for item in DocumentVisibility}:
        raise HTTPException(status_code=422, detail="Phạm vi tài liệu không hợp lệ.")
    if (
        visibility == DocumentVisibility.COMPANY.value
        and security_level not in COMPANY_WIDE_LEVELS
    ):
        raise HTTPException(
            status_code=422,
            detail="Tài liệu bảo mật hoặc hạn chế không thể chia sẻ toàn doanh nghiệp.",
        )
    if issued_at and due_at and due_at < issued_at:
        raise HTTPException(status_code=422, detail="Hạn xử lý phải sau ngày ban hành.")

    target_department_id = department_id or current_user.department_id
    if not target_department_id:
        raise HTTPException(status_code=422, detail="Cần chọn phòng ban.")
    if (
        current_user.role != UserRole.ADMIN.value
        and target_department_id != current_user.department_id
    ):
        raise HTTPException(
            status_code=403, detail="Bạn chỉ có thể tải tài liệu lên phòng ban của mình."
        )
    if not database.get(Department, target_department_id):
        raise HTTPException(status_code=422, detail="Phòng ban không hợp lệ.")

    max_size = settings.max_upload_size_mb * 1024 * 1024
    content = file.file.read(max_size + 1)
    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail=f"Tệp vượt quá giới hạn {settings.max_upload_size_mb} MB.",
        )
    if not content:
        raise HTTPException(status_code=422, detail="Tệp tải lên rỗng.")

    document_id = uuid.uuid4()
    safe_filename = Path(file.filename or f"document{extension}").name[:255]
    content_type = CONTENT_TYPES[extension]
    s3_key = (
        f"departments/{target_department_id}/documents/{document_id}/"
        f"versions/1/{uuid.uuid4()}{extension}"
    )
    try:
        get_storage().upload_bytes(s3_key, content, content_type)
    except Exception as exc:
        logger.exception("S3 upload failed for %s", s3_key)
        raise HTTPException(
            status_code=503, detail="Kho lưu trữ tệp đang không khả dụng."
        ) from exc

    document = Document(
        id=document_id,
        department_id=target_department_id,
        owner_id=current_user.id,
        title=clean_title,
        document_number=clean_number,
        document_type=document_type,
        security_level=security_level,
        visibility=visibility,
        status=DocumentStatus.UPLOADED.value,
        status_message="Tệp đã được lưu, đang chờ xử lý.",
        original_filename=safe_filename,
        content_type=content_type,
        file_size=len(content),
        checksum=hashlib.sha256(content).hexdigest(),
        s3_bucket=settings.s3_bucket,
        s3_key=s3_key,
        issued_at=issued_at,
        received_at=received_at,
        due_at=due_at,
    )
    database.add(document)
    database.add(
        AuditLog(
            user_id=current_user.id,
            action="document.upload",
            resource_type="document",
            resource_id=document.id,
            details={"filename": safe_filename, "department_id": str(target_department_id)},
        )
    )
    try:
        database.commit()
    except Exception:
        database.rollback()
        _delete_object_quietly(s3_key)
        raise

    document = database.scalar(
        select(Document)
        .options(
            joinedload(Document.department),
            joinedload(Document.owner).joinedload(User.department),
        )
        .where(Document.id == document_id)
    )
    background_tasks.add_task(process_document, document_id)
    document.can_manage = True
    return document


def _delete_object_quietly(key: str) -> None:
    try:
        get_storage().delete(key)
    except Exception:
        logger.exception("Could not delete S3 object %s", key)


@router.get("/{document_id}", response_model=DocumentRead)
def get_document(
    document_id: uuid.UUID,
    database: DatabaseDependency,
    current_user: CurrentUser,
) -> Document:
    return _get_accessible_document(database, current_user, document_id)


@router.get("/{document_id}/download", response_model=DownloadUrlResponse)
def download_document(
    document_id: uuid.UUID,
    database: DatabaseDependency,
    current_user: CurrentUser,
) -> DownloadUrlResponse:
    document = _get_accessible_document(database, current_user, document_id)
    database.add(
        AuditLog(
            user_id=current_user.id,
            action="document.download",
            resource_type="document",
            resource_id=document.id,
        )
    )
    database.commit()
    return DownloadUrlResponse(
        url=get_storage().create_download_url(
            document.s3_key, document.original_filename
        ),
        expires_in=settings.s3_presigned_expiry_seconds,
    )


@router.post("/{document_id}/reprocess", response_model=DocumentRead, status_code=202)
def reprocess_document(
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    database: DatabaseDependency,
    current_user: CurrentUser,
) -> Document:
    document = _get_accessible_document(database, current_user, document_id)
    if not can_manage_document(current_user, document):
        raise HTTPException(status_code=403, detail="Bạn không có quyền xử lý lại.")
    enforce(upload_limiter, str(current_user.id))
    # Conditional update so two clicks cannot start two ingestion jobs. A busy
    # document that has not moved for a long time is treated as abandoned.
    claimed = database.execute(
        update(Document)
        .where(
            Document.id == document.id,
            or_(Document.status.not_in(BUSY_STATUSES), Document.updated_at < stale_before()),
        )
        .values(status=DocumentStatus.UPLOADED.value, status_message="Đang chờ xử lý lại.")
    ).rowcount
    if not claimed:
        database.rollback()
        raise HTTPException(status_code=409, detail="Tài liệu đang được xử lý.")
    database.add(
        AuditLog(
            user_id=current_user.id,
            action="document.reprocess",
            resource_type="document",
            resource_id=document.id,
        )
    )
    database.commit()
    database.refresh(document)
    background_tasks.add_task(process_document, document.id)
    return _with_can_manage(current_user, document)


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: uuid.UUID,
    database: DatabaseDependency,
    current_user: CurrentUser,
) -> None:
    document = _get_accessible_document(database, current_user, document_id)
    if not can_manage_document(current_user, document):
        raise HTTPException(status_code=403, detail="Bạn không có quyền xóa tài liệu.")
    s3_key = document.s3_key
    database.add(
        AuditLog(
            user_id=current_user.id,
            action="document.delete",
            resource_type="document",
            resource_id=document.id,
            details={"title": document.title, "filename": document.original_filename},
        )
    )
    database.delete(document)
    database.commit()
    # Remove the file after the record is gone: a leftover object is harmless,
    # a record pointing at a missing file is not.
    _delete_object_quietly(s3_key)


def _share_read(database: DatabaseDependency, document: Document) -> DocumentShareRead:
    grants = list(
        database.scalars(
            select(DocumentPermission).where(DocumentPermission.document_id == document.id)
        ).all()
    )
    user_ids = [grant.grantee_id for grant in grants if grant.grantee_type == "user"]
    department_ids = [
        grant.grantee_id for grant in grants if grant.grantee_type == "department"
    ]
    emails = dict(
        database.execute(select(User.id, User.email).where(User.id.in_(user_ids))).all()
    ) if user_ids else {}
    names = dict(
        database.execute(
            select(Department.id, Department.name).where(Department.id.in_(department_ids))
        ).all()
    ) if department_ids else {}
    return DocumentShareRead(
        visibility=document.visibility,
        grants=[
            DocumentShareGrant(
                grantee_type=grant.grantee_type,
                grantee_id=grant.grantee_id,
                label=(emails if grant.grantee_type == "user" else names).get(
                    grant.grantee_id, str(grant.grantee_id)
                ),
                permission=grant.permission,
            )
            for grant in sorted(grants, key=lambda item: (item.grantee_type, str(item.grantee_id)))
        ],
    )


def _get_manageable_document(
    database: DatabaseDependency, current_user: CurrentUser, document_id: uuid.UUID
) -> Document:
    document = _get_accessible_document(database, current_user, document_id)
    if not document.can_manage:
        raise HTTPException(status_code=403, detail="Bạn không có quyền chia sẻ tài liệu này.")
    return document


@router.get("/{document_id}/sharing", response_model=DocumentShareRead)
def get_sharing(
    document_id: uuid.UUID,
    database: DatabaseDependency,
    current_user: CurrentUser,
) -> DocumentShareRead:
    document = _get_manageable_document(database, current_user, document_id)
    return _share_read(database, document)


@router.put("/{document_id}/sharing", response_model=DocumentShareRead)
def update_sharing(
    document_id: uuid.UUID,
    payload: DocumentShareUpdate,
    database: DatabaseDependency,
    current_user: CurrentUser,
) -> DocumentShareRead:
    """Replace the list of departments and people the document is shared with.

    Grants add to what the document's scope already allows; they never widen a
    private document to its whole department.
    """
    document = _get_manageable_document(database, current_user, document_id)
    if document.security_level == "restricted" and (payload.department_ids or payload.user_emails):
        raise HTTPException(
            status_code=422, detail="Tài liệu hạn chế không thể chia sẻ ra ngoài phòng ban."
        )
    if (
        payload.permission == PermissionLevel.MANAGE.value
        and current_user.role == UserRole.EMPLOYEE.value
        and document.owner_id != current_user.id
    ):
        raise HTTPException(
            status_code=403, detail="Chỉ chủ tài liệu hoặc quản lý được trao quyền quản lý."
        )

    department_ids = set(payload.department_ids) - {document.department_id}
    if department_ids:
        found = set(
            database.scalars(select(Department.id).where(Department.id.in_(department_ids))).all()
        )
        if found != department_ids:
            raise HTTPException(status_code=422, detail="Có phòng ban không tồn tại.")

    emails = {email.lower() for email in payload.user_emails}
    users = (
        dict(
            database.execute(
                select(User.email, User.id).where(
                    User.email.in_(emails), User.is_active.is_(True)
                )
            ).all()
        )
        if emails
        else {}
    )
    missing = sorted(emails - set(users))
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Không tìm thấy tài khoản đang hoạt động: {', '.join(missing)}.",
        )

    database.execute(
        DocumentPermission.__table__.delete().where(
            DocumentPermission.document_id == document.id
        )
    )
    for department_id in department_ids:
        database.add(
            DocumentPermission(
                document_id=document.id,
                grantee_type="department",
                grantee_id=department_id,
                permission=payload.permission,
            )
        )
    for user_id in set(users.values()) - {document.owner_id}:
        database.add(
            DocumentPermission(
                document_id=document.id,
                grantee_type="user",
                grantee_id=user_id,
                permission=payload.permission,
            )
        )

    database.add(
        AuditLog(
            user_id=current_user.id,
            action="document.share",
            resource_type="document",
            resource_id=document.id,
            details={
                "department_ids": sorted(str(item) for item in department_ids),
                "user_emails": sorted(users),
                "permission": payload.permission,
            },
        )
    )
    database.commit()
    database.refresh(document)
    return _share_read(database, document)
