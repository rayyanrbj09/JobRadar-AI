"""Job description input validation, text extraction, and conservative field parsing."""

import re
from dataclasses import dataclass

import fitz
from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.models import JobDescription
from app.schemas import MAX_JOB_DESCRIPTION_CHARS

MAX_JD_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_JD_PDF_PAGES = 100

HEADINGS = {
    "required": {"requirements", "qualifications", "what you bring", "must have", "required skills"},
    "preferred": {"preferred qualifications", "preferred skills", "nice to have", "bonus skills", "desired qualifications"},
    "responsibilities": {"responsibilities", "what you will do", "what you'll do", "duties", "role overview"},
    "education": {"education", "educational qualifications", "education and experience"},
}
ALL_HEADINGS = set().union(*HEADINGS.values()) | {
    "about the role", "about the job", "about us", "benefits", "compensation", "company overview", "who you are"
}
SKILL_TERMS = (
    "javascript", "typescript", "python", "java", "c++", "c#", "golang", "rust", "php", "ruby", "swift", "kotlin", "scala", "sql", "nosql",
    "react native", "react", "angular", "vue", "next.js", "node.js", "express", "nestjs", "fastapi", "django", "flask", "spring boot", "spring", ".net", "asp.net",
    "postgresql", "sql server", "mysql", "sqlite", "oracle", "mongodb", "dynamodb", "elasticsearch", "redis", "snowflake", "databricks", "airflow", "dbt",
    "aws", "azure", "gcp", "docker", "kubernetes", "terraform", "linux", "bash", "powershell", "git", "ci/cd", "jenkins", "oauth", "grpc", "protobuf",
    "pytorch", "tensorflow", "scikit-learn", "machine learning", "natural language processing", "nlp", "computer vision", "data analysis", "etl", "pandas", "spark", "tableau", "power bi", "excel",
    "html", "css", "tailwind", "webpack", "vite", "rest api", "graphql", "microservices", "salesforce", "sap", "networking",
)


@dataclass(frozen=True)
class ExtractedJobDescription:
    text: str
    job_title: str | None
    company: str | None
    location: str | None
    experience_requirements: str | None
    educational_qualifications: list[str]
    required_skills: list[str]
    preferred_skills: list[str]
    responsibilities: list[str]
    employment_type: str | None


def clean_text(text: str) -> str:
    normalized = text.replace("\ufeff", "").replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[\t ]+", " ", line).strip() for line in normalized.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _label_value(text: str, labels: tuple[str, ...]) -> str | None:
    labels_pattern = "|".join(re.escape(label) for label in labels)
    match = re.search(rf"(?im)^\s*(?:{labels_pattern})\s*:\s*(.+?)\s*$", text)
    return match.group(1).strip() if match else None


def _sections(text: str) -> dict[str, list[str]]:
    heading_to_group = {heading: group for group, headings in HEADINGS.items() for heading in headings}
    sections: dict[str, list[str]] = {group: [] for group in HEADINGS}
    active: str | None = None
    for line in text.splitlines():
        heading = re.sub(r"[:\s]+$", "", line.strip().lower())
        if heading in ALL_HEADINGS:
            active = heading_to_group.get(heading)
            continue
        if active and line:
            sections[active].append(line.strip(" \t-*•‣"))
    return sections


def extract_job_description(text: str) -> ExtractedJobDescription:
    cleaned = clean_text(text)
    if not cleaned:
        raise HTTPException(status_code=422, detail="Job description text is empty.")
    if len(cleaned) > MAX_JOB_DESCRIPTION_CHARS:
        raise HTTPException(status_code=413, detail="Job description text is too long.")

    sections = _sections(cleaned)
    experience_match = re.search(
        r"(?im)^.{0,100}\b\d+(?:\s*[-–]\s*\d+)?\+?\s+years?\s+(?:of\s+)?(?:relevant\s+)?experience\b.{0,120}$",
        cleaned,
    )
    education_lines = [
        line.strip(" \t-*•‣") for line in cleaned.splitlines()
        if re.search(r"(?i)\b(bachelor'?s?|master'?s?|ph\.?d\.?|degree|diploma|educational qualification)\b", line)
    ]
    req_text = "\n".join(sections["required"]).lower()
    preferred_text = "\n".join(sections["preferred"]).lower()
    required = [term for term in SKILL_TERMS if re.search(rf"(?i)(?<![\w+#]){re.escape(term)}(?![\w+#])", req_text)]
    preferred = [term for term in SKILL_TERMS if re.search(rf"(?i)(?<![\w+#]){re.escape(term)}(?![\w+#])", preferred_text)]
    responsibilities = [line for line in sections["responsibilities"] if line]
    employment = re.search(r"(?im)^\s*(?:employment type|job type|position type)\s*:\s*(.+?)\s*$", cleaned)

    return ExtractedJobDescription(
        text=cleaned,
        job_title=_label_value(cleaned, ("job title", "position", "role")),
        company=_label_value(cleaned, ("company", "employer", "organization")),
        location=_label_value(cleaned, ("location", "work location", "勤務地")),
        experience_requirements=experience_match.group(0).strip() if experience_match else None,
        educational_qualifications=list(dict.fromkeys(education_lines)),
        required_skills=required,
        preferred_skills=preferred,
        responsibilities=responsibilities,
        employment_type=employment.group(1).strip() if employment else None,
    )


def _safe_filename(filename: str | None) -> str:
    leaf = (filename or "job-description").replace("\\", "/").split("/")[-1]
    leaf = re.sub(r"[\x00-\x1f\x7f]", "", leaf).strip().strip(".")
    leaf = re.sub(r"[^\w .()\-]", "_", leaf, flags=re.UNICODE)[:150]
    return leaf or "job-description"


def parse_uploaded_job_description(filename: str | None, payload: bytes) -> tuple[ExtractedJobDescription, str, str, str]:
    safe_name = _safe_filename(filename)
    suffix = safe_name.lower().rsplit(".", 1)[-1] if "." in safe_name else ""
    if not payload:
        raise HTTPException(status_code=422, detail="The uploaded file is empty.")
    if len(payload) > MAX_JD_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Job description files may be no larger than 10 MB.")
    if suffix == "pdf":
        if b"%PDF-" not in payload[:1024]:
            raise HTTPException(status_code=422, detail="The uploaded file is not a valid PDF.")
        try:
            with fitz.open(stream=payload, filetype="pdf") as document:
                if document.needs_pass:
                    raise HTTPException(status_code=422, detail="Password-protected PDFs are not supported.")
                if document.page_count < 1:
                    raise HTTPException(status_code=422, detail="The PDF has no pages.")
                if document.page_count > MAX_JD_PDF_PAGES:
                    raise HTTPException(status_code=413, detail=f"PDFs may contain at most {MAX_JD_PDF_PAGES} pages.")
                raw_text = "\n\n".join(page.get_text("text", sort=True) for page in document)
        except HTTPException:
            raise
        except (fitz.FileDataError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="The uploaded PDF could not be read.") from exc
        content_type = "application/pdf"
    elif suffix == "txt":
        try:
            raw_text = payload.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=422, detail="TXT files must use UTF-8 text encoding.") from exc
        content_type = "text/plain; charset=utf-8"
    else:
        raise HTTPException(status_code=415, detail="Upload a PDF or TXT file.")
    return extract_job_description(raw_text), safe_name, suffix, content_type


def create_job_description(
    session: Session,
    extracted: ExtractedJobDescription,
    *,
    source_kind: str,
    source_filename: str | None = None,
    source_file_data: bytes | None = None,
    source_content_type: str | None = None,
) -> JobDescription:
    record = JobDescription(
        source_kind=source_kind,
        source_filename=source_filename,
        source_file_data=source_file_data,
        source_content_type=source_content_type,
        text_content=extracted.text,
        job_title=extracted.job_title,
        company=extracted.company,
        location=extracted.location,
        experience_requirements=extracted.experience_requirements,
        educational_qualifications=extracted.educational_qualifications,
        required_skills=extracted.required_skills,
        preferred_skills=extracted.preferred_skills,
        responsibilities=extracted.responsibilities,
        employment_type=extracted.employment_type,
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def serialize_job_description(record: JobDescription, *, include_text: bool = False) -> dict:
    result = {
        "id": record.id,
        "source_kind": record.source_kind,
        "source_filename": record.source_filename,
        "created_at": record.created_at.isoformat(),
        "job_title": record.job_title,
        "company": record.company,
        "location": record.location,
        "experience_requirements": record.experience_requirements,
        "educational_qualifications": record.educational_qualifications,
        "required_skills": record.required_skills,
        "preferred_skills": record.preferred_skills,
        "responsibilities": record.responsibilities,
        "employment_type": record.employment_type,
    }
    if include_text:
        result["text_content"] = record.text_content
    return result


async def read_upload(upload: UploadFile) -> bytes:
    payload = await upload.read(MAX_JD_UPLOAD_BYTES + 1)
    if len(payload) > MAX_JD_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Job description files may be no larger than 10 MB.")
    return payload
