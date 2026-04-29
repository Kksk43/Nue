from nonebot_plugin_orm import Model

from sqlalchemy import BigInteger, String, Text, DateTime
from sqlalchemy.orm import relationship, Mapped, mapped_column
from sqlalchemy.sql import func
from datetime import datetime
from typing import Optional, List, TYPE_CHECKING

if TYPE_CHECKING:
    from .conversation import Conversation
    from .message import Message


class User(Model):
    __tablename__ = "nue_users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    openid: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    qqid: Mapped[Optional[str]] = mapped_column(String(20), unique=True, nullable=True)
    nickname: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    avatar_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    # Relationship mapping
    conversations: Mapped[List["Conversation"]] = relationship(
        "Conversation", 
        back_populates="user", 
        cascade="all, delete-orphan"
    )
    messages: Mapped[List["Message"]] = relationship(
        "Message", 
        back_populates="sender", 
        cascade="all, delete-orphan"
    )
