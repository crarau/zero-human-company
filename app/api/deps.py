"""Shared dependencies.

Auth is deliberately hackathon-grade: the client sends the company id in a
header. There is no password and no session. Swap in real auth before this
touches a real customer — but do not spend demo hours on it, because no judge
scores login.
"""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Company, Mission


async def current_company(
    x_company_id: str = Header(..., alias="X-Company-Id"),
    session: AsyncSession = Depends(get_session),
) -> Company:
    company = await session.get(Company, x_company_id)
    if company is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "unknown company")
    return company


async def owned_mission(
    mission_id: str,
    company: Company = Depends(current_company),
    session: AsyncSession = Depends(get_session),
) -> Mission:
    mission = await session.get(Mission, mission_id)
    if mission is None or mission.company_id != company.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "mission not found")
    return mission
