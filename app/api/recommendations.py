"""Recommendations and run history — what the main panel renders."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import owned_mission
from app.db import get_session
from app.models import Disposition, EngineRun, Mission, Recommendation
from app.schemas import RecommendationOut, RunOut

router = APIRouter(prefix="/missions/{mission_id}", tags=["recommendations"])


@router.get("/recommendations", response_model=list[RecommendationOut])
async def list_recommendations(
    disposition: Disposition = Query(
        default=Disposition.surfaced,
        description="surfaced (default), watchlist, or dropped. "
        "Pass dropped to audit what the engine cut and why.",
    ),
    include_superseded: bool = Query(
        default=False, description="Include versions replaced by an amendment."
    ),
    mission: Mission = Depends(owned_mission),
    session: AsyncSession = Depends(get_session),
) -> list[Recommendation]:
    stmt = (
        select(Recommendation)
        .join(EngineRun, Recommendation.run_id == EngineRun.id)
        .where(
            EngineRun.mission_id == mission.id,
            Recommendation.disposition == disposition,
        )
        .order_by(Recommendation.score.desc(), Recommendation.created_at.desc())
    )
    if not include_superseded:
        stmt = stmt.where(Recommendation.superseded_by.is_(None))

    rows = await session.execute(stmt)
    return list(rows.scalars().all())


@router.get("/runs", response_model=list[RunOut])
async def list_runs(
    mission: Mission = Depends(owned_mission),
    session: AsyncSession = Depends(get_session),
) -> list[EngineRun]:
    rows = await session.execute(
        select(EngineRun)
        .where(EngineRun.mission_id == mission.id)
        .order_by(EngineRun.started_at.desc())
    )
    return list(rows.scalars().all())
