import logging
from contextlib import asynccontextmanager
from pathlib import Path

from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text

from alembic import command
from app.api.router import api_router
from app.body_limit import BodySizeLimitMiddleware
from app.config import settings
from app.database import SessionLocal, engine
from app.schemas import HealthResponse
from app.seed import ensure_bootstrap_admin, recover_interrupted_documents, seed_database
from app.validation_messages import validation_error_response

logger = logging.getLogger("documind")

APP_VERSION = "0.2.0"

ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def run_migrations() -> None:
    """Bring the schema to the latest Alembic revision.

    Databases created before Alembic was added (tables exist, no version table)
    are stamped at the baseline first, so their data is kept.
    """
    config = AlembicConfig(str(ALEMBIC_INI))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        tables = set(inspect(connection).get_table_names())
        if "users" in tables and "alembic_version" not in tables:
            command.stamp(config, "0001")
        command.upgrade(config, "head")


def check_embedding_dimensions() -> None:
    with engine.connect() as connection:
        stored = connection.scalar(
            text(
                "SELECT atttypmod FROM pg_attribute "
                "WHERE attrelid = 'document_chunks'::regclass AND attname = 'embedding'"
            )
        )
    if stored and stored > 0 and stored != settings.embedding_dimensions:
        raise RuntimeError(
            f"EMBEDDING_DIMENSIONS={settings.embedding_dimensions} nhưng cột embedding "
            f"trong database có {stored} chiều. Giữ nguyên số chiều hoặc lập chỉ mục lại "
            "trên một database mới."
        )


def init_database() -> None:
    run_migrations()
    check_embedding_dimensions()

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

app.add_exception_handler(RequestValidationError, validation_error_response)

# Multipart overhead is small; allow 1 MB on top of the file limit.
app.add_middleware(
    BodySizeLimitMiddleware,
    max_body_bytes=(settings.max_upload_size_mb + 1) * 1024 * 1024,
    default_max_bytes=1024 * 1024,
)
# Added last so it is the outermost layer: early 401/413 answers keep CORS headers
# and the browser can show their message.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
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
