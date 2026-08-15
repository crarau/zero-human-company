"""Test fixtures.

The suite runs against a throwaway SQLite file rather than Postgres so it works
on a laptop with no Docker running — which, at 2 AM in a hackathon, is the only
kind of test suite anyone actually runs.

Environment is set before any app import so `get_settings()` caches the test
values.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="zhc-test-"))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP / 'test.db'}"
os.environ["ANTHROPIC_API_KEY"] = "test-key"
os.environ["STRIPE_SECRET_KEY"] = "sk_test_dummy"
os.environ["STRIPE_WEBHOOK_SECRET"] = "whsec_dummy"

pytest_plugins = ("pytest_asyncio",)


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def session():
    from app.db import SessionLocal, engine, init_db
    from app.db import Base  # noqa: F401

    await init_db()
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
def company_factory():
    from app.models import Company

    def _make(**overrides):
        defaults = dict(
            email="owner@example.com",
            owner_name="Test Owner",
            name="Peak Skis",
            url="https://peakskis.example",
            category="consumer_products",
            subcategory="outdoor_sports",
            bio="We make all-mountain skis for weekend skiers.",
            mission="Get more people onto good skis.",
            competitors=["Blizzard", "Nordica"],
        )
        defaults.update(overrides)
        return Company(**defaults)

    return _make


@pytest.fixture
def mission_factory():
    from app.models import Mission

    def _make(company_id: str, **overrides):
        defaults = dict(
            company_id=company_id,
            product="Ridgeline 92 all-mountain ski",
            product_details="Early-season preorder, ships November.",
            push_intensity=4,
            target_competitors=["Blizzard"],
            goal="200 preorders",
        )
        defaults.update(overrides)
        return Mission(**defaults)

    return _make
