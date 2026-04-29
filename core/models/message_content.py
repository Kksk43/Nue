from nonebot_plugin_orm import Model

from sqlalchemy import (
    BigInteger, ForeignKey, 
    Index, Enum as SQLEnum
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship, Mapped, mapped_column
from typing import List, Dict, Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .message import Message


class MessageContent(Model):
    __tablename__ = "nue_message_contents"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("nue_messages.id", ondelete="CASCADE"),
        nullable=False,
        unique=True
    )

    content: Mapped[List[Dict[str, Any]]] = mapped_column(JSONB, nullable=False)

    # Relationship mapping
    message: Mapped["Message"] = relationship("Message", back_populates="message_content", uselist=False)

    __table_args__ = (
        Index('idx_message_contents_gin', 'content', postgresql_using='gin'),
    )
