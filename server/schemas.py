from typing import Literal

from pydantic import BaseModel, Field

Subject = Literal["Matematik", "Fizik", "Kimya", "Biyoloji", "Tarih", "Edebiyat", "Türkçe", "İngilizce", "Coğrafya", "Genel"]
VisualType = Literal["equation", "transform", "factorization", "graph", "text", "list"]
Status = Literal["queued", "processing", "completed", "failed", "cancelled"]
STAGES = (
    "image_analysis", "classification", "solution_planning", "validation",
    "voice_generation", "video_render", "final_validation",
)


class Step(BaseModel):
    title: str
    explanation: str
    visual_type: VisualType
    math: str | None = None  # LaTeX
    narration: str


class SympyCheck(BaseModel):
    expr: str  # sympy ile parse edilebilir, örn "x**2-5*x+6"
    variable: str = "x"
    expected: list[str]  # örn ["2", "3"]


class Verification(BaseModel):
    verified: bool = False
    method: str = ""


class Solution(BaseModel):
    subject: Subject
    topic: str
    question: str
    readable: bool
    confidence: float = Field(ge=0, le=1)
    steps: list[Step] = Field(min_length=1)
    final_answer: str
    ipucu: str | None = None
    sympy_check: SympyCheck | None = None
    verification: Verification = Verification()


class JobCreated(BaseModel):
    job_id: str
    status: Status
    message: str


class JobStatus(BaseModel):
    job_id: str
    status: Status
    stage: str | None = None
    progress: int = 0
    subject: str | None = None
    message: str = ""
