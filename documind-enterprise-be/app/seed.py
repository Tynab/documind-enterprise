from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Department, Document, DocumentStatus, User, UserRole
from app.security import hash_password

DEPARTMENTS = [
    {
        "code": "FINANCE",
        "name": "Phòng Tài chính",
        "description": "Quản lý ngân sách, kế toán và báo cáo tài chính.",
        "color": "#19715f",
    },
    {
        "code": "HR",
        "name": "Phòng Nhân sự",
        "description": "Quản lý nhân sự, chính sách và hồ sơ lao động.",
        "color": "#b46b35",
    },
    {
        "code": "LEGAL",
        "name": "Phòng Pháp lý",
        "description": "Quản lý hợp đồng, quy định và hồ sơ pháp lý.",
        "color": "#5f63a8",
    },
]


def ensure_departments(database: Session) -> dict[str, Department]:
    departments: dict[str, Department] = {}
    for payload in DEPARTMENTS:
        department = database.scalar(
            select(Department).where(Department.code == payload["code"])
        )
        if not department:
            department = Department(**payload)
            database.add(department)
            database.flush()
        departments[payload["code"]] = department
    database.commit()
    return departments


def stale_before() -> datetime:
    return datetime.now(UTC) - timedelta(minutes=settings.ingestion_stale_minutes)


def recover_interrupted_documents(database: Session) -> int:
    """Background ingestion runs in-process, so a restart can strand documents in
    uploaded/processing. Mark the ones that have not moved for a while as failed
    so a manager can reprocess them; recent ones may belong to another instance
    that is still working on them."""
    result = database.execute(
        update(Document)
        .where(
            Document.status.in_(
                [DocumentStatus.UPLOADED.value, DocumentStatus.PROCESSING.value]
            ),
            Document.updated_at < stale_before(),
        )
        .values(
            status=DocumentStatus.FAILED.value,
            status_message="Xử lý bị gián đoạn khi máy chủ khởi động lại. Hãy bấm xử lý lại.",
        )
    )
    database.commit()
    return result.rowcount or 0


def ensure_bootstrap_admin(database: Session) -> None:
    """Create the first admin from env so production needs no demo data."""
    # Start a brand-new installation with the default departments; after that
    # admins manage them through the API.
    if not database.scalar(select(Department.id).limit(1)):
        ensure_departments(database)
    email = (settings.bootstrap_admin_email or "").strip().lower()
    if not email or not settings.bootstrap_admin_password:
        return
    if database.scalar(select(User.id).where(User.role == UserRole.ADMIN.value).limit(1)):
        return
    if database.scalar(select(User.id).where(User.email == email)):
        return
    database.add(
        User(
            email=email,
            full_name="Quản trị hệ thống",
            role=UserRole.ADMIN.value,
            department_id=None,
            hashed_password=hash_password(settings.bootstrap_admin_password),
        )
    )
    database.commit()


def seed_database(database: Session) -> None:
    departments = ensure_departments(database)

    demo_users = [
        ("admin@documind.vn", "Quản trị hệ thống", UserRole.ADMIN.value, None),
        (
            "finance@documind.vn",
            "Nguyễn Minh Tài",
            UserRole.MANAGER.value,
            departments["FINANCE"].id,
        ),
        (
            "hr@documind.vn",
            "Trần Thu Hà",
            UserRole.MANAGER.value,
            departments["HR"].id,
        ),
        (
            "legal@documind.vn",
            "Lê Hoàng Minh",
            UserRole.MANAGER.value,
            departments["LEGAL"].id,
        ),
    ]

    for email, full_name, role, department_id in demo_users:
        if not database.scalar(select(User).where(User.email == email)):
            database.add(
                User(
                    email=email,
                    full_name=full_name,
                    role=role,
                    department_id=department_id,
                    hashed_password=hash_password(settings.demo_password),
                )
            )
    database.commit()
