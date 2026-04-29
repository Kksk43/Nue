from nonebot_plugin_orm import Model
from .enums import SenderType

from sqlalchemy import (
    BigInteger, Integer, SmallInteger, DateTime, ForeignKey, 
    CheckConstraint, UniqueConstraint, Index, Enum as SQLEnum
)
from sqlalchemy.orm import relationship, Mapped, mapped_column
from sqlalchemy.sql import func
from datetime import datetime
from typing import Optional, List, TYPE_CHECKING

if TYPE_CHECKING:
    from .user import User
    from .conversation import Conversation
    from .message_content import MessageContent
    from .functioncall import FunctionCall


class Message(Model):
    __tablename__ = "nue_messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("nue_conversations.id", ondelete="CASCADE"), nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    sender_type: Mapped[SenderType] = mapped_column(SQLEnum(SenderType), nullable=False)
    sender_id: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("nue_users.id", ondelete="SET NULL"), nullable=True)
    eval_score: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    # Relationship mapping
    conversation: Mapped["Conversation"] = relationship("Conversation", back_populates="messages")
    sender: Mapped[Optional["User"]] = relationship("User", back_populates="messages")
    message_content: Mapped[Optional["MessageContent"]] = relationship(
        "MessageContent", 
        back_populates="message", 
        cascade="all, delete-orphan",
        uselist=False
    )
    function_calls: Mapped[List["FunctionCall"]] = relationship(
        "FunctionCall",
        back_populates="message",
        cascade="all, delete-orphan",
        order_by="FunctionCall.called_at"
    )
    
    # Constraints and Indexes
    __table_args__ = (
        CheckConstraint(
            "(sender_type = 'USER' AND sender_id IS NOT NULL) OR (sender_type = 'AI' AND sender_id IS NULL)",
            name="chk_sender_logic"
        ),
        CheckConstraint(
            "eval_score >= 1 AND eval_score <= 10",
            name="chk_eval_score_range"
        ),
        UniqueConstraint('conversation_id', 'sequence_number', name='idx_messages_conversation_sequence'),
        Index('idx_messages_conversation_id_sent_at', 'conversation_id', 'sent_at'),
        Index('idx_messages_sender_id', 'sender_id'),
        Index('idx_messages_sender_type', 'sender_type'),
        Index('idx_messages_eval_score', 'eval_score', postgresql_where="sender_type = 'AI' AND eval_score IS NOT NULL"),
    )
