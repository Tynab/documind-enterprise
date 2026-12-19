from functools import lru_cache
from typing import Protocol

from app.config import settings


class Embeddings(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class EmbeddingsUnavailableError(RuntimeError):
    pass


@lru_cache
def get_embeddings() -> Embeddings:
    if not settings.openai_api_key:
        raise EmbeddingsUnavailableError("OPENAI_API_KEY chưa được cấu hình.")

    from langchain_openai import OpenAIEmbeddings

    return OpenAIEmbeddings(
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        api_key=settings.openai_api_key,
        timeout=settings.openai_timeout_seconds,
        max_retries=settings.openai_max_retries,
    )


def validate_vector(vector: list[float]) -> list[float]:
    if len(vector) != settings.embedding_dimensions:
        raise ValueError(
            "Số chiều embedding không khớp cấu hình: "
            f"nhận {len(vector)}, cần {settings.embedding_dimensions}."
        )
    return vector
