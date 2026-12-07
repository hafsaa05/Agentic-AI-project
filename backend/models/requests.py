"""Pydantic request models for Clarimind API."""

from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field


class SignupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=4)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1)


class GoogleLoginRequest(BaseModel):
    credential: str = Field(..., min_length=1, max_length=4096)


class LessonRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=200)
    name: str = Field(..., min_length=1, max_length=50)
    age_group: Literal["1-5", "6-10", "10-18", "18-25", "18-40", "40-60", "60+"] = Field(default="18-25")
    difficulty: Literal["beginner", "intermediate", "advanced"] = Field(default="beginner")
    # "max" is the fidelity tier: same breadth as "detailed", but the board is
    # allowed 3D glyphs and a bigger diagram budget. See LENGTH_INSTRUCTIONS.
    length: Literal["micro", "short", "detailed", "max"] = Field(default="detailed")
    recaptcha_token: str = Field(default="")
    language: Literal["english", "urdu"] = Field(default="english")
    # False = teaching-only: skip the quiz agent and spend that budget on depth.
    include_quiz: bool = Field(default=True)
    # OPT-IN. Research is by far the most expensive stage (a grounded run costs
    # ~150k input tokens against the lesson call's ~5k) and it also moves the
    # whole request to the premium model, so an unspecified request gets the
    # cheap ungrounded path. See generate_lesson's research step and
    # resolve_claude_model.
    web_search: bool = Field(default=False)


class SaveHistoryRequest(BaseModel):
    session_id: str
    topic: str
    language: str = "english"
    transcript: list = Field(default_factory=list)
    quiz_results: Optional[dict] = None
    canvas_steps: Optional[list] = None


class ReplayStartRequest(BaseModel):
    recording_id: str = Field(..., min_length=8, max_length=80)
    session_id: str = Field(..., min_length=1, max_length=80)
    topic: str = Field(default="", max_length=300)
    language: str = Field(default="english", max_length=20)
    mime: str = Field(default="", max_length=80)
    learner_name: str = Field(default="", max_length=80)
    request_id: str = Field(default="", max_length=80)
    lesson: dict = Field(default_factory=dict)


class ReplayEventsRequest(BaseModel):
    recording_id: str = Field(..., min_length=8, max_length=80)
    events: list = Field(default_factory=list)


class ReplayFinalizeRequest(BaseModel):
    recording_id: str = Field(..., min_length=8, max_length=80)
    duration: float = 0.0
    reason: str = Field(default="completed", max_length=40)
