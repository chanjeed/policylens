"""Persistent state for demo sessions."""

from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class APIAuthState(Base):
    __tablename__ = "api_auth_state"

    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
