"""Request/response contracts. These are what the Lovable frontend binds to."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app import taxonomy


class SignupRequest(BaseModel):
    """The signup form, field for field."""

    email: EmailStr
    owner_name: str = Field(min_length=1, max_length=200)
    company_name: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=4, max_length=500)
    category: str
    subcategory: str | None = None
    bio: str = Field(min_length=1, description="Free text. What the company does.")
    mission: str | None = Field(
        default=None, description="The durable mission of the business."
    )
    competitors: list[str] = Field(
        default_factory=list, description="Who to benchmark against."
    )

    @field_validator("url")
    @classmethod
    def _normalize_url(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith(("http://", "https://")):
            v = f"https://{v}"
        return v

    @field_validator("subcategory")
    @classmethod
    def _check_taxonomy(cls, v: str | None, info) -> str | None:
        category = info.data.get("category")
        if category and not taxonomy.is_valid(category, v):
            raise ValueError(f"invalid category/subcategory pair: {category}/{v}")
        return v

    @field_validator("category")
    @classmethod
    def _check_category(cls, v: str) -> str:
        if v not in taxonomy.TAXONOMY:
            raise ValueError(f"unknown category: {v}")
        return v


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    owner_name: str
    name: str
    url: str
    category: str
    subcategory: str | None
    bio: str
    mission: str | None
    competitors: list[str]
    created_at: datetime


class MissionRequest(BaseModel):
    """One-shot mission: what are we pushing today, and how hard."""

    product: str = Field(min_length=1, max_length=300)
    product_details: str | None = None
    push_intensity: int = Field(default=3, ge=1, le=5)
    target_competitors: list[str] = Field(default_factory=list)
    goal: str | None = None


class MissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    company_id: str
    product: str
    product_details: str | None
    push_intensity: int
    target_competitors: list[str]
    goal: str | None
    active: bool
    created_at: datetime


class RecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    headline: str
    what_they_did: str
    clever_move: str
    remix_for_you: str
    artifact_url: str | None
    source_url: str
    draft_copy: str | None
    channel: str | None
    score: float
    score_breakdown: dict
    disposition: str
    superseded_by: str | None
    created_at: datetime


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    mission_id: str
    status: str
    unattended: bool
    trigger: str
    candidates_found: int
    candidates_verified: int
    candidates_dropped: int
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class AmendmentRequest(BaseModel):
    """A message typed into the right-hand chat."""

    body: str = Field(min_length=1)
    recommendation_id: str | None = Field(
        default=None, description="Set to amend one recommendation rather than the run."
    )


class AmendmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    mission_id: str
    recommendation_id: str | None
    author: str
    body: str
    in_reply_to: str | None
    applied: bool
    created_at: datetime


class ChatReply(BaseModel):
    """What the chat endpoint returns: the agent's reply plus anything it revised."""

    human_message: AmendmentOut
    agent_message: AmendmentOut
    revised: list[RecommendationOut] = Field(default_factory=list)


class OpsSummary(BaseModel):
    """The judging slide, as an endpoint."""

    company_id: str
    runs_total: int
    runs_unattended: int
    human_messages: int
    agent_messages: int
    recommendations_surfaced: int
    recommendations_watchlist: int
    recommendations_dropped: int
    knowledge_items: int
    revenue_cents: int
    autonomy_ratio: float = Field(
        description="Share of engine runs with no human trigger. 1.0 = fully unattended."
    )
