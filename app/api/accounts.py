"""Signup, login, and the taxonomy the signup form is built from."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import taxonomy
from app.api.deps import current_company
from app.db import get_session
from app.models import Company
from app.schemas import CompanyOut, SignupRequest

router = APIRouter(tags=["accounts"])


@router.get("/taxonomy")
async def get_taxonomy() -> dict:
    """Drives both signup dropdowns. The second populates from the first."""
    return {
        "categories": taxonomy.categories(),
        "subcategories": {
            key: taxonomy.subcategories(key) for key in taxonomy.TAXONOMY
        },
    }


@router.post("/signup", response_model=CompanyOut, status_code=201)
async def signup(
    payload: SignupRequest, session: AsyncSession = Depends(get_session)
) -> Company:
    existing = await session.execute(
        select(Company).where(Company.email == payload.email)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "email already registered")

    company = Company(
        email=payload.email,
        owner_name=payload.owner_name,
        name=payload.company_name,
        url=payload.url,
        category=payload.category,
        subcategory=payload.subcategory,
        bio=payload.bio,
        mission=payload.mission,
        competitors=payload.competitors,
    )
    session.add(company)
    await session.commit()
    await session.refresh(company)
    return company


@router.post("/login", response_model=CompanyOut)
async def login(email: str, session: AsyncSession = Depends(get_session)) -> Company:
    """Email-only login. See app/api/deps.py for why this is acceptable here."""
    rows = await session.execute(select(Company).where(Company.email == email))
    company = rows.scalar_one_or_none()
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no account for that email")
    return company


@router.get("/me", response_model=CompanyOut)
async def me(company: Company = Depends(current_company)) -> Company:
    return company
