import pytest

from app.engine import knowledge_base
from app.engine.actors import Candidate


def _candidate(url: str, content: str = "x" * 500) -> Candidate:
    return Candidate(
        actor="competitor_ads",
        kind="ad",
        title="an ad",
        source_url=url,
        content=content,
    )


def test_dedup_drops_known_urls():
    fresh = knowledge_base.dedup(
        [_candidate("https://a.example"), _candidate("https://b.example")],
        known={"https://a.example"},
    )
    assert [c.source_url for c in fresh] == ["https://b.example"]


def test_dedup_drops_duplicates_within_batch():
    fresh = knowledge_base.dedup(
        [_candidate("https://a.example"), _candidate("https://a.example")], known=set()
    )
    assert len(fresh) == 1


def test_dedup_drops_empty_urls():
    assert knowledge_base.dedup([_candidate("")], known=set()) == []


@pytest.mark.asyncio
async def test_verify_accepts_substantive_content():
    ok, reason = await knowledge_base.verify(_candidate("https://a.example"))
    assert ok and reason == "verified"


@pytest.mark.asyncio
async def test_verify_rejects_login_wall():
    candidate = _candidate(
        "https://a.example", content="Please sign in to continue. " + "x" * 500
    )
    ok, reason = await knowledge_base.verify(candidate)
    assert not ok
    assert "login wall" in reason


@pytest.mark.asyncio
async def test_verify_refetches_thin_candidates(monkeypatch):
    """A search snippet is short; the engine must confirm against the page."""
    calls = []

    async def fake_scrape(url, *, timeout=30):
        calls.append(url)
        return {"url": url, "status": 200, "text": "y" * 800}

    monkeypatch.setattr(knowledge_base.apify_client, "scrape_page", fake_scrape)

    candidate = _candidate("https://a.example", content="short snippet")
    ok, _ = await knowledge_base.verify(candidate)

    assert ok
    assert calls == ["https://a.example"]
    assert len(candidate.content) == 800  # content replaced by the real page


@pytest.mark.asyncio
async def test_verify_rejects_unreachable_source(monkeypatch):
    async def fake_scrape(url, *, timeout=30):
        return None

    monkeypatch.setattr(knowledge_base.apify_client, "scrape_page", fake_scrape)

    ok, reason = await knowledge_base.verify(_candidate("https://gone.example", "tiny"))
    assert not ok
    assert reason == "source unreachable"
