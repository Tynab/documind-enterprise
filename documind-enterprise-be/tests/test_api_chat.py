import pytest

from tests.test_api_documents import upload

pytestmark = pytest.mark.integration


def ask(client, headers, question, **extra):
    return client.post("/api/v1/chat/ask", json={"question": question, **extra}, headers=headers)


def test_answer_cites_only_accessible_documents(client, finance_headers, hr_headers):
    upload(client, finance_headers, title="Quy chế lương", content="Phụ cấp ăn trưa 900.000 đồng")
    upload(
        client,
        hr_headers,
        title="Nội quy nhân sự",
        content="Phụ cấp ăn trưa nhân sự là bí mật của phòng nhân sự",
    )

    finance = ask(client, finance_headers, "Phụ cấp ăn trưa là bao nhiêu?")
    assert finance.status_code == 200, finance.text
    titles = {citation["title"] for citation in finance.json()["citations"]}
    assert titles == {"Quy chế lương"}

    hr = ask(client, hr_headers, "Phụ cấp ăn trưa là bao nhiêu?").json()
    assert {citation["title"] for citation in hr["citations"]} == {"Nội quy nhân sự"}


def test_follow_up_uses_same_session_and_foreign_session_is_404(
    client, finance_headers, hr_headers
):
    first = ask(client, finance_headers, "Câu hỏi đầu tiên").json()
    second = ask(client, finance_headers, "Câu hỏi thứ hai", session_id=first["session_id"])
    assert second.json()["session_id"] == first["session_id"]
    stolen = ask(client, hr_headers, "Đọc trộm", session_id=first["session_id"])
    assert stolen.status_code == 404


def test_no_results_gives_friendly_answer(client, finance_headers):
    response = ask(client, finance_headers, "Không có tài liệu nào")
    assert response.status_code == 200
    assert response.json()["citations"] == []


def test_blank_question_is_rejected(client, finance_headers):
    assert ask(client, finance_headers, "     ").status_code == 422


def test_chat_is_rate_limited_per_user(client, finance_headers):
    codes = [ask(client, finance_headers, f"Câu hỏi số {i}").status_code for i in range(21)]
    assert codes[:20] == [200] * 20
    assert codes[20] == 429


def test_missing_embedding_service_returns_503(client, finance_headers, monkeypatch):
    from app.services import rag
    from app.services.embeddings import EmbeddingsUnavailableError

    def unavailable():
        raise EmbeddingsUnavailableError("no key")

    monkeypatch.setattr(rag, "get_embeddings", unavailable)
    assert ask(client, finance_headers, "Có ai không?").status_code == 503
