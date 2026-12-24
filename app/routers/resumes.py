"""Resume management API routes."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import ResumeSlot, ResumeVersion
from app.schemas import ResumeTextUpdate
from app.services.resumes import (
    SLOT_LABELS,
    create_edited_version,
    create_uploaded_version,
    require_slot,
    restore_version,
    serialize_slot,
    serialize_version,
)

router = APIRouter(prefix="/api/resumes", tags=["resumes"])


@router.get("")
def list_resumes(session: Session = Depends(get_session)) -> list[dict]:
    slots = session.scalars(select(ResumeSlot).order_by(ResumeSlot.id)).all()
    return [serialize_slot(slot) for slot in slots]


@router.post("/{slot_id}/versions", status_code=status.HTTP_201_CREATED)
async def upload_resume(
    slot_id: int,
    file: UploadFile,
    session: Session = Depends(get_session),
) -> dict:
    version = await create_uploaded_version(session, slot_id, file)
    return serialize_version(version, include_text=True, is_current=True)


@router.put("/{slot_id}/content", status_code=status.HTTP_201_CREATED)
def edit_resume(
    slot_id: int,
    update: ResumeTextUpdate,
    session: Session = Depends(get_session),
) -> dict:
    version = create_edited_version(session, slot_id, update.text)
    return serialize_version(version, include_text=True, is_current=True)


@router.get("/{slot_id}/versions")
def list_versions(slot_id: int, session: Session = Depends(get_session)) -> list[dict]:
    slot = require_slot(session, slot_id)
    return [serialize_version(version, is_current=version.id == slot.current_version_id) for version in slot.versions]


@router.get("/{slot_id}/versions/{version_id}")
def get_version(slot_id: int, version_id: int, session: Session = Depends(get_session)) -> dict:
    slot = require_slot(session, slot_id)
    version = session.scalar(
        select(ResumeVersion).where(ResumeVersion.id == version_id, ResumeVersion.slot_id == slot_id)
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found in this resume slot.")
    return serialize_version(version, include_text=True, is_current=version.id == slot.current_version_id)


@router.post("/{slot_id}/versions/{version_id}/restore")
def restore_resume_version(slot_id: int, version_id: int, session: Session = Depends(get_session)) -> dict:
    version = restore_version(session, slot_id, version_id)
    return serialize_version(version, include_text=True, is_current=True)


@router.get("/{slot_id}/versions/{version_id}/download")
def download_resume_version(slot_id: int, version_id: int, session: Session = Depends(get_session)) -> Response:
    require_slot(session, slot_id)
    version = session.scalar(
        select(ResumeVersion).where(ResumeVersion.id == version_id, ResumeVersion.slot_id == slot_id)
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Version not found in this resume slot.")
    if version.file_data is None:
        raise HTTPException(status_code=404, detail="This edited text version has no PDF file to download.")
    filename = version.filename
    return Response(
        content=version.file_data,
        media_type=version.content_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )

