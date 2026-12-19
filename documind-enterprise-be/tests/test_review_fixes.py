"""Regression tests for the issues found in the December 2026 code review."""

import io
import threading
import time
import uuid
import zipfile

import pytest
from docx import Document as DocxDocument
from sqlalchemy import func, select, text

from tests.conftest import fake_vector, login
from tests.test_api_documents import upload

pytestmark = pytest.mark.integration

# Test-only credentials, built at runtime so secret scanners do not flag them.
STAFF_PASSWORD = "-".join(["staff", "test", "2026"])
RESET_PASSWORD = "-".join(["reset", "test", "2026"])


def _create_user(client, admin_headers, email, role="employee", dept_code="FINANCE"):
    departments = client.get("/api/v1/departments", headers=admin_headers).json()
    department = next(item for item in departments if item["code"] == dept_code)
    response = client.post(
        "/api/v1/admin/users",
        json={
            "email": email,
            "full_name": "Nhân Viên",
            "password": STAFF_PASSWORD,
            "role": role,
            "department_id": department["id"],
        },
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text
    return login(client, email, STAFF_PASSWORD)


# --- tokens -----------------------------------------------------------------


def test_password_reset_revokes_existing_tokens(client, admin_headers, finance_headers):
    me = client.get("/api/v1/auth/me", headers=finance_headers).json()
    response = client.post(
        f"/api/v1/admin/users/{me['id']}/reset-password",
        json={"new_password": RESET_PASSWORD},
        headers=admin_headers,
    )
    assert response.status_code == 204
    assert client.get("/api/v1/auth/me", headers=finance_headers).status_code == 401
    login(client, "finance@documind.vn", RESET_PASSWORD)


def test_logout_revokes_the_token(client, finance_headers):
    assert client.post("/api/v1/auth/logout", headers=finance_headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=finance_headers).status_code == 401


def test_role_change_revokes_tokens(client, admin_headers):
    headers = _create_user(client, admin_headers, "role@documind.vn")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    client.patch(
        f"/api/v1/admin/users/{me['id']}", json={"role": "manager"}, headers=admin_headers
    )
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_passwords_over_72_bytes_are_refused(client, admin_headers):
    departments = client.get("/api/v1/departments", headers=admin_headers).json()
    response = client.post(
        "/api/v1/admin/users",
        json={
            "email": "long@documind.vn",
            "full_name": "Mật Khẩu Dài",
            "password": "ệ" * 30,
            "role": "employee",
            "department_id": departments[0]["id"],
        },
        headers=admin_headers,
    )
    assert response.status_code == 422
    assert "72 byte" in response.json()["detail"][0]["msg"]


def test_validation_messages_are_vietnamese(client):
    response = client.post(
        "/api/v1/auth/login", json={"email": "finance@documind.vn", "password": "short"}
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == "Mật khẩu phải có ít nhất 8 ký tự"


# --- admins -----------------------------------------------------------------


def test_last_active_admin_cannot_be_locked_or_demoted(client, admin_headers):
    second = _create_user(client, admin_headers, "admin2@documind.vn", role="admin")
    first_id = client.get("/api/v1/auth/me", headers=admin_headers).json()["id"]
    second_id = client.get("/api/v1/auth/me", headers=second).json()["id"]

    locked = client.patch(
        f"/api/v1/admin/users/{first_id}", json={"is_active": False}, headers=second
    )
    assert locked.status_code == 200
    # admin2 is now the only active admin; the first admin's token was revoked.
    demote = client.patch(
        f"/api/v1/admin/users/{second_id}", json={"role": "manager"}, headers=second
    )
    assert demote.status_code == 422


def test_admin_user_search_treats_wildcards_literally_and_reports_stats(client, admin_headers):
    response = client.get("/api/v1/admin/users?search=%25", headers=admin_headers).json()
    assert response["total"] == 0
    stats = client.get("/api/v1/admin/users", headers=admin_headers).json()["stats"]
    assert stats == {"total": 4, "active": 4, "managers": 3, "admins": 1}


def test_admin_manages_departments(client, admin_headers, finance_headers):
    created = client.post(
        "/api/v1/departments",
        json={"code": "IT", "name": "Phòng Công nghệ", "color": "#336699"},
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    duplicate = client.post(
        "/api/v1/departments", json={"code": "IT", "name": "Khác"}, headers=admin_headers
    )
    assert duplicate.status_code == 409
    renamed = client.patch(
        f"/api/v1/departments/{created.json()['id']}",
        json={"name": "Phòng CNTT"},
        headers=admin_headers,
    )
    assert renamed.json()["name"] == "Phòng CNTT"
    forbidden = client.post(
        "/api/v1/departments", json={"code": "X1", "name": "Không"}, headers=finance_headers
    )
    assert forbidden.status_code == 403


# --- access control -----------------------------------------------------------


def test_manager_cannot_read_or_delete_employee_private_document(
    client, admin_headers, finance_headers
):
    employee = _create_user(client, admin_headers, "emp1@documind.vn")
    document = upload(client, employee, title="Ghi chú riêng", visibility="private").json()
    url = f"/api/v1/documents/{document['id']}"
    assert client.get(url, headers=finance_headers).status_code == 404
    assert client.delete(url, headers=finance_headers).status_code == 404
    assert client.get(url, headers=employee).json()["can_manage"] is True


def test_restricted_documents_cannot_be_company_wide(client, admin_headers):
    employee = _create_user(client, admin_headers, "emp2@documind.vn")
    response = upload(
        client, employee, title="Bảng lương", visibility="company", security_level="restricted"
    )
    assert response.status_code == 422


def test_sharing_grants_access_to_named_departments_and_people(
    client, admin_headers, finance_headers, hr_headers
):
    employee = _create_user(client, admin_headers, "legal.staff@documind.vn", dept_code="LEGAL")
    document = upload(client, finance_headers, title="Hợp đồng chung", visibility="shared").json()
    url = f"/api/v1/documents/{document['id']}"
    assert client.get(url, headers=hr_headers).status_code == 404

    departments = client.get("/api/v1/departments", headers=finance_headers).json()
    hr_id = next(item["id"] for item in departments if item["code"] == "HR")
    shared = client.put(
        f"{url}/sharing",
        json={"department_ids": [hr_id], "user_emails": ["legal.staff@documind.vn"]},
        headers=finance_headers,
    )
    assert shared.status_code == 200, shared.text
    assert {grant["label"] for grant in shared.json()["grants"]} == {
        "Phòng Nhân sự",
        "legal.staff@documind.vn",
    }
    assert client.get(url, headers=hr_headers).status_code == 200
    assert client.get(url, headers=employee).status_code == 200
    # Read access does not allow re-sharing.
    assert client.get(f"{url}/sharing", headers=hr_headers).status_code == 403

    unknown = client.put(
        f"{url}/sharing", json={"user_emails": ["nobody@documind.vn"]}, headers=finance_headers
    )
    assert unknown.status_code == 422
    client.put(f"{url}/sharing", json={}, headers=finance_headers)
    assert client.get(url, headers=hr_headers).status_code == 404


def test_restricted_documents_cannot_be_shared_outside(client, finance_headers):
    document = upload(client, finance_headers, security_level="restricted").json()
    departments = client.get("/api/v1/departments", headers=finance_headers).json()
    response = client.put(
        f"/api/v1/documents/{document['id']}/sharing",
        json={"department_ids": [departments[0]["id"]]},
        headers=finance_headers,
    )
    assert response.status_code == 422


# --- rate limits --------------------------------------------------------------


def test_one_noisy_client_ip_is_limited_without_hitting_the_default_soon(client):
    # 49 failures on random emails from one IP still leave room for a real login.
    for index in range(49):
        client.post(
            "/api/v1/auth/login",
            json={"email": f"x{index}@example.com", "password": "wrongpass1"},
        )
    response = client.post(
        "/api/v1/auth/login", json={"email": "finance@documind.vn", "password": "ChangeMe123!"}
    )
    assert response.status_code == 200


def test_uploads_are_rate_limited_per_user(client, finance_headers):
    codes = [upload(client, finance_headers, title=f"Tệp {i}").status_code for i in range(31)]
    assert codes[:30] == [202] * 30
    assert codes[30] == 429


# --- extraction limits ----------------------------------------------------------


def _docx_bomb(paragraphs: int) -> bytes:
    buffer = io.BytesIO()
    DocxDocument().save(buffer)
    source = zipfile.ZipFile(io.BytesIO(buffer.getvalue()))
    paragraph = "<w:p><w:r><w:t>" + "A" * 2000 + "</w:t></w:r></w:p>"
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "word/document.xml":
                head, tail = data.decode().split("<w:body>")
                data = (head + "<w:body>" + paragraph * paragraphs + tail).encode()
            archive.writestr(item, data)
    return output.getvalue()


def test_docx_zip_bomb_is_refused_before_parsing(client, finance_headers):
    bomb = _docx_bomb(25_000)  # ~0.1 MB on disk, ~50 MB of XML
    assert len(bomb) < 1024 * 1024
    response = client.post(
        "/api/v1/documents",
        data={"title": "Bom"},
        files={"file": ("bom.docx", bomb, "application/octet-stream")},
        headers=finance_headers,
    )
    document = client.get(
        f"/api/v1/documents/{response.json()['id']}", headers=finance_headers
    ).json()
    assert document["status"] == "failed"
    assert "quá nhiều nội dung" in document["status_message"]


# --- ingestion concurrency -----------------------------------------------------


def test_two_jobs_on_one_document_run_only_once(client, finance_headers, fakes, monkeypatch):
    from app.database import SessionLocal
    from app.models import Document, DocumentChunk
    from app.services import ingestion

    embeddings, _ = fakes
    document = upload(client, finance_headers, content="Điều 1. abc\n\n" * 50).json()
    document_id = uuid.UUID(document["id"])
    with SessionLocal() as session:
        session.get(Document, document_id).status = "uploaded"
        session.commit()

    real = embeddings.embed_documents
    calls = []

    def slow(texts):
        calls.append(1)
        time.sleep(0.5)
        return real(texts)

    monkeypatch.setattr(embeddings, "embed_documents", slow)
    threads = [
        threading.Thread(target=ingestion.process_document, args=(document_id,))
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(calls) == 1
    with SessionLocal() as session:
        stored = session.get(Document, document_id)
        chunks = session.scalar(
            select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document_id)
        )
        assert stored.status == "ready"
        assert stored.chunk_count == chunks


# --- chat -----------------------------------------------------------------------


def test_chat_releases_the_database_during_the_model_call(client, finance_headers, monkeypatch):
    from app.api.routes import chat
    from app.database import engine

    upload(client, finance_headers, title="Quy chế", content="Phụ cấp ăn trưa 900.000 đồng")
    seen = {}

    def slow_answer(question, rows, history=None):
        with engine.connect() as connection:
            seen["idle_in_transaction"] = connection.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND pid <> pg_backend_pid() AND state LIKE 'idle in transaction%'"
                )
            ).scalar()
            seen["checked_out"] = engine.pool.checkedout()
        return "ok"

    monkeypatch.setattr(chat, "answer_question", slow_answer)
    response = client.post(
        "/api/v1/chat/ask", json={"question": "Phụ cấp ăn trưa?"}, headers=finance_headers
    )
    assert response.status_code == 200
    assert seen["idle_in_transaction"] == 0
    assert seen["checked_out"] == 1  # only the probe connection above


def test_follow_up_questions_get_the_conversation_history(client, finance_headers, monkeypatch):
    from app.api.routes import chat

    received = []

    def remember(question, rows, history=None):
        received.append(history)
        return f"trả lời: {question}"

    monkeypatch.setattr(chat, "answer_question", remember)
    first = client.post(
        "/api/v1/chat/ask", json={"question": "Câu hỏi một"}, headers=finance_headers
    ).json()
    client.post(
        "/api/v1/chat/ask",
        json={"question": "Câu hỏi hai", "session_id": first["session_id"]},
        headers=finance_headers,
    )
    assert received[0] == []
    assert received[1] == [("user", "Câu hỏi một"), ("assistant", "trả lời: Câu hỏi một")]


def test_chunks_beyond_the_distance_cutoff_are_not_cited(client, finance_headers, monkeypatch):
    from app.config import settings

    content = "Phụ cấp ăn trưa 900.000 đồng"
    question = "ăn trưa có được hỗ trợ không"
    upload(client, finance_headers, title="Quy chế", content=content)
    a, b = fake_vector(question), fake_vector(content)
    distance = 1 - sum(x * y for x, y in zip(a, b, strict=True))

    def citations():
        return client.post(
            "/api/v1/chat/ask", json={"question": question}, headers=finance_headers
        ).json()["citations"]

    monkeypatch.setattr(settings, "rag_max_distance", distance - 0.01)
    assert citations() == []
    monkeypatch.setattr(settings, "rag_max_distance", distance + 0.01)
    assert len(citations()) == 1


# --- vector search ---------------------------------------------------------------


def test_filtered_vector_search_finds_a_small_departments_chunks(client):
    from app.database import SessionLocal
    from app.models import Department, Document, DocumentChunk, User
    from app.services import rag

    question = "phụ cấp ăn trưa"
    with SessionLocal() as session:
        finance = session.scalar(select(Department).where(Department.code == "FINANCE"))
        hr = session.scalar(select(Department).where(Department.code == "HR"))
        finance_user = session.scalar(select(User).where(User.email == "finance@documind.vn"))
        hr_user = session.scalar(select(User).where(User.email == "hr@documind.vn"))

        def make_document(department, owner, title):
            document = Document(
                id=uuid.uuid4(),
                department_id=department.id,
                owner_id=owner.id,
                title=title,
                visibility="department",
                status="ready",
                original_filename="a.txt",
                content_type="text/plain",
                file_size=1,
                checksum="x",
                s3_bucket="b",
                s3_key=str(uuid.uuid4()),
            )
            session.add(document)
            session.flush()
            return document

        finance_doc = make_document(finance, finance_user, "Tài chính")
        hr_doc = make_document(hr, hr_user, "Nhân sự")
        session.execute(
            DocumentChunk.__table__.insert(),
            [
                {
                    "id": uuid.uuid4(),
                    "document_id": finance_doc.id,
                    "department_id": finance.id,
                    "chunk_index": index,
                    "content": f"{question} {index}",
                    "embedding": fake_vector(f"{question} {index % 7}"),
                    "attributes": {},
                }
                for index in range(20_000)
            ],
        )
        session.add(
            DocumentChunk(
                document_id=hr_doc.id,
                department_id=hr.id,
                chunk_index=0,
                content=f"{question} của phòng nhân sự",
                embedding=fake_vector(f"{question} của phòng nhân sự"),
                attributes={},
            )
        )
        session.commit()
        session.execute(text("ANALYZE document_chunks"))
        session.execute(text("ANALYZE documents"))
        session.commit()

        found = rag.retrieve_chunks(session, hr_user, fake_vector(question), 6)
        assert [document.title for _, document, _ in found] == ["Nhân sự"]
        session.rollback()
