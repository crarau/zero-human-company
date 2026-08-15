"""Missions: what the company wants to push right now."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_company, owned_mission
from app.db import SessionLocal, get_session
from app.engine import pipeline
from app.models import Company, Mission
from app.schemas import MissionOut, MissionRequest, RunOut

router = APIRouter(prefix="/missions", tags=["missions"])


@router.post("", response_model=MissionOut, status_code=201)
async def create_mission(
    payload: MissionRequest,
    background: BackgroundTasks,
    company: Company = Depends(current_company),
    session: AsyncSession = Depends(get_session),
) -> Mission:
    """Create a mission and kick off the first engine run immediately.

    The owner should see the engine working before they have decided whether
    they trust it, so the first run does not wait for the scheduler tick.
    """
    mission = Mission(
        company_id=company.id,
        product=payload.product,
        product_details=payload.product_details,
        push_intensity=payload.push_intensity,
        target_competitors=payload.target_competitors,
        goal=payload.goal,
    )
    session.add(mission)
    await session.commit()
    await session.refresh(mission)

    background.add_task(_run_in_background, mission.id, company.id, "signup")
    return mission


@router.get("", response_model=list[MissionOut])
async def list_missions(
    company: Company = Depends(current_company),
    session: AsyncSession = Depends(get_session),
) -> list[Mission]:
    rows = await session.execute(
        select(Mission)
        .where(Mission.company_id == company.id)
        .order_by(Mission.created_at.desc())
    )
    return list(rows.scalars().all())


@router.post("/{mission_id}/run", response_model=RunOut)
async def trigger_run(
    mission: Mission = Depends(owned_mission),
    company: Company = Depends(current_company),
    session: AsyncSession = Depends(get_session),
):
    """Force a run now. Recorded as attended, which keeps the autonomy ratio honest."""
    return await pipeline.run_engine(
        session, mission, company, unattended=False, trigger="manual"
    )


async def _run_in_background(mission_id: str, company_id: str, trigger: str) -> None:
    """Own session — the request's session is closed by the time this runs."""
    async with SessionLocal() as session:
        mission = await session.get(Mission, mission_id)
        company = await session.get(Company, company_id)
        if mission and company:
            await pipeline.run_engine(
                session, mission, company, unattended=True, trigger=trigger
            )
