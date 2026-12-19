import pytest

pytestmark = pytest.mark.integration

POLICY = (
    "Quy chế lương thưởng năm 2026.\n\nĐiều 1. Thưởng tháng 13 được chi trả vào tháng 1.\n\n"
    "Điều 2. Phụ cấp ăn trưa là 900.000 đồng mỗi tháng."
)


def upload(client, headers, *, title="Quy chế lương", content=POLICY, filename="quy-che.txt",
           **fields):
    data = {"title": title, "document_type": "policy", **fields}
    return client.post(
        "/api/v1/documents",
        data=data,
        files={"file": (filename, content.encode(), "text/plain")},
        headers=headers,
    )


def test_upload_indexes_document(client, finance_headers, fakes):
    _, storage = fakes
    response = upload(client, finance_headers)
    assert response.status_code == 202, response.text
    document_id = response.json()["id"]
    assert response.json()["content_type"].startswith("text/plain")
    assert len(storage.objects) == 1

    detail = client.get(f"/api/v1/documents/{document_id}", headers=finance_headers).json()
    assert detail["status"] == "ready"
    assert detail["chunk_count"] >= 1


def test_upload_rejects_unsupported_and_invalid_fields(client, finance_headers):
    assert upload(client, finance_headers, filename="virus.exe").status_code == 415
    assert upload(client, finance_headers, title="   ").status_code == 422
    assert upload(client, finance_headers, content="").status_code == 422
    assert upload(client, finance_headers, document_type="secret").status_code == 422
    assert upload(client, finance_headers, security_level="top").status_code == 422
    assert upload(client, finance_headers, visibility="world").status_code == 422
    assert upload(client, finance_headers, document_number="x" * 151).status_code == 422
    assert (
        upload(client, finance_headers, issued_at="2026-05-02", due_at="2026-05-01").status_code
        == 422
    )


def test_anonymous_upload_is_refused_before_reading_the_body(client):
    big = "a" * (3 * 1024 * 1024)
    response = client.post(
        "/api/v1/documents",
        data={"title": "Lớn"},
        files={"file": ("big.txt", big.encode(), "text/plain")},
    )
    assert response.status_code == 401


def test_upload_size_limit_is_enforced_before_token_check(client):
    big = "a" * (3 * 1024 * 1024)
    response = client.post(
        "/api/v1/documents",
        data={"title": "Lớn"},
        files={"file": ("big.txt", big.encode(), "text/plain")},
        headers={"Authorization": "Bearer not-checked-yet"},
    )
    assert response.status_code == 413


def test_upload_over_file_limit_is_rejected(client, finance_headers):
    # Under the request cap (limit + 1 MB) but over the 1 MB file limit.
    response = upload(client, finance_headers, content="a" * (1024 * 1024 + 10))
    assert response.status_code == 413


def test_manager_cannot_upload_to_other_department(client, finance_headers, hr_headers):
    hr_department = client.get("/api/v1/auth/me", headers=hr_headers).json()["department"]["id"]
    response = upload(client, finance_headers, department_id=hr_department)
    assert response.status_code == 403


def test_department_documents_are_isolated(client, finance_headers, hr_headers, admin_headers):
    document_id = upload(client, finance_headers).json()["id"]

    assert client.get(f"/api/v1/documents/{document_id}", headers=hr_headers).status_code == 404
    hr_list = client.get("/api/v1/documents", headers=hr_headers).json()
    assert hr_list["total"] == 0
    admin_list = client.get("/api/v1/documents", headers=admin_headers).json()
    assert admin_list["total"] == 1
    download = client.get(f"/api/v1/documents/{document_id}/download", headers=hr_headers)
    assert download.status_code == 404


def test_company_documents_are_visible_to_everyone(client, finance_headers, hr_headers):
    document_id = upload(client, finance_headers, visibility="company").json()["id"]
    assert client.get(f"/api/v1/documents/{document_id}", headers=hr_headers).status_code == 200
    # Reading is not managing.
    delete = client.delete(f"/api/v1/documents/{document_id}", headers=hr_headers)
    assert delete.status_code == 403


def test_search_treats_wildcards_literally(client, finance_headers):
    upload(client, finance_headers, title="Báo cáo 100% hoàn thành")
    upload(client, finance_headers, title="Báo cáo khác")
    found = client.get("/api/v1/documents?search=100%25", headers=finance_headers).json()
    assert [item["title"] for item in found["items"]] == ["Báo cáo 100% hoàn thành"]
    everything = client.get("/api/v1/documents?search=%25", headers=finance_headers).json()
    assert everything["total"] == 1
    bad = client.get("/api/v1/documents?status=bogus", headers=finance_headers)
    assert bad.status_code == 422


def test_delete_removes_record_chunks_and_file(client, finance_headers, fakes):
    _, storage = fakes
    document_id = upload(client, finance_headers).json()["id"]
    url = f"/api/v1/documents/{document_id}"
    assert client.delete(url, headers=finance_headers).status_code == 204
    assert storage.objects == {}
    assert client.get(url, headers=finance_headers).status_code == 404


def test_reprocess_and_busy_guard(client, finance_headers):
    from app.database import SessionLocal
    from app.models import Document

    document_id = upload(client, finance_headers).json()["id"]
    response = client.post(f"/api/v1/documents/{document_id}/reprocess", headers=finance_headers)
    assert response.status_code == 202
    detail = client.get(f"/api/v1/documents/{document_id}", headers=finance_headers).json()
    assert detail["status"] == "ready"

    with SessionLocal() as session:
        session.get(Document, document_id).status = "processing"
        session.commit()
    busy = client.post(f"/api/v1/documents/{document_id}/reprocess", headers=finance_headers)
    assert busy.status_code == 409


def test_ingestion_failure_message_hides_internal_details(client, finance_headers, fakes):
    embeddings, _ = fakes

    def explode(_texts):
        raise RuntimeError("psycopg secret-host:5432 password=hunter2")

    embeddings.embed_documents = explode
    document_id = upload(client, finance_headers).json()["id"]
    detail = client.get(f"/api/v1/documents/{document_id}", headers=finance_headers).json()
    assert detail["status"] == "failed"
    assert "hunter2" not in detail["status_message"]


def test_document_without_text_is_marked(client, finance_headers):
    document_id = upload(client, finance_headers, content="   \n  ").json()["id"]
    detail = client.get(f"/api/v1/documents/{document_id}", headers=finance_headers).json()
    assert detail["status"] == "no_text"


def _set_status(document_id, status, minutes_ago=0):
    from sqlalchemy import text

    from app.database import engine

    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE documents SET status = :status, "
                "updated_at = now() - make_interval(mins => :minutes) WHERE id = :id"
            ),
            {"status": status, "minutes": minutes_ago, "id": document_id},
        )


def test_interrupted_documents_are_recovered_on_startup(client, finance_headers):
    from app.main import init_database

    stale_id = upload(client, finance_headers).json()["id"]
    live_id = upload(client, finance_headers, title="Đang chạy").json()["id"]
    _set_status(stale_id, "processing", minutes_ago=120)
    # Recent work may belong to another API instance that is still running it.
    _set_status(live_id, "processing", minutes_ago=1)
    init_database()
    get = lambda doc_id: client.get(  # noqa: E731
        f"/api/v1/documents/{doc_id}", headers=finance_headers
    ).json()["status"]
    assert get(stale_id) == "failed"
    assert get(live_id) == "processing"


def test_stale_processing_document_can_be_reprocessed(client, finance_headers):
    document_id = upload(client, finance_headers).json()["id"]
    _set_status(document_id, "processing", minutes_ago=120)
    response = client.post(f"/api/v1/documents/{document_id}/reprocess", headers=finance_headers)
    assert response.status_code == 202


def test_second_ingestion_job_does_not_run(client, finance_headers, fakes):
    from app.services.ingestion import process_document

    embeddings, _ = fakes
    document_id = upload(client, finance_headers).json()["id"]
    calls = embeddings.document_calls
    process_document(document_id)  # already ready: nothing to claim
    assert embeddings.document_calls == calls


def test_dashboard_counts_only_accessible_documents(client, finance_headers, hr_headers):
    upload(client, finance_headers)
    finance = client.get("/api/v1/dashboard/summary", headers=finance_headers).json()
    hr = client.get("/api/v1/dashboard/summary", headers=hr_headers).json()
    assert finance["total_documents"] == 1
    assert finance["ready_documents"] == 1
    assert hr["total_documents"] == 0
