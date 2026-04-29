from nonebot_plugin_orm import Model

from sqlalchemy import BigInteger, String, DateTime, ForeignKey, Index, text, Integer
from sqlalchemy.orm import relationship, Mapped, mapped_column
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import ARRAY
from datetime import datetime
from typing import Optional, List, TYPE_CHECKING

if TYPE_CHECKING:
    from .user import User
    from .message import Message


class Conversation(Model):
    __tablename__ = "nue_conversations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("nue_users.id", ondelete="CASCADE"), nullable=False)
    llm_provider: Mapped[str] = mapped_column(String(30), nullable=False)
    llm_cid: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    rag_provider: Mapped[str] = mapped_column(String(30), nullable=True)
    rag_cid: Mapped[str] = mapped_column(String(50), nullable=True)
    rag_img_count: Mapped[int] = mapped_column(Integer, nullable=True)
    title: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    system_prompt: Mapped[Optional[str]] = mapped_column(String(3000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    available_tools: Mapped[List[str]] = mapped_column(ARRAY(String), nullable=False, default=list, server_default=text("ARRAY[]::text[]"))

    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    
    # Relationship mapping
    user: Mapped["User"] = relationship("User", back_populates="conversations")
    messages: Mapped[List["Message"]] = relationship(
        "Message", 
        back_populates="conversation", 
        cascade="all, delete-orphan"
    )
    
    # Index
    __table_args__ = (
        Index('idx_conversations_user_id', 'user_id'),
        Index('idx_conversations_user_created', 'user_id', 'created_at'),
    )
