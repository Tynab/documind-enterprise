import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.config import settings
from app.dependencies import CurrentUser, DatabaseDependency
from app.models import AuditLog, ChatMessage, ChatSession
from app.rate_limit import SlidingWindowLimiter, enforce
from app.schemas import ChatRequest, ChatResponse
from app.services.embeddings import EmbeddingsUnavailableError
from app.services.rag import (
    AnswerUnavailableError,
    answer_question,
    build_citations,
    retrieve_chunks,
)

logger = logging.getLogger("documind.chat")

router = APIRouter(prefix="/chat", tags=["Knowledge assistant"])

# Each question costs an embedding call and usually a chat completion.
chat_limiter = SlidingWindowLimiter(settings.chat_rate_limit_per_minute)


@router.post("/ask", response_model=ChatResponse)
def ask_question(
    payload: ChatRequest,
    database: DatabaseDependency,
    current_user: CurrentUser,
) -> ChatResponse:
    question = payload.question.strip()
    if len(question) < 3:
        raise HTTPException(status_code=422, detail="Câu hỏi quá ngắn.")
    enforce(chat_limiter, str(current_user.id))

    session: ChatSession | None = None
    if payload.session_id:
        session = database.scalar(
            select(ChatSession).where(
                ChatSession.id == payload.session_id,
                ChatSession.user_id == current_user.id,
            )
        )
        if not session:
            raise HTTPException(status_code=404, detail="Không tìm thấy cuộc trò chuyện.")
    else:
        session = ChatSession(
            user_id=current_user.id,
            title=question[:80],
        )
        database.add(session)
        database.flush()

    database.add(
        ChatMessage(
            session_id=session.id,
            role="user",
            content=question,
        )
    )

    try:
        rows = retrieve_chunks(
            database,
            current_user,
            question,
            payload.top_k or settings.rag_top_k,
        )
    except EmbeddingsUnavailableError as exc:
        database.rollback()
        raise HTTPException(
            status_code=503,
            detail="Trợ lý chưa được cấu hình (thiếu OPENAI_API_KEY).",
        ) from exc
    except Exception as exc:
        database.rollback()
        logger.exception("Retrieval failed")
        raise HTTPException(
            status_code=503, detail="Không thể tìm kiếm tài liệu lúc này."
        ) from exc
    citations = build_citations(rows)
    try:
        answer = answer_question(question, rows)
    except AnswerUnavailableError as exc:
        database.rollback()
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    database.add(
        ChatMessage(
            session_id=session.id,
            role="assistant",
            content=answer,
            citations=[citation.model_dump(mode="json") for citation in citations],
        )
    )
    database.add(
        AuditLog(
            user_id=current_user.id,
            action="knowledge.ask",
            resource_type="chat_session",
            resource_id=session.id,
            details={"citation_count": len(citations)},
        )
    )
    database.commit()
    return ChatResponse(session_id=session.id, answer=answer, citations=citations)
