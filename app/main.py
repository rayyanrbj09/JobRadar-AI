"""FastAPI application entry point."""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request
from sqlalchemy.orm import sessionmaker

from app.database import Base, make_engine, upgrade_resume_slot_counter
from app.models import JobDescription, ResumeSlot
from app.routers.resumes import router as resumes_router
from app.routers.job_descriptions import router as job_descriptions_router
from app.services.resumes import SLOT_LABELS

APP_DIR = Path(__file__).resolve().parent


def create_app(database_url: str | None = None) -> FastAPI:
    resolved_url = database_url or os.getenv("JOBRADAR_DATABASE_URL", "sqlite:///./instance/jobradar.db")
    if resolved_url.startswith("sqlite:////"):
        Path(resolved_url.removeprefix("sqlite:////")).parent.mkdir(parents=True, exist_ok=True)
    elif resolved_url.startswith("sqlite:///./"):
        Path(resolved_url.removeprefix("sqlite:///./")).parent.mkdir(parents=True, exist_ok=True)

    engine = make_engine(resolved_url)
    Base.metadata.create_all(engine)
    upgrade_resume_slot_counter(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    with session_factory() as session:
        for slot_id, label in SLOT_LABELS.items():
            if session.get(ResumeSlot, slot_id) is None:
                session.add(ResumeSlot(id=slot_id, label=label))
        session.commit()

    application = FastAPI(title="JobRadar AI", version="0.2.0")
    application.state.engine = engine
    application.state.session_factory = session_factory
    application.include_router(resumes_router)
    application.include_router(job_descriptions_router)
    application.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=APP_DIR / "templates")

    @application.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request=request, name="index.html", context={})

    @application.get("/job-descriptions", response_class=HTMLResponse, include_in_schema=False)
    def job_descriptions_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(request=request, name="job_descriptions.html", context={})

    @application.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return application


app = create_app()

