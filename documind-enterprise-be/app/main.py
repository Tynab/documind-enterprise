import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.router import api_router
from app.body_limit import BodySizeLimitMiddleware
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.schemas import HealthResponse
from app.seed import ensure_bootstrap_admin, recover_interrupted_documents, seed_database

logger = logging.getLogger("documind")

APP_VERSION = "0.2.0"

# Safe to run on every start: all statements are idempotent. HNSW indexes can be
# built on an empty table, unlike IVFFlat.
STARTUP_INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding_hnsw "
    "ON document_chunks USING hnsw (embedding vector_cosine_ops)",
    "CREATE INDEX IF NOT EXISTS ix_documents_department_status "
    "ON documents (department_id, status)",
)


def init_database() -> None:
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        Base.metadata.create_all(bind=connection)
        for statement in STARTUP_INDEXES:
            connection.execute(text(statement))

    with SessionLocal() as database:
        recovered = recover_interrupted_documents(database)
        if recovered:
            logger.warning("Marked %s interrupted document(s) as failed.", recovered)
        if settings.seed_demo_data:
            seed_database(database)
        ensure_bootstrap_admin(database)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_database()
    yield


app = FastAPI(
    title=settings.app_name,
    version=APP_VERSION,
    description=(
        "API quản lý công văn và hỏi đáp trên kho tài liệu có phân quyền phòng ban."
    ),
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
# Multipart overhead is small; allow 1 MB on top of the file limit.
app.add_middleware(
    BodySizeLimitMiddleware,
    max_body_bytes=(settings.max_upload_size_mb + 1) * 1024 * 1024,
    default_max_bytes=1024 * 1024,
)

app.include_router(api_router, prefix=settings.api_prefix)


@app.get("/api/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse | JSONResponse:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Health check: database unreachable")
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "service": settings.app_name, "version": APP_VERSION},
        )
    return HealthResponse(status="healthy", service=settings.app_name, version=APP_VERSION)
