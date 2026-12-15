"""SQLAlchemy ORM models for tasks/schedules and chat history."""

from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from app.config import now_wib
from app.database import Base


class Task(Base):
    """Represents a student's logged schedule ('jadwal') or assignment ('tugas')."""

    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)
    user_phone = Column(String(64), index=True, nullable=False)
    title = Column(String(255), nullable=False)
    category = Column(String(20), nullable=False, default="tugas")  # "jadwal" | "tugas"
    deadline = Column(DateTime(timezone=True), nullable=False, index=True)
    weight = Column(String(20), nullable=False, default="sedang")  # "ringan" | "sedang" | "berat"
    status = Column(String(20), nullable=False, default="pending", index=True)  # "pending" | "done"
    reminded_h3 = Column(Boolean, nullable=False, default=False)
    reminded_h1 = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_wib)


class ChatHistory(Base):
    """Stores recent chat turns per user for contextual assignment outlining."""

    __tablename__ = "chat_history"

    id = Column(Integer, primary_key=True, index=True)
    user_phone = Column(String(64), index=True, nullable=False)
    role = Column(String(20), nullable=False)  # "user" | "assistant"
    message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=now_wib)
