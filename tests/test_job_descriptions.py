import pytest

from app.services.job_descriptions import extract_job_description
from tests.conftest import make_pdf


JD_TEXT = """Job Title: Senior Platform Engineer
Company: Example Systems
Location: Remote, US
Employment Type: Full-time
5+ years of experience building production systems

Requirements
- Strong Python and AWS experience
- PostgreSQL knowledge

Preferred Skills
- Docker

Responsibilities
- Design and operate cloud services
- Review code with the engineering team

Education
- Bachelor's degree in Computer Science or equivalent
"""


def test_extraction_cleans_text_and_returns_only_explicit_job_details():
    extracted = extract_job_description(f"\ufeff{JD_TEXT}\x00")
    assert extracted.job_title == "Senior Platform Engineer"
    assert extracted.company == "Example Systems"
    assert extracted.location == "Remote, US"
    assert extracted.experience_requirements == "5+ years of experience building production systems"
    assert extracted.educational_qualifications == ["Bachelor's degree in Computer Science or equivalent"]
    assert set(extracted.required_skills) == {"python", "aws", "postgresql"}
    assert extracted.preferred_skills == ["docker"]
    assert extracted.responsibilities == ["Design and operate cloud services", "Review code with the engineering team"]
    assert extracted.employment_type == "Full-time"
    assert "\x00" not in extracted.text


def test_unspecified_details_remain_empty():
    extracted = extract_job_description("A role helping customers and teammates.")
    assert extracted.job_title is None
    assert extracted.company is None
    assert extracted.location is None
    assert extracted.experience_requirements is None
    assert extracted.educational_qualifications == []
    assert extracted.required_skills == []
    assert extracted.preferred_skills == []
    assert extracted.responsibilities == []
    assert extracted.employment_type is None


def test_pasted_text_is_saved_and_available_in_library(client):
    submitted = client.post("/api/job-descriptions/text", json={"text": JD_TEXT})
    assert submitted.status_code == 201
    saved = submitted.json()
    assert saved["job_title"] == "Senior Platform Engineer"
    assert saved["source_kind"] == "text"
    assert saved["text_content"].startswith("Job Title: Senior Platform Engineer")

    listing = client.get("/api/job-descriptions")
    assert listing.status_code == 200
    assert listing.json()[0]["id"] == saved["id"]
    assert set(client.get(f"/api/job-descriptions/{saved['id']}").json()["required_skills"]) == {"python", "aws", "postgresql"}


@pytest.mark.parametrize(
    ("filename", "payload", "expected_status"),
    [
        ("description.docx", b"not supported", 415),
        ("description.pdf", b"not a pdf", 422),
        ("description.txt", b"\xff\xfe", 422),
        ("description.txt", b"", 422),
    ],
)
def test_invalid_file_uploads_are_rejected_without_saving(client, filename, payload, expected_status):
    response = client.post("/api/job-descriptions/upload", files={"file": (filename, payload)})
    assert response.status_code == expected_status
    assert client.get("/api/job-descriptions").json() == []


def test_pdf_and_txt_uploads_are_extracted_and_stored(client):
    pdf_response = client.post(
        "/api/job-descriptions/upload",
        files={"file": ("role.pdf", make_pdf(JD_TEXT), "application/pdf")},
    )
    txt_response = client.post(
        "/api/job-descriptions/upload",
        files={"file": ("role.txt", JD_TEXT.encode("utf-8"), "text/plain")},
    )
    assert pdf_response.status_code == 201
    assert txt_response.status_code == 201
    assert pdf_response.json()["company"] == "Example Systems"
    assert txt_response.json()["source_filename"] == "role.txt"
    assert [item["source_kind"] for item in client.get("/api/job-descriptions").json()] == ["file", "file"]


def test_saved_job_description_can_be_deleted(client):
    created = client.post("/api/job-descriptions/text", json={"text": JD_TEXT}).json()
    response = client.delete(f"/api/job-descriptions/{created['id']}")
    assert response.status_code == 204
    assert client.get("/api/job-descriptions").json() == []
    assert client.get(f"/api/job-descriptions/{created['id']}").status_code == 404


def test_saved_job_description_persists_across_application_restart(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    database_url = f"sqlite:///{(tmp_path / 'job-descriptions.db').as_posix()}"
    app = create_app(database_url)
    with TestClient(app) as first_client:
        submitted = first_client.post("/api/job-descriptions/text", json={"text": JD_TEXT})
        assert submitted.status_code == 201
        record_id = submitted.json()["id"]
    app.state.engine.dispose()

    restarted_app = create_app(database_url)
    with TestClient(restarted_app) as restarted_client:
        saved = restarted_client.get(f"/api/job-descriptions/{record_id}")
        assert saved.status_code == 200
        assert saved.json()["job_title"] == "Senior Platform Engineer"
        assert saved.json()["text_content"].startswith("Job Title: Senior Platform Engineer")
    restarted_app.state.engine.dispose()


def test_submission_page_loads_and_links_back_to_resume_library(client):
    response = client.get("/job-descriptions")
    assert response.status_code == 200
    assert "Job Description Library" in response.text
    assert "/static/job_descriptions.js" in response.text
    assert 'href="/"' in response.text

