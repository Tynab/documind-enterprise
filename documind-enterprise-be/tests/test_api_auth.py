import pytest

from tests.conftest import login

pytestmark = pytest.mark.integration


def test_health_reports_database(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_login_and_me(client):
    headers = login(client, "finance@documind.vn")
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["department"]["code"] == "FINANCE"


def test_login_is_case_insensitive_on_email(client):
    login(client, "Finance@DocuMind.vn")


def test_wrong_password_and_unknown_email_get_same_answer(client):
    wrong = client.post(
        "/api/v1/auth/login", json={"email": "finance@documind.vn", "password": "wrong-pass"}
    )
    unknown = client.post(
        "/api/v1/auth/login", json={"email": "nobody@documind.vn", "password": "wrong-pass"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_is_rate_limited(client):
    payload = {"email": "finance@documind.vn", "password": "wrong-pass"}
    codes = [client.post("/api/v1/auth/login", json=payload).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10
    assert codes[-1] == 429


def test_missing_or_bad_token_is_rejected(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    bad = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401


def test_disabled_account_loses_access_immediately(client, admin_headers):
    headers = login(client, "hr@documind.vn")
    users = client.get("/api/v1/admin/users?search=hr@", headers=admin_headers).json()
    hr_id = users["items"][0]["id"]
    response = client.patch(
        f"/api/v1/admin/users/{hr_id}", json={"is_active": False}, headers=admin_headers
    )
    assert response.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
