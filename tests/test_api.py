"""API surface tests — the contract the Lovable frontend binds to."""

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def client(session):  # session fixture creates/drops the schema
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _signup_body(**overrides) -> dict:
    body = {
        "email": "owner@peakskis.example",
        "owner_name": "Test Owner",
        "company_name": "Peak Skis",
        "url": "peakskis.example",
        "category": "consumer_products",
        "subcategory": "outdoor_sports",
        "bio": "All-mountain skis for weekend skiers.",
        "mission": "Get more people onto good skis.",
        "competitors": ["Blizzard"],
    }
    body.update(overrides)
    return body


@pytest.mark.asyncio
async def test_taxonomy_drives_both_dropdowns(client):
    resp = await client.get("/taxonomy")
    assert resp.status_code == 200
    data = resp.json()
    assert {"value": "fintech", "label": "FinTech"} in data["categories"]
    for category in data["subcategories"]:
        assert data["subcategories"][category], f"{category} has no options"


@pytest.mark.asyncio
async def test_signup_normalizes_a_bare_url(client):
    resp = await client.post("/signup", json=_signup_body())
    assert resp.status_code == 201
    assert resp.json()["url"] == "https://peakskis.example"


@pytest.mark.asyncio
async def test_signup_rejects_a_mismatched_subcategory(client):
    resp = await client.post(
        "/signup", json=_signup_body(category="fintech", subcategory="outdoor_sports")
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_signup_rejects_a_duplicate_email(client):
    assert (await client.post("/signup", json=_signup_body())).status_code == 201
    second = await client.post("/signup", json=_signup_body(company_name="Other"))
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_me_requires_a_known_company(client):
    resp = await client.get("/me", headers={"X-Company-Id": "does-not-exist"})
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_healthz_reports_the_database(client):
    resp = await client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": True}


@pytest.mark.asyncio
async def test_ops_summary_starts_at_zero_autonomy(client):
    company_id = (await client.post("/signup", json=_signup_body())).json()["id"]
    resp = await client.get("/ops/summary", headers={"X-Company-Id": company_id})
    assert resp.status_code == 200
    data = resp.json()
    assert data["runs_total"] == 0
    assert data["autonomy_ratio"] == 0.0
    assert data["revenue_cents"] == 0


@pytest.mark.asyncio
async def test_stripe_webhook_rejects_an_unsigned_payload(client):
    """A faked payment must not be able to enter the ledger."""
    resp = await client.post(
        "/webhooks/stripe",
        content=b'{"id":"evt_fake","type":"checkout.session.completed"}',
        headers={"Stripe-Signature": "t=1,v1=bogus", "Content-Type": "application/json"},
    )
    assert resp.status_code == 400
