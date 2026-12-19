import pytest

from tests.conftest import login

pytestmark = pytest.mark.integration


def _department_id(client, headers, code):
    departments = client.get("/api/v1/departments", headers=headers).json()
    return next(item["id"] for item in departments if item["code"] == code)


def test_non_admin_cannot_list_users(client, finance_headers):
    assert client.get("/api/v1/admin/users", headers=finance_headers).status_code == 403


def test_admin_creates_employee_who_can_log_in(client, admin_headers):
    payload = {
        "email": "New.Staff@documind.vn",
        "full_name": "  Phạm Văn Mới ",
        "password": "a-long-password",
        "role": "employee",
        "department_id": _department_id(client, admin_headers, "HR"),
    }
    created = client.post("/api/v1/admin/users", json=payload, headers=admin_headers)
    assert created.status_code == 201, created.text
    assert created.json()["email"] == "new.staff@documind.vn"
    assert created.json()["full_name"] == "Phạm Văn Mới"

    duplicate = client.post("/api/v1/admin/users", json=payload, headers=admin_headers)
    assert duplicate.status_code == 409
    login(client, "new.staff@documind.vn", "a-long-password")


def test_admin_cannot_demote_or_disable_self(client, admin_headers):
    me = client.get("/api/v1/auth/me", headers=admin_headers).json()
    demote = client.patch(
        f"/api/v1/admin/users/{me['id']}", json={"role": "employee"}, headers=admin_headers
    )
    disable = client.patch(
        f"/api/v1/admin/users/{me['id']}", json={"is_active": False}, headers=admin_headers
    )
    assert demote.status_code == disable.status_code == 422


def test_reset_password(client, admin_headers):
    users = client.get("/api/v1/admin/users?search=legal@", headers=admin_headers).json()
    legal_id = users["items"][0]["id"]
    response = client.post(
        f"/api/v1/admin/users/{legal_id}/reset-password",
        json={"new_password": "brand-new-password"},
        headers=admin_headers,
    )
    assert response.status_code == 204
    login(client, "legal@documind.vn", "brand-new-password")
