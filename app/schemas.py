"""API input schemas and shared limits."""

from pydantic import BaseModel, Field

MAX_EDIT_TEXT_CHARS = 100_000
MAX_JOB_DESCRIPTION_CHARS = 200_000


class ResumeTextUpdate(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_EDIT_TEXT_CHARS)


class JobDescriptionSubmission(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_JOB_DESCRIPTION_CHARS)

