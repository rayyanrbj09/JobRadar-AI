"""Job description submission and library routes."""

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import JobDescription
from app.schemas import JobDescriptionSubmission
from app.services.job_descriptions import (
    create_job_description,
    extract_job_description,
    parse_uploaded_job_description,
    read_upload,
    serialize_job_description,
)

router = APIRouter(prefix="/api/job-descriptions", tags=["job descriptions"])


@router.get("")
def list_job_descriptions(session: Session = Depends(get_session)) -> list[dict]:
    records = session.scalars(select(JobDescription).order_by(JobDescription.created_at.desc(), JobDescription.id.desc())).all()
    return [serialize_job_description(record) for record in records]


@router.post("/text", status_code=status.HTTP_201_CREATED)
def submit_job_description_text(
    submission: JobDescriptionSubmission,
    session: Session = Depends(get_session),
) -> dict:
    extracted = extract_job_description(submission.text)
    record = create_job_description(session, extracted, source_kind="text")
    return serialize_job_description(record, include_text=True)


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_job_description(file: UploadFile, session: Session = Depends(get_session)) -> dict:
    payload = await read_upload(file)
    extracted, filename, _, content_type = parse_uploaded_job_description(file.filename, payload)
    record = create_job_description(
        session,
        extracted,
        source_kind="file",
        source_filename=filename,
        source_file_data=payload,
        source_content_type=content_type,
    )
    return serialize_job_description(record, include_text=True)


@router.get("/{description_id}")
def get_job_description(description_id: int, session: Session = Depends(get_session)) -> dict:
    record = session.get(JobDescription, description_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Job description not found.")
    return serialize_job_description(record, include_text=True)


@router.delete("/{description_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_job_description(description_id: int, session: Session = Depends(get_session)) -> Response:
    record = session.get(JobDescription, description_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Job description not found.")
    session.delete(record)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)

