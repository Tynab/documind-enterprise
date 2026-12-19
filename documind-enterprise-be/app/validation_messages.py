from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

FIELD_LABELS = {
    "email": "Email",
    "password": "Mật khẩu",
    "new_password": "Mật khẩu mới",
    "full_name": "Họ tên",
    "question": "Câu hỏi",
    "role": "Vai trò",
    "department_id": "Phòng ban",
    "title": "Tiêu đề",
    "file": "Tệp",
    "name": "Tên",
    "code": "Mã",
    "color": "Màu",
}


def _message(error: dict) -> str:
    kind = error.get("type", "")
    context = error.get("ctx") or {}
    if kind == "string_too_short":
        return f"phải có ít nhất {context.get('min_length')} ký tự"
    if kind == "string_too_long":
        return f"không được dài quá {context.get('max_length')} ký tự"
    if kind == "missing":
        return "không được để trống"
    if kind in {"value_error", "assertion_error"}:
        message = str(error.get("msg", ""))
        return message.removeprefix("Value error, ").removeprefix("Assertion failed, ")
    if kind.startswith("uuid"):
        return "không hợp lệ"
    if kind in {"literal_error", "enum"}:
        return "không nằm trong các giá trị cho phép"
    if kind.startswith(("int_", "greater_than", "less_than")):
        return "không phải số hợp lệ"
    if kind.startswith("date"):
        return "không phải ngày hợp lệ"
    if kind == "json_invalid":
        return "dữ liệu JSON không hợp lệ"
    return "không hợp lệ"


def translate_errors(errors: list[dict]) -> list[dict]:
    """FastAPI's validation messages are English; the UI is Vietnamese."""
    translated = []
    for error in errors:
        location = list(error.get("loc", ()))
        field = location[-1] if location else None
        label = FIELD_LABELS.get(str(field), str(field)) if field not in (None, "body") else ""
        message = _message(error)
        if error.get("type") == "value_error" and "email" in str(field):
            message = "không đúng định dạng email"
        translated.append(
            {
                "loc": location,
                "type": error.get("type"),
                "msg": f"{label} {message}".strip() if label else message[:1].upper() + message[1:],
            }
        )
    return translated


async def validation_error_response(_, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": translate_errors(exc.errors())})
