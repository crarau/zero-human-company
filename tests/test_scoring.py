import pytest

from app.engine import scoring
from app.models import Company, Disposition, KnowledgeItem, Mission


@pytest.fixture
def fixtures(company_factory, mission_factory):
    company: Company = company_factory()
    company.id = "c1"
    mission: Mission = mission_factory("c1")
    mission.id = "m1"
    item = KnowledgeItem(
        id="k1",
        company_id="c1",
        actor="competitor_ads",
        kind="ad",
        title="Blizzard preorder ad",
        source_url="https://ads.example/blizzard",
        content="Preorder ad copy leaning on a delivery-date guarantee." * 20,
    )
    return company, mission, item


def _payload(**scores):
    base = dict(
        relevance=5, specificity=5, actionability=5, differentiation=5, evidence=5
    )
    base.update(scores)
    return {
        "headline": "Lead with a ship-date guarantee",
        "what_they_did": "Blizzard fronted a November delivery date.",
        "clever_move": "Converting preorder anxiety into a commitment device.",
        "remix_for_you": "Guarantee Ridgeline 92 delivery before first chairlift.",
        "artifact_url": "https://ads.example/blizzard/creative",
        "draft_copy": "On snow by opening day, or your money back.",
        "channel": "meta",
        "scores": base,
        "drop_reason": None,
    }


def _patch(monkeypatch, payload):
    async def fake(*args, **kwargs):
        if isinstance(payload, Exception):
            raise payload
        return payload

    monkeypatch.setattr(scoring.llm, "complete_json", fake)


@pytest.mark.asyncio
async def test_high_score_is_surfaced(monkeypatch, fixtures):
    company, mission, item = fixtures
    _patch(monkeypatch, _payload())

    rec = await scoring.score_item(company, mission, item, "run1")

    assert rec.disposition is Disposition.surfaced
    assert rec.score == 5.0
    assert rec.source_url == item.source_url
    assert rec.channel == "meta"


@pytest.mark.asyncio
async def test_middling_score_lands_on_watchlist(monkeypatch, fixtures):
    company, mission, item = fixtures
    _patch(monkeypatch, _payload(specificity=3, actionability=3, differentiation=3))

    rec = await scoring.score_item(company, mission, item, "run1")

    assert rec.disposition is Disposition.watchlist
    assert scoring.get_settings().watchlist_threshold <= rec.score
    assert rec.score < scoring.get_settings().surface_threshold


@pytest.mark.asyncio
async def test_low_score_is_dropped_with_a_reason(monkeypatch, fixtures):
    company, mission, item = fixtures
    _patch(
        monkeypatch,
        _payload(relevance=1, specificity=1, actionability=1, differentiation=1),
    )

    rec = await scoring.score_item(company, mission, item, "run1")

    assert rec.disposition is Disposition.dropped
    assert "below watchlist threshold" in rec.drop_reason


@pytest.mark.asyncio
async def test_ungrounded_recommendation_is_dropped_despite_high_scores(
    monkeypatch, fixtures
):
    """Evidence is a gate, not an averaged dimension."""
    company, mission, item = fixtures
    _patch(monkeypatch, _payload(evidence=1))

    rec = await scoring.score_item(company, mission, item, "run1")

    assert rec.disposition is Disposition.dropped
    assert rec.drop_reason == "not grounded in the source material"


@pytest.mark.asyncio
async def test_model_supplied_drop_reason_is_honoured(monkeypatch, fixtures):
    company, mission, item = fixtures
    payload = _payload()
    payload["drop_reason"] = "source is vendor marketing, not a real campaign"
    _patch(monkeypatch, payload)

    rec = await scoring.score_item(company, mission, item, "run1")

    assert rec.disposition is Disposition.dropped
    assert "vendor marketing" in rec.drop_reason


@pytest.mark.asyncio
async def test_llm_failure_drops_the_item_instead_of_killing_the_run(
    monkeypatch, fixtures
):
    company, mission, item = fixtures
    _patch(monkeypatch, RuntimeError("upstream 503"))

    rec = await scoring.score_item(company, mission, item, "run1")

    assert rec.disposition is Disposition.dropped
    assert "upstream 503" in rec.drop_reason


@pytest.mark.asyncio
async def test_scores_are_clamped(monkeypatch, fixtures):
    company, mission, item = fixtures
    _patch(monkeypatch, _payload(relevance=99, specificity="nonsense"))

    rec = await scoring.score_item(company, mission, item, "run1")

    assert rec.score_breakdown["relevance"] == 5.0
    assert rec.score_breakdown["specificity"] == 0.0
