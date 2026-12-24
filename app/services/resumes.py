"""Resume validation, PDF text extraction, and isolated version operations."""

import hashlib
import re
from dataclasses import dataclass

import fitz
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import ResumeSlot, ResumeVersion
from app.schemas import MAX_EDIT_TEXT_CHARS

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 50
SLOT_LABELS = {index: f"Resume {index}" for index in range(1, 5)}


@dataclass(frozen=True)
class ParsedPdf:
    text: str
    page_count: int


def require_slot(session: Session, slot_id: int) -> ResumeSlot:
    slot = session.get(ResumeSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume slot not found.")
    return slot


def reserve_version_number(session: Session, slot: ResumeSlot) -> int:
    """Atomically claim the next slot-local version number in the current transaction."""
    result = session.execute(
        update(ResumeSlot)
        .where(ResumeSlot.id == slot.id)
        .values(version_counter=ResumeSlot.version_counter + 1)
    )
    if result.rowcount != 1:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resume slot not found.")
    version_number = session.scalar(
        select(ResumeSlot.version_counter).where(ResumeSlot.id == slot.id)
    )
    if version_number is None:
        raise HTTPException(status_code=500, detail="Could not allocate a resume version number.")
    return version_number


def safe_filename(filename: str | None) -> str:
    leaf = (filename or "resume.pdf").replace("\\", "/").split("/")[-1]
    leaf = re.sub(r"[\x00-\x1f\x7f]", "", leaf).strip().strip(".")
    leaf = re.sub(r"[^\w .()\-]", "_", leaf, flags=re.UNICODE)[:150]
    return leaf or "resume.pdf"


def parse_pdf(file_bytes: bytes, filename: str) -> ParsedPdf:
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Upload a PDF file with a .pdf extension.")
    if b"%PDF-" not in file_bytes[:1024]:
        raise HTTPException(status_code=422, detail="The uploaded file is not a valid PDF.")
    try:
        with fitz.open(stream=file_bytes, filetype="pdf") as document:
            if document.needs_pass:
                raise HTTPException(status_code=422, detail="Password-protected PDFs are not supported.")
            page_count = document.page_count
            if page_count < 1:
                raise HTTPException(status_code=422, detail="The PDF has no pages.")
            if page_count > MAX_PDF_PAGES:
                raise HTTPException(status_code=413, detail=f"PDFs may contain at most {MAX_PDF_PAGES} pages.")
            text = "\n\n".join(page.get_text("text", sort=True).strip() for page in document)
    except HTTPException:
        raise
    except (fitz.FileDataError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="The uploaded PDF could not be read.") from exc
    return ParsedPdf(text=text.strip(), page_count=page_count)


async def create_uploaded_version(session: Session, slot_id: int, upload: UploadFile) -> ResumeVersion:
    slot = require_slot(session, slot_id)
    filename = safe_filename(upload.filename)
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Upload a PDF file with a .pdf extension.")
    file_bytes = await upload.read(MAX_UPLOAD_BYTES + 1)
    if not file_bytes:
        raise HTTPException(status_code=422, detail="The uploaded file is empty.")
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="PDFs may be no larger than 10 MB.")
    parsed = parse_pdf(file_bytes, filename)
    version_number = reserve_version_number(session, slot)
    version = ResumeVersion(
        slot_id=slot_id,
        version_number=version_number,
        filename=filename,
        source="upload",
        content_type="application/pdf",
        content_hash=hashlib.sha256(file_bytes).hexdigest(),
        file_data=file_bytes,
        text_content=parsed.text,
    )
    session.add(version)
    session.flush()
    slot.current_version_id = version.id
    session.commit()
    session.refresh(version)
    return version


def create_edited_version(session: Session, slot_id: int, text: str) -> ResumeVersion:
    slot = require_slot(session, slot_id)
    cleaned_text = text.strip()
    if not cleaned_text:
        raise HTTPException(status_code=422, detail="Resume text cannot be empty.")
    if len(cleaned_text) > MAX_EDIT_TEXT_CHARS:
        raise HTTPException(status_code=422, detail=f"Resume text may contain at most {MAX_EDIT_TEXT_CHARS:,} characters.")
    version_number = reserve_version_number(session, slot)
    previous_name = slot.current_version.filename if slot.current_version else f"resume-{slot_id}.txt"
    version = ResumeVersion(
        slot_id=slot_id,
        version_number=version_number,
        filename=previous_name,
        source="edit",
        content_type="text/plain",
        content_hash=None,
        file_data=None,
        text_content=cleaned_text,
    )
    session.add(version)
    session.flush()
    slot.current_version_id = version.id
    session.commit()
    session.refresh(version)
    return version


def serialize_version(version: ResumeVersion, *, include_text: bool = False, is_current: bool = False) -> dict:
    result = {
        "id": version.id,
        "version_number": version.version_number,
        "filename": version.filename,
        "source": version.source,
        "content_type": version.content_type,
        "created_at": version.created_at.isoformat(),
        "has_pdf": version.source == "upload",
        "is_current": is_current,
    }
    if include_text:
        result["text_content"] = version.text_content
        result["text_extracted"] = bool(version.text_content.strip())
    return result


def serialize_slot(slot: ResumeSlot) -> dict:
    current = slot.current_version
    return {
        "id": slot.id,
        "label": slot.label,
        "current_version": serialize_version(current, include_text=True, is_current=True) if current else None,
        "versions": [
            serialize_version(version, is_current=version.id == slot.current_version_id)
            for version in slot.versions
        ],
    }


def restore_version(session: Session, slot_id: int, version_id: int) -> ResumeVersion:
    slot = require_slot(session, slot_id)
    version = session.scalar(
        select(ResumeVersion).where(ResumeVersion.id == version_id, ResumeVersion.slot_id == slot_id)
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found in this resume slot.")
    slot.current_version_id = version.id
    session.commit()
    session.refresh(version)
    return version

