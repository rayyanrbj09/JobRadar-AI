# JobRadar AI — Resume Management and Job Description Intelligence

Phase 1 provides four separate resume profiles with PDF upload, replacement, text editing, version history, and restoration. Phase 2 adds JD text/PDF/TXT submission, conservative extraction of stated job details, and a persistent Job Description Library. Job scraping and resume matching are not included.

## Proposed structure

```text
app/
  main.py                 FastAPI app and startup setup
  database.py             SQLAlchemy engine and sessions
  models.py               Resume slots and immutable versions
  schemas.py              Request validation
  routers/resumes.py      Resume API endpoints
  routers/job_descriptions.py  JD submission and library API endpoints
  services/resumes.py     PDF validation, extraction, and version operations
  services/job_descriptions.py  JD file extraction and structured field parsing
  templates/index.html    Resume library page
  templates/job_descriptions.html  JD submission and library page
  static/app.css          Page styles
  static/app.js           Browser interactions
  static/job_descriptions.js  JD page interactions
tests/                    API and isolation tests
instance/                 Local SQLite database (created at runtime; ignored by Git)
```

## Requirements

- Python 3.11 or newer
- Dependencies in `requirements.txt`

## Run locally

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The app creates `instance/jobradar.db` on first run. Resume PDF bytes and extracted text are kept in that local SQLite database; `instance/` and database files are ignored by Git.

Open [http://127.0.0.1:8000/job-descriptions](http://127.0.0.1:8000/job-descriptions) to submit and browse saved job descriptions.

To put the database elsewhere, set `JOBRADAR_DATABASE_URL` to a SQLAlchemy URL, for example `sqlite:///./instance/jobradar.db`.

## Test

```powershell
python -m pytest
```

The tests create temporary databases and PDFs. They cover four-slot initialization, upload and replacement, per-slot isolation, editing, history, restoration, validation, cross-slot restore rejection, PDF download, JD text and file extraction, storage, incomplete metadata, invalid file rejection, viewing, deletion, and persistence across application restart.

## Resume behavior

- Each of the four numbered slots has its own version sequence. Uploading or editing one slot does not alter another.
- Replacing a PDF creates a new immutable version and makes it current for that slot.
- Saving edited text creates a text version; existing uploaded PDF versions remain available in history.
- Restoring an earlier version switches the current version pointer for that slot and leaves its history intact.
- PDF uploads are limited to 10 MB and 50 pages. Password-protected or malformed PDFs are rejected. PDFs without selectable text are still stored and can be downloaded, but their text editor starts empty.
- The database is local and is not encrypted by the app. Keep the machine account and local database protected appropriately.

## Job description behavior

- Paste text or upload a PDF/TXT file up to 10 MB. PDF extraction is limited to 100 pages; TXT uploads must be UTF-8.
- Saved JDs keep their cleaned text and uploaded file bytes in SQLite, alongside extracted fields.
- Fields are filled only when explicit labels, section headings, or recognizable statements are present. Missing details remain empty; skills are listed only when found under required or preferred sections.
- Each saved description can be viewed and deleted from the Job Description Library.

