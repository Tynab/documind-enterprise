import hashlib
import math
import os
import re

import pytest

# Settings are read at import time, so configure the environment first.
os.environ["ENVIRONMENT"] = "test"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["OPENAI_API_KEY"] = ""
os.environ["EMBEDDING_DIMENSIONS"] = "16"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-hs256"
os.environ["S3_BUCKET"] = "test-bucket"
os.environ["MAX_UPLOAD_SIZE_MB"] = "1"
os.environ["CHUNK_SIZE"] = "200"
os.environ["CHUNK_OVERLAP"] = "20"
for key, default in {
    "HOST": "localhost",
    "PORT": "5432",
    "NAME": "documind_test",
    "USER": "documind",
    "PASSWORD": "documind",
}.items():
    os.environ[f"DATABASE_{key}"] = os.environ.get(f"TEST_DATABASE_{key}", default)

from sqlalchemy import text  # noqa: E402

from app.config import settings  # noqa: E402

DIMENSIONS = settings.embedding_dimensions


def fake_vector(text_value: str) -> list[float]:
    """Deterministic bag-of-words embedding: texts sharing words are close."""
    vector = [0.0] * DIMENSIONS
    for word in re.findall(r"\w+", text_value.lower()):
        digest = hashlib.sha256(word.encode()).digest()
        vector[digest[0] % DIMENSIONS] += 1.0
    norm = math.sqrt(sum(value * value for value in vector))
    if not norm:
        return [1.0 / math.sqrt(DIMENSIONS)] * DIMENSIONS
    return [value / norm for value in vector]


class FakeEmbeddings:
    def __init__(self) -> None:
        self.document_calls = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_calls += 1
        return [fake_vector(item) for item in texts]

    def embed_query(self, text_value: str) -> list[float]:
        return fake_vector(text_value)


class FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def upload_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = data

    def download_bytes(self, key: str) -> bytes:
        return self.objects[key]

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def create_download_url(self, key: str, filename: str) -> str:
        return f"https://storage.test/{key}"


def _database_available() -> bool:
    from app.database import engine

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def database_ready():
    if not _database_available():
        if os.environ.get("REQUIRE_DATABASE") == "1":
            pytest.fail("PostgreSQL with pgvector is required but unreachable.")
        pytest.skip("PostgreSQL with pgvector is not reachable (set TEST_DATABASE_*).")

    from app.database import engine
    from app.main import init_database

    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    init_database()
    return engine


@pytest.fixture
def fakes(monkeypatch):
    from app.services import ingestion, rag

    embeddings = FakeEmbeddings()
    storage = FakeStorage()
    monkeypatch.setattr(ingestion, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(rag, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(ingestion, "get_storage", lambda: storage)
    from app.api.routes import documents

    monkeypatch.setattr(documents, "get_storage", lambda: storage)
    return embeddings, storage


@pytest.fixture
def client(database_ready, fakes):
    from fastapi.testclient import TestClient

    from app.api.routes import auth, chat, documents
    from app.database import Base, engine
    from app.main import app
    from app.seed import seed_database

    tables = ", ".join(table.name for table in reversed(Base.metadata.sorted_tables))
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    from app.database import SessionLocal

    with SessionLocal() as session:
        seed_database(session)
    for limiter in (
        auth.login_limiter,
        auth.login_ip_limiter,
        chat.chat_limiter,
        documents.upload_limiter,
    ):
        limiter.reset()

    with TestClient(app) as test_client:
        yield test_client


def login(client, email: str, password: str = "ChangeMe123!") -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def admin_headers(client):
    return login(client, "admin@documind.vn")


@pytest.fixture
def finance_headers(client):
    return login(client, "finance@documind.vn")


@pytest.fixture
def hr_headers(client):
    return login(client, "hr@documind.vn")
