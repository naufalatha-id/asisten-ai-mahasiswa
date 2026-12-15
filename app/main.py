"""FastAPI application entrypoint, lifespan management, and WAHA webhook handler."""

from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, Request
from sqlalchemy.orm import Session

from app.ai_service import process_incoming_message
from app.config import now_wib
from app.database import get_db, init_db
from app.models import ChatHistory
from app.scheduler import shutdown_scheduler, start_scheduler
from app.waha_client import send_whatsapp_message

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database tables and manage APScheduler lifecycle."""
    init_db()
    start_scheduler()
    logger.info("Asisten AI Mahasiswa backend started.")
    try:
        yield
    finally:
        shutdown_scheduler()
        logger.info("Asisten AI Mahasiswa backend stopped.")


app = FastAPI(
    title="Asisten AI Mahasiswa",
    description="AI-powered WhatsApp chatbot for university students using Gemini & WAHA.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health_check() -> dict:
    """Health check endpoint."""
    return {
        "status": "ok",
        "service": "asisten-ai-mahasiswa",
        "timestamp_wib": now_wib().isoformat(),
    }


def _save_chat_turn(db: Session, user_phone: str, role: str, message: str) -> None:
    """Persist a single chat turn in chat_history."""
    entry = ChatHistory(user_phone=user_phone, role=role, message=message)
    db.add(entry)
    db.commit()


@app.post("/webhook")
async def waha_webhook(request: Request, db: Session = Depends(get_db)) -> dict:
    """Receive incoming WhatsApp message events from WAHA."""
    try:
        body = await request.json()
    except Exception as exc:
        logger.warning("Invalid JSON payload on /webhook: %s", exc)
        return {"status": "ignored", "reason": "invalid_json"}

    event = body.get("event")
    if event and event != "message":
        return {"status": "ignored", "reason": f"event_{event}"}

    payload = body.get("payload") or {}
    from_me = payload.get("fromMe", False)
    chat_id = payload.get("chatId") or payload.get("from") or ""
    text = (payload.get("body") or "").strip()

    # Ignore self-sent messages, group chats, status broadcasts, and empty payloads.
    if from_me is True:
        return {"status": "ignored", "reason": "from_me"}
    if not chat_id or chat_id.endswith("@g.us") or chat_id == "status@broadcast":
        return {"status": "ignored", "reason": "non_private_chat"}
    if not text:
        return {"status": "ignored", "reason": "empty_body"}

    try:
        reply = await process_incoming_message(db=db, user_phone=chat_id, message=text)
        _save_chat_turn(db, chat_id, "user", text)
        _save_chat_turn(db, chat_id, "assistant", reply)
        await send_whatsapp_message(chat_id=chat_id, text=reply)
    except Exception as exc:
        logger.error("Unhandled error processing webhook for %s: %s", chat_id, exc)
        db.rollback()

    return {"status": "ok"}
