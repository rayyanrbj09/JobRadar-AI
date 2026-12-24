from concurrent.futures import ThreadPoolExecutor

from tests.conftest import make_pdf
from sqlalchemy import event


def upload(client, slot_id: int, filename: str, data: bytes | None = None):
    return client.post(
        f"/api/resumes/{slot_id}/versions",
        files={"file": (filename, data if data is not None else make_pdf(), "application/pdf")},
    )


def test_initially_has_four_independent_empty_slots(client):
    response = client.get("/api/resumes")
    assert response.status_code == 200
    slots = response.json()
    assert [slot["id"] for slot in slots] == [1, 2, 3, 4]
    assert all(slot["current_version"] is None for slot in slots)


def test_resume_library_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Resume Library" in response.text
    assert "/static/app.js" in response.text


def test_upload_replacement_and_history_are_scoped_to_one_slot(client):
    first = upload(client, 2, "resume-first.pdf", make_pdf("Resume two, first draft."))
    assert first.status_code == 201
    second = upload(client, 2, "resume-final.pdf", make_pdf("Resume two, updated draft."))
    assert second.status_code == 201
    slots = client.get("/api/resumes").json()
    slot_two = slots[1]
    assert slot_two["current_version"]["version_number"] == 2
    assert slot_two["current_version"]["text_content"] == "Resume two, updated draft."
    assert [version["version_number"] for version in slot_two["versions"]] == [2, 1]
    assert slots[0]["current_version"] is None
    assert slots[2]["versions"] == []
    assert slots[3]["versions"] == []


def test_four_resume_workflow_replaces_and_restores_only_resume_two(client):
    originals = {}
    for slot_id in range(1, 5):
        response = upload(client, slot_id, f"resume-{slot_id}.pdf", make_pdf(f"Original resume {slot_id}."))
        assert response.status_code == 201
        originals[slot_id] = response.json()

    replacement = upload(client, 2, "resume-2-updated.pdf", make_pdf("Updated resume 2."))
    assert replacement.status_code == 201
    after_replace = client.get("/api/resumes").json()
    for slot_id in (1, 3, 4):
        slot = after_replace[slot_id - 1]
        assert slot["current_version"]["id"] == originals[slot_id]["id"]
        assert slot["current_version"]["text_content"] == f"Original resume {slot_id}."
        assert len(slot["versions"]) == 1
    assert after_replace[1]["current_version"]["text_content"] == "Updated resume 2."

    restored = client.post(f"/api/resumes/2/versions/{originals[2]['id']}/restore")
    assert restored.status_code == 200
    after_restore = client.get("/api/resumes").json()
    assert after_restore[1]["current_version"]["id"] == originals[2]["id"]
    assert after_restore[1]["current_version"]["text_content"] == "Original resume 2."
    for slot_id in (1, 3, 4):
        assert after_restore[slot_id - 1]["current_version"]["id"] == originals[slot_id]["id"]


def test_restore_changes_current_version_without_changing_other_slots(client):
    original = upload(client, 1, "one.pdf", make_pdf("Resume one old." )).json()
    upload(client, 1, "one-new.pdf", make_pdf("Resume one new."))
    other = upload(client, 3, "three.pdf", make_pdf("Resume three." )).json()

    response = client.post(f"/api/resumes/1/versions/{original['id']}/restore")
    assert response.status_code == 200
    slots = client.get("/api/resumes").json()
    assert slots[0]["current_version"]["text_content"] == "Resume one old."
    assert slots[0]["current_version"]["id"] == original["id"]
    assert slots[2]["current_version"]["id"] == other["id"]


def test_text_edits_create_restorable_versions(client):
    original = upload(client, 4, "four.pdf", make_pdf("Original resume text." )).json()
    edit = client.put("/api/resumes/4/content", json={"text": "Improved resume text."})
    assert edit.status_code == 201
    edited = edit.json()
    assert edited["version_number"] == 2
    assert edited["source"] == "edit"
    assert edited["text_content"] == "Improved resume text."

    restored = client.post(f"/api/resumes/4/versions/{original['id']}/restore")
    assert restored.status_code == 200
    assert restored.json()["text_content"] == "Original resume text."
    assert client.get(f"/api/resumes/4/versions/{edited['id']}").json()["text_content"] == "Improved resume text."


def test_rejects_wrong_extension_and_invalid_pdf(client):
    assert upload(client, 1, "resume.docx", b"not a PDF").status_code == 415
    assert upload(client, 1, "resume.pdf", b"not a PDF").status_code == 422
    assert client.get("/api/resumes").json()[0]["versions"] == []
    valid = upload(client, 1, "valid.pdf")
    assert valid.status_code == 201
    assert valid.json()["version_number"] == 1


def test_versions_cannot_be_restored_into_another_slot(client):
    version = upload(client, 1, "one.pdf").json()
    response = client.post(f"/api/resumes/2/versions/{version['id']}/restore")
    assert response.status_code == 404
    assert client.get("/api/resumes").json()[1]["current_version"] is None


def test_rejects_oversized_pdf(client):
    too_large = b"%PDF-1.4\n" + b"x" * (10 * 1024 * 1024)
    response = upload(client, 1, "oversized.pdf", too_large)
    assert response.status_code == 413
    assert client.get("/api/resumes").json()[0]["versions"] == []


def test_rejects_pdf_above_page_limit(client):
    import fitz

    document = fitz.open()
    for _ in range(51):
        document.new_page()
    pdf = document.tobytes()
    document.close()
    response = upload(client, 1, "too-many-pages.pdf", pdf)
    assert response.status_code == 413
    assert client.get("/api/resumes").json()[0]["versions"] == []


def test_rejects_empty_text_edit_and_unknown_slot(client):
    assert client.put("/api/resumes/1/content", json={"text": "   "}).status_code == 422
    assert upload(client, 5, "resume.pdf").status_code == 404


def test_download_returns_original_pdf_bytes(client):
    pdf = make_pdf("Download check.")
    version = upload(client, 2, "download.pdf", pdf).json()
    response = client.get(f"/api/resumes/2/versions/{version['id']}/download")
    assert response.status_code == 200
    assert response.content == pdf
    assert "download.pdf" in response.headers["content-disposition"]


def test_resume_metadata_and_pdf_survive_application_restart(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    database_url = f"sqlite:///{(tmp_path / 'persistent.db').as_posix()}"
    original_pdf = make_pdf("Persisted resume after restart.")
    first_app = create_app(database_url)
    with TestClient(first_app) as first_client:
        uploaded = upload(first_client, 3, "persisted.pdf", original_pdf)
        assert uploaded.status_code == 201
        version_id = uploaded.json()["id"]
    first_app.state.engine.dispose()

    restarted_app = create_app(database_url)
    with TestClient(restarted_app) as restarted_client:
        slot = restarted_client.get("/api/resumes").json()[2]
        assert slot["current_version"]["id"] == version_id
        assert slot["current_version"]["filename"] == "persisted.pdf"
        assert slot["current_version"]["text_content"] == "Persisted resume after restart."
        downloaded = restarted_client.get(f"/api/resumes/3/versions/{version_id}/download")
        assert downloaded.content == original_pdf
    restarted_app.state.engine.dispose()


def test_listing_and_history_queries_do_not_select_pdf_blobs(client):
    upload(client, 1, "one.pdf")
    statements = []

    def record_sql(_connection, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement.lower())

    event.listen(client.app.state.engine, "before_cursor_execute", record_sql)
    try:
        assert client.get("/api/resumes").status_code == 200
        assert client.get("/api/resumes/1/versions").status_code == 200
    finally:
        event.remove(client.app.state.engine, "before_cursor_execute", record_sql)

    version_queries = [statement for statement in statements if "resume_versions" in statement and statement.lstrip().startswith("select")]
    assert version_queries
    assert all("file_data" not in statement for statement in version_queries)


def test_concurrent_uploads_allocate_unique_sequential_version_numbers(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(f"sqlite:///{(tmp_path / 'concurrent.db').as_posix()}")
    with TestClient(app) as concurrent_client:
        pdfs = [make_pdf(f"Concurrent resume {number}.") for number in range(12)]

        def do_upload(item):
            number, pdf = item
            return concurrent_client.post(
                "/api/resumes/2/versions",
                files={"file": (f"resume-{number}.pdf", pdf, "application/pdf")},
            )

        with ThreadPoolExecutor(max_workers=6) as executor:
            responses = list(executor.map(do_upload, enumerate(pdfs)))
        assert all(response.status_code == 201 for response in responses), [response.text for response in responses]
        versions = concurrent_client.get("/api/resumes/2/versions").json()
        assert sorted(version["version_number"] for version in versions) == list(range(1, 13))
        assert len({version["id"] for version in versions}) == 12
    app.state.engine.dispose()

