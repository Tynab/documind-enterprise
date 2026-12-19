import logging
from datetime import UTC, datetime, timedelta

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
    embed_question,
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
    user_id = current_user.id

    history: list[tuple[str, str]] = []
    if payload.session_id:
        owned = database.scalar(
            select(ChatSession.id).where(
                ChatSession.id == payload.session_id,
                ChatSession.user_id == user_id,
            )
        )
        if not owned:
            raise HTTPException(status_code=404, detail="Không tìm thấy cuộc trò chuyện.")
        if settings.rag_history_messages:
            recent = database.execute(
                select(ChatMessage.role, ChatMessage.content)
                .where(ChatMessage.session_id == payload.session_id)
                .order_by(ChatMessage.created_at.desc())
                .limit(settings.rag_history_messages)
            ).all()
            history = [(role, content) for role, content in reversed(recent)]

    # The embedding and chat calls can take a minute; never hold a pooled
    # connection (or an open transaction) while waiting for them.
    database.rollback()
    try:
        query_vector = embed_question(question)
    except EmbeddingsUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail="Trợ lý chưa được cấu hình (thiếu OPENAI_API_KEY).",
        ) from exc
    except Exception as exc:
        logger.exception("Question embedding failed")
        raise HTTPException(
            status_code=503, detail="Không thể tìm kiếm tài liệu lúc này."
        ) from exc

    rows = retrieve_chunks(
        database,
        current_user,
        query_vector,
        payload.top_k or settings.rag_top_k,
    )
    citations = build_citations(rows)
    # Keep the loaded rows usable after the session lets go of its connection.
    database.expunge_all()
    database.rollback()

    try:
        answer = answer_question(question, rows, history)
    except AnswerUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if payload.session_id:
        session_id = payload.session_id
    else:
        session = ChatSession(user_id=user_id, title=question[:80])
        database.add(session)
        database.flush()
        session_id = session.id
    # Distinct timestamps keep the question before its answer when history is read.
    asked_at = datetime.now(UTC)
    database.add(
        ChatMessage(session_id=session_id, role="user", content=question, created_at=asked_at)
    )
    database.add(
        ChatMessage(
            session_id=session_id,
            created_at=asked_at + timedelta(milliseconds=1),
            role="assistant",
            content=answer,
            citations=[citation.model_dump(mode="json") for citation in citations],
        )
    )
    database.add(
        AuditLog(
            user_id=user_id,
            action="knowledge.ask",
            resource_type="chat_session",
            resource_id=session_id,
            details={"citation_count": len(citations)},
        )
    )
    database.commit()
    return ChatResponse(session_id=session_id, answer=answer, citations=citations)
