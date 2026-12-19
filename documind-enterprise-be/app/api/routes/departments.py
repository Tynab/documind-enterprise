import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.dependencies import AdminUser, CurrentUser, DatabaseDependency
from app.models import AuditLog, Department
from app.schemas import DepartmentCreate, DepartmentRead, DepartmentUpdate

router = APIRouter(prefix="/departments", tags=["Departments"])


@router.get("", response_model=list[DepartmentRead])
def list_departments(
    database: DatabaseDependency,
    _: CurrentUser,
) -> list[Department]:
    return list(database.scalars(select(Department).order_by(Department.name)).all())


@router.post("", response_model=DepartmentRead, status_code=201)
def create_department(
    payload: DepartmentCreate,
    database: DatabaseDependency,
    admin: AdminUser,
) -> Department:
    department = Department(
        id=uuid.uuid4(),
        code=payload.code,
        name=payload.name.strip(),
        description=(payload.description or "").strip() or None,
        color=payload.color,
    )
    database.add(department)
    database.add(
        AuditLog(
            user_id=admin.id,
            action="department.create",
            resource_type="department",
            resource_id=department.id,
            details={"code": department.code, "name": department.name},
        )
    )
    try:
        database.commit()
    except IntegrityError as exc:
        database.rollback()
        raise HTTPException(status_code=409, detail="Mã phòng ban đã tồn tại.") from exc
    return department


@router.patch("/{department_id}", response_model=DepartmentRead)
def update_department(
    department_id: uuid.UUID,
    payload: DepartmentUpdate,
    database: DatabaseDependency,
    admin: AdminUser,
) -> Department:
    department = database.get(Department, department_id)
    if not department:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng ban.")
    if payload.name is not None:
        department.name = payload.name.strip()
    if "description" in payload.model_fields_set:
        department.description = (payload.description or "").strip() or None
    if payload.color is not None:
        department.color = payload.color
    database.add(
        AuditLog(
            user_id=admin.id,
            action="department.update",
            resource_type="department",
            resource_id=department.id,
            details=payload.model_dump(exclude_unset=True),
        )
    )
    database.commit()
    return department
