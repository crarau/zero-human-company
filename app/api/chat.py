"""The right-hand chat: the owner's amendment channel."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_company, owned_mission
from app.db import get_session
from app.engine import amend
from app.models import Amendment, Company, Mission
from app.schemas import AmendmentOut, AmendmentRequest, ChatReply

router = APIRouter(prefix="/missions/{mission_id}/chat", tags=["chat"])


@router.get("", response_model=list[AmendmentOut])
async def history(
    mission: Mission = Depends(owned_mission),
    session: AsyncSession = Depends(get_session),
) -> list[Amendment]:
    rows = await session.execute(
        select(Amendment)
        .where(Amendment.mission_id == mission.id)
        .order_by(Amendment.created_at.asc())
    )
    return list(rows.scalars().all())


@router.post("", response_model=ChatReply)
async def send(
    payload: AmendmentRequest,
    mission: Mission = Depends(owned_mission),
    company: Company = Depends(current_company),
    session: AsyncSession = Depends(get_session),
) -> ChatReply:
    """One message in, the agent's reply plus any revised recommendations out.

    'Give me more' re-runs the engine here rather than queueing it, because the
    owner is watching. Everything else in the system is unattended.
    """
    human, agent, revised = await amend.handle(
        session,
        company,
        mission,
        payload.body,
        recommendation_id=payload.recommendation_id,
    )
    return ChatReply(
        human_message=AmendmentOut.model_validate(human),
        agent_message=AmendmentOut.model_validate(agent),
        revised=[r for r in revised],  # type: ignore[misc]
    )
