"""SQLAlchemy ORM models for proposed code patches and pre-apply backups."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ProposedPatch(Base):
    """Persisted patch proposal requiring explicit user approval before disk write."""

    __tablename__ = "proposed_patches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    investigation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_approval", index=True)
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    original_code: Mapped[str] = mapped_column(Text, nullable=False, default="")
    proposed_code: Mapped[str] = mapped_column(Text, nullable=False, default="")
    unified_diff: Mapped[str] = mapped_column(Text, nullable=False, default="")
    original_sha256: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    supporting_evidence: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    potential_risks: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    generation_mode: Mapped[str] = mapped_column(String(64), nullable=False, default="deterministic_ast")
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now, onupdate=_utc_now
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PatchBackup(Base):
    """Exact pre-patch file snapshot stored before modifying any repository file."""

    __tablename__ = "patch_backups"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    patch_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("proposed_patches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    backup_content: Mapped[str] = mapped_column(Text, nullable=False)
    backup_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    git_head: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_utc_now)
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
