"""SQLAlchemy models for four independent resume slots and their versions."""

from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, JSON, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ResumeSlot(Base):
    __tablename__ = "resume_slots"
    __table_args__ = (CheckConstraint("version_counter >= 0", name="ck_resume_slot_version_counter_nonnegative"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    version_counter: Mapped[int] = mapped_column(nullable=False, default=0, server_default="0")
    current_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("resume_versions.id", ondelete="SET NULL"), nullable=True
    )

    versions: Mapped[list["ResumeVersion"]] = relationship(
        back_populates="slot",
        foreign_keys="ResumeVersion.slot_id",
        cascade="all, delete-orphan",
        order_by="ResumeVersion.version_number.desc()",
    )
    current_version: Mapped["ResumeVersion | None"] = relationship(
        foreign_keys=[current_version_id], post_update=True
    )


class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    __table_args__ = (
        UniqueConstraint("slot_id", "version_number", name="uq_resume_slot_version"),
        CheckConstraint("version_number > 0", name="ck_resume_version_number_positive"),
        CheckConstraint("source IN ('upload', 'edit')", name="ck_resume_version_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("resume_slots.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(nullable=False)
    filename: Mapped[str] = mapped_column(String(160), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    content_type: Mapped[str] = mapped_column(String(80), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True, deferred=True)
    text_content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    slot: Mapped[ResumeSlot] = relationship(back_populates="versions", foreign_keys=[slot_id])


class JobDescription(Base):
    __tablename__ = "job_descriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_kind: Mapped[str] = mapped_column(String(12), nullable=False)
    source_filename: Mapped[str | None] = mapped_column(String(160), nullable=True)
    source_file_data: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    source_content_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    text_content: Mapped[str] = mapped_column(Text, nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    experience_requirements: Mapped[str | None] = mapped_column(Text, nullable=True)
    educational_qualifications: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    required_skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    preferred_skills: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    responsibilities: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    employment_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

