"""Operational truth: health, and the autonomy summary the demo ends on."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_company
from app.db import get_session
from app.models import (
    Amendment,
    Author,
    Company,
    Disposition,
    EngineRun,
    KnowledgeItem,
    Mission,
    Recommendation,
    RevenueEvent,
)
from app.schemas import OpsSummary

router = APIRouter(tags=["ops"])


@router.get("/healthz")
async def healthz(session: AsyncSession = Depends(get_session)) -> dict:
    try:
        await session.execute(select(1))
        db_ok = True
    except SQLAlchemyError:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "db": db_ok}


@router.get("/ops/summary", response_model=OpsSummary)
async def summary(
    company: Company = Depends(current_company),
    session: AsyncSession = Depends(get_session),
) -> OpsSummary:
    """The judging slide.

    `autonomy_ratio` is the number that matters: the share of engine runs no
    human asked for. Manual and chat-triggered runs count against it on purpose —
    a metric that cannot go down is not evidence.
    """
    mission_ids = (
        select(Mission.id).where(Mission.company_id == company.id).scalar_subquery()
    )

    runs_total = await _count(
        session, select(func.count()).select_from(EngineRun).where(
            EngineRun.mission_id.in_(mission_ids)
        )
    )
    runs_unattended = await _count(
        session, select(func.count()).select_from(EngineRun).where(
            EngineRun.mission_id.in_(mission_ids), EngineRun.unattended.is_(True)
        )
    )

    async def amendments(author: Author) -> int:
        return await _count(
            session, select(func.count()).select_from(Amendment).where(
                Amendment.mission_id.in_(mission_ids), Amendment.author == author
            )
        )

    run_ids = (
        select(EngineRun.id)
        .where(EngineRun.mission_id.in_(mission_ids))
        .scalar_subquery()
    )

    async def recs(disposition: Disposition) -> int:
        return await _count(
            session, select(func.count()).select_from(Recommendation).where(
                Recommendation.run_id.in_(run_ids),
                Recommendation.disposition == disposition,
            )
        )

    knowledge = await _count(
        session, select(func.count()).select_from(KnowledgeItem).where(
            KnowledgeItem.company_id == company.id
        )
    )
    revenue = await session.execute(
        select(func.coalesce(func.sum(RevenueEvent.amount_cents), 0)).where(
            RevenueEvent.company_id == company.id
        )
    )

    return OpsSummary(
        company_id=company.id,
        runs_total=runs_total,
        runs_unattended=runs_unattended,
        human_messages=await amendments(Author.human),
        agent_messages=await amendments(Author.agent),
        recommendations_surfaced=await recs(Disposition.surfaced),
        recommendations_watchlist=await recs(Disposition.watchlist),
        recommendations_dropped=await recs(Disposition.dropped),
        knowledge_items=knowledge,
        revenue_cents=int(revenue.scalar_one() or 0),
        autonomy_ratio=round(runs_unattended / runs_total, 3) if runs_total else 0.0,
    )


async def _count(session: AsyncSession, stmt) -> int:
    result = await session.execute(stmt)
    return int(result.scalar_one() or 0)
