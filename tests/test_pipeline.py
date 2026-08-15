"""End-to-end engine run with the network stubbed out.

Proves the thing the demo depends on: an unattended run persists its counts,
its knowledge, and its recommendations — and a second run finds nothing new
because dedup works.
"""

import pytest

from app.engine import actors, knowledge_base, pipeline, scoring
from app.models import Disposition, KnowledgeItem, RunStatus


def _candidates():
    return [
        actors.Candidate(
            actor="competitor_ads",
            kind="ad",
            title="Blizzard preorder ad",
            source_url="https://ads.example/blizzard",
            content="Ship-date guarantee copy. " * 30,
        ),
        actors.Candidate(
            actor="market_signal",
            kind="signal",
            title="Dead link",
            source_url="https://gone.example/404",
            content="tiny",
        ),
    ]


@pytest.fixture
def stub_network(monkeypatch):
    async def fake_gather(company, mission, *, limit):
        return _candidates()

    async def fake_scrape(url, *, timeout=30):
        return None  # the thin candidate fails verification

    async def fake_score(company, mission, item, run_id):
        from app.models import Recommendation

        return Recommendation(
            run_id=run_id,
            knowledge_item_id=item.id,
            headline="Lead with a ship-date guarantee",
            what_they_did="Blizzard fronted a November delivery date.",
            clever_move="Preorder anxiety as a commitment device.",
            remix_for_you="Guarantee delivery before first chairlift.",
            source_url=item.source_url,
            score=4.8,
            score_breakdown={"evidence": 5},
            disposition=Disposition.surfaced,
        )

    monkeypatch.setattr(actors, "gather_all", fake_gather)
    monkeypatch.setattr(knowledge_base.apify_client, "scrape_page", fake_scrape)
    monkeypatch.setattr(scoring, "score_item", fake_score)


@pytest.mark.asyncio
async def test_unattended_run_persists_everything(
    session, company_factory, mission_factory, stub_network
):
    company = company_factory()
    session.add(company)
    await session.flush()
    mission = mission_factory(company.id)
    session.add(mission)
    await session.commit()

    run = await pipeline.run_engine(session, mission, company)

    assert run.status is RunStatus.complete
    assert run.unattended is True
    assert run.trigger == "scheduler"
    assert run.candidates_found == 2
    assert run.candidates_verified == 1
    assert run.candidates_dropped == 1  # the dead link never becomes knowledge

    await session.refresh(run, ["recommendations"])
    assert len(run.recommendations) == 1
    assert run.recommendations[0].disposition is Disposition.surfaced


@pytest.mark.asyncio
async def test_second_run_dedups_against_the_knowledge_base(
    session, company_factory, mission_factory, stub_network
):
    company = company_factory()
    session.add(company)
    await session.flush()
    mission = mission_factory(company.id)
    session.add(mission)
    await session.commit()

    await pipeline.run_engine(session, mission, company)
    second = await pipeline.run_engine(session, mission, company)

    assert second.candidates_found == 2
    assert second.candidates_verified == 0  # both already known
    known = await knowledge_base.existing_urls(session, company.id)
    assert known == {"https://ads.example/blizzard"}


@pytest.mark.asyncio
async def test_actor_failure_does_not_fail_the_run(
    session, company_factory, mission_factory, monkeypatch
):
    """One broken scraper costs its own results, nothing more."""

    async def boom(company, mission, limit):
        raise RuntimeError("apify down")

    async def fine(company, mission, limit):
        return [
            actors.Candidate(
                actor="own_site",
                kind="own_site",
                title="own site",
                source_url="https://peakskis.example",
                content="z" * 500,
            )
        ]

    monkeypatch.setattr(actors, "ACTORS", {"broken": boom, "own_site": fine})

    async def fake_score(company, mission, item, run_id):
        from app.models import Recommendation

        return Recommendation(
            run_id=run_id,
            headline="ok",
            what_they_did="",
            clever_move="",
            remix_for_you="",
            source_url=item.source_url,
            score=4.9,
            disposition=Disposition.surfaced,
        )

    monkeypatch.setattr(scoring, "score_item", fake_score)

    company = company_factory()
    session.add(company)
    await session.flush()
    mission = mission_factory(company.id)
    session.add(mission)
    await session.commit()

    run = await pipeline.run_engine(session, mission, company)

    assert run.status is RunStatus.complete
    assert run.candidates_found == 1


@pytest.mark.asyncio
async def test_knowledge_item_is_marked_verified(
    session, company_factory, mission_factory, stub_network
):
    company = company_factory()
    session.add(company)
    await session.flush()
    mission = mission_factory(company.id)
    session.add(mission)
    await session.commit()

    await pipeline.run_engine(session, mission, company)

    from sqlalchemy import select

    rows = await session.execute(
        select(KnowledgeItem).where(KnowledgeItem.company_id == company.id)
    )
    items = list(rows.scalars().all())
    assert len(items) == 1
    assert items[0].verified is True
    assert items[0].verified_at is not None
