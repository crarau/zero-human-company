"""Domain model.

The shape follows the product: an owner signs up a Company, declares a Mission
(the product they want to push today), and the engine produces Recommendations
grounded in verified KnowledgeItems. Amendments are the human's only input
channel after signup, and every one of them is recorded so the demo can show how
little of the output a human actually authored.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class RunStatus(str, enum.Enum):
    pending = "pending"
    gathering = "gathering"
    verifying = "verifying"
    scoring = "scoring"
    complete = "complete"
    failed = "failed"


class Disposition(str, enum.Enum):
    """What the scoring stage decided to do with a candidate."""

    surfaced = "surfaced"
    watchlist = "watchlist"
    dropped = "dropped"


class Author(str, enum.Enum):
    agent = "agent"
    human = "human"


class Company(Base):
    """Everything captured at signup. This is the root of the knowledge base."""

    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    # Identity
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    owner_name: Mapped[str] = mapped_column(String(200))
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(500))

    # Positioning
    category: Mapped[str] = mapped_column(String(64))
    subcategory: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bio: Mapped[str] = mapped_column(Text)
    mission: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Optional: who they want benchmarked against. Free text, one per entry.
    competitors: Mapped[list] = mapped_column(JSON, default=list)

    missions: Mapped[list[Mission]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    knowledge: Mapped[list[KnowledgeItem]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


class Mission(Base):
    """A one-shot mission: the product being pushed right now, and how hard.

    Deliberately separate from Company. The company's mission is durable; today's
    push is not, and the engine should be able to run several of these against
    the same knowledge base.
    """

    __tablename__ = "missions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)

    product: Mapped[str] = mapped_column(String(300))
    product_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 1 = gentle awareness, 5 = aggressive direct-response push.
    push_intensity: Mapped[int] = mapped_column(Integer, default=3)
    # Who to go against in the analysis for this specific push.
    target_competitors: Mapped[list] = mapped_column(JSON, default=list)
    goal: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    company: Mapped[Company] = relationship(back_populates="missions")
    runs: Mapped[list[EngineRun]] = relationship(
        back_populates="mission", cascade="all, delete-orphan"
    )


class KnowledgeItem(Base):
    """One verified piece of external context: an ad, a competitor page, a signal.

    Unique on (company_id, source_url) so re-running an actor does not re-pay for
    content the knowledge base already holds. That dedup is the whole reason the
    engine gets cheaper the second time a company runs it.
    """

    __tablename__ = "knowledge_items"
    __table_args__ = (UniqueConstraint("company_id", "source_url", name="uq_kb_source"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), index=True)

    actor: Mapped[str] = mapped_column(String(64))  # which actor found it
    kind: Mapped[str] = mapped_column(String(64))  # ad | landing_page | signal | own_site
    title: Mapped[str] = mapped_column(String(500))
    source_url: Mapped[str] = mapped_column(String(1000))
    content: Mapped[str] = mapped_column(Text)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)

    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    company: Mapped[Company] = relationship(back_populates="knowledge")


class EngineRun(Base):
    """One unattended pass of the recommendation engine."""

    __tablename__ = "engine_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    mission_id: Mapped[str] = mapped_column(ForeignKey("missions.id"), index=True)

    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus, native_enum=False), default=RunStatus.pending
    )
    # Was this tick triggered by the scheduler (True) or a human (False)?
    unattended: Mapped[bool] = mapped_column(Boolean, default=True)
    trigger: Mapped[str] = mapped_column(String(64), default="scheduler")

    candidates_found: Mapped[int] = mapped_column(Integer, default=0)
    candidates_verified: Mapped[int] = mapped_column(Integer, default=0)
    candidates_dropped: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    mission: Mapped[Mission] = relationship(back_populates="runs")
    recommendations: Mapped[list[Recommendation]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class Recommendation(Base):
    """A scored ad recommendation, always traceable to a verified source.

    The A-E fields mirror the prism eval schema: what was built, the clever move,
    the remix for this company, the artifact, the source. A recommendation with
    no source_url does not ship.
    """

    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    run_id: Mapped[str] = mapped_column(ForeignKey("engine_runs.id"), index=True)
    knowledge_item_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_items.id"), nullable=True
    )

    headline: Mapped[str] = mapped_column(String(300))
    what_they_did: Mapped[str] = mapped_column(Text)  # A
    clever_move: Mapped[str] = mapped_column(Text)  # B
    remix_for_you: Mapped[str] = mapped_column(Text)  # C
    artifact_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)  # D
    source_url: Mapped[str] = mapped_column(String(1000))  # E

    # Draft copy the owner can ship or amend.
    draft_copy: Mapped[str | None] = mapped_column(Text, nullable=True)
    channel: Mapped[str | None] = mapped_column(String(64), nullable=True)

    score: Mapped[float] = mapped_column(Float, default=0.0)
    score_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    disposition: Mapped[Disposition] = mapped_column(
        Enum(Disposition, native_enum=False), default=Disposition.dropped
    )
    drop_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Set when an amendment produced a revised version of this recommendation.
    superseded_by: Mapped[str | None] = mapped_column(String(36), nullable=True)

    run: Mapped[EngineRun] = relationship(back_populates="recommendations")


class Amendment(Base):
    """A message in the right-hand chat.

    This is the human's entire surface area post-signup. Every entry is stamped
    with the author so /ops/summary can honestly report the human:agent ratio.
    """

    __tablename__ = "amendments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    mission_id: Mapped[str] = mapped_column(ForeignKey("missions.id"), index=True)
    recommendation_id: Mapped[str | None] = mapped_column(
        ForeignKey("recommendations.id"), nullable=True
    )

    author: Mapped[Author] = mapped_column(Enum(Author, native_enum=False))
    body: Mapped[str] = mapped_column(Text)
    # Set on agent replies that were produced in response to a human message.
    in_reply_to: Mapped[str | None] = mapped_column(String(36), nullable=True)
    # True when this amendment caused the engine to re-run or revise output.
    applied: Mapped[bool] = mapped_column(Boolean, default=False)


class RevenueEvent(Base):
    """Reconciled Stripe activity. The hackathon's revenue proof.

    Only written by the webhook handler after signature verification, never by
    the agent directly, so a faked payment cannot enter the ledger.
    """

    __tablename__ = "revenue_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    company_id: Mapped[str | None] = mapped_column(
        ForeignKey("companies.id"), nullable=True, index=True
    )

    stripe_event_id: Mapped[str] = mapped_column(String(128), unique=True)
    event_type: Mapped[str] = mapped_column(String(128))
    amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(8), default="usd")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
