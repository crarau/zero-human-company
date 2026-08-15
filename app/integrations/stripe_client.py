"""Stripe: the revenue proof.

Kept deliberately thin. The agent may *create* checkout sessions; only the
signature-verified webhook may *record* revenue. That split is what makes the
ledger credible to a judge.
"""

from __future__ import annotations

import logging

import stripe

from app.config import get_settings

log = logging.getLogger(__name__)


class StripeNotConfigured(RuntimeError):
    pass


def _client() -> None:
    settings = get_settings()
    if not settings.stripe_secret_key:
        raise StripeNotConfigured("STRIPE_SECRET_KEY is not set")
    stripe.api_key = settings.stripe_secret_key


async def create_checkout_session(
    *,
    company_id: str,
    product_name: str,
    amount_cents: int,
    success_url: str,
    cancel_url: str,
    currency: str = "usd",
) -> dict:
    """Create a checkout session the agent can put in front of a buyer.

    `company_id` rides along in metadata so the webhook can attribute the payment
    without a second lookup.
    """
    _client()
    session = stripe.checkout.Session.create(
        mode="payment",
        line_items=[
            {
                "price_data": {
                    "currency": currency,
                    "unit_amount": amount_cents,
                    "product_data": {"name": product_name},
                },
                "quantity": 1,
            }
        ],
        success_url=success_url,
        cancel_url=cancel_url,
        metadata={"company_id": company_id},
    )
    return {"id": session.id, "url": session.url}


def verify_webhook(payload: bytes, signature: str) -> dict:
    """Verify and parse an incoming webhook.

    Raises on a bad signature. Never soften this — an unsigned payload reaching
    the ledger turns the revenue proof into a claim.
    """
    settings = get_settings()
    if not settings.stripe_webhook_secret:
        raise StripeNotConfigured("STRIPE_WEBHOOK_SECRET is not set")
    return stripe.Webhook.construct_event(
        payload, signature, settings.stripe_webhook_secret
    )


def amount_from_event(event: dict) -> tuple[int, str]:
    """Pull (amount_cents, currency) out of the event shapes we care about."""
    obj = event.get("data", {}).get("object", {})
    amount = (
        obj.get("amount_total")
        or obj.get("amount_received")
        or obj.get("amount")
        or 0
    )
    return int(amount), obj.get("currency") or "usd"
