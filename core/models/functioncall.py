from nonebot_plugin_orm import Model

from sqlalchemy import BigInteger, String, Text, ForeignKey, DateTime, func, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import Identity
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from typing import Optional, List, Dict, Any, TYPE_CHECKING
from datetime import datetime

if TYPE_CHECKING:
    from .message import Message


class FunctionCall(Model):
    __tablename__ = "nue_function_calls"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    message_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("nue_messages.id", ondelete="CASCADE"),
        nullable=False
    )
    tool_call_id: Mapped[str] = mapped_column(String(255), nullable=False)

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    arguments: Mapped[str] = mapped_column(String, nullable=False, default="{}", server_default=text("'{}'"))
    content: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSONB, nullable=True)

    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationship mapping
    message: Mapped["Message"] = relationship("Message", back_populates="function_calls")

    # Index
    __table_args__ = (
        Index('idx_function_calls_message_id', 'message_id'),
        Index('idx_function_calls_name', 'name'),
        Index(
            'idx_function_calls_output_gin', 
            'content', 
            postgresql_using='gin',
            postgresql_where=text("content IS NOT NULL")
        ),
    )

    def __repr__(self) -> str:
        return f"<FunctionCall(id={self.id}, name={self.name})>"
