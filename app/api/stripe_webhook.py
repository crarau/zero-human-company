"""Stripe webhook — the only writer of RevenueEvent.

Signature verification is mandatory and the handler is idempotent on
`stripe_event_id`, because Stripe retries and a double-counted payment is a
lie in the direction that flatters us.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.integrations import stripe_client
from app.models import RevenueEvent

log = logging.getLogger(__name__)

router = APIRouter(tags=["revenue"])

RECORDED_EVENTS = {
    "checkout.session.completed",
    "payment_intent.succeeded",
    "invoice.paid",
}


@router.post("/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(..., alias="Stripe-Signature"),
    session: AsyncSession = Depends(get_session),
) -> dict:
    payload = await request.body()
    try:
        event = stripe_client.verify_webhook(payload, stripe_signature)
    except stripe_client.StripeNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - stripe raises several types here
        log.warning("rejected webhook: %s", exc)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid signature") from exc

    event_type = event.get("type", "")
    if event_type not in RECORDED_EVENTS:
        return {"received": True, "recorded": False, "reason": "event type ignored"}

    event_id = event.get("id", "")
    existing = await session.execute(
        select(RevenueEvent).where(RevenueEvent.stripe_event_id == event_id)
    )
    if existing.scalar_one_or_none():
        return {"received": True, "recorded": False, "reason": "duplicate"}

    amount, currency = stripe_client.amount_from_event(event)
    obj = event.get("data", {}).get("object", {})
    company_id = (obj.get("metadata") or {}).get("company_id")

    session.add(
        RevenueEvent(
            company_id=company_id,
            stripe_event_id=event_id,
            event_type=event_type,
            amount_cents=amount,
            currency=currency,
            payload=dict(obj),
        )
    )
    await session.commit()
    log.info("recorded %s: %s %s cents", event_type, currency, amount)
    return {"received": True, "recorded": True}
