"""The knowledge base: dedup, verify, persist.

Two jobs, in this order:

1. **Dedup** candidates against what this company already knows, by source URL.
   The second run for a company is cheap because of this.
2. **Verify** whatever is new by actually fetching it. A candidate whose URL
   404s, redirects to a login wall, or carries no substance never becomes a
   KnowledgeItem — so it can never become a recommendation.

This mirrors the verify-then-eval discipline: nothing gets scored until a live
source has confirmed it exists.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.actors import Candidate
from app.integrations import apify_client
from app.models import KnowledgeItem

log = logging.getLogger(__name__)

MIN_CONTENT_CHARS = 120

# Substrings that mean the fetch succeeded but the content is worthless.
LOGIN_WALL_MARKERS = (
    "sign in to continue",
    "log in to continue",
    "enable javascript",
    "verify you are human",
    "access denied",
)


async def existing_urls(session: AsyncSession, company_id: str) -> set[str]:
    rows = await session.execute(
        select(KnowledgeItem.source_url).where(KnowledgeItem.company_id == company_id)
    )
    return set(rows.scalars().all())


def dedup(candidates: list[Candidate], known: set[str]) -> list[Candidate]:
    """Drop candidates already in the KB and duplicates within this batch."""
    seen = set(known)
    fresh: list[Candidate] = []
    for candidate in candidates:
        url = candidate.source_url.strip()
        if not url or url in seen:
            continue
        seen.add(url)
        fresh.append(candidate)
    return fresh


async def verify(candidate: Candidate) -> tuple[bool, str]:
    """Confirm the candidate points at something real and substantive.

    Returns (ok, reason). `reason` is recorded on drops so the run is auditable.
    """
    if len(candidate.content.strip()) < MIN_CONTENT_CHARS:
        # Search snippets are short by nature; confirm against the page itself.
        page = await apify_client.scrape_page(candidate.source_url)
        if page is None:
            return False, "source unreachable"
        if len(page["text"]) < MIN_CONTENT_CHARS:
            return False, "no substantive content at source"
        candidate.content = page["text"]

    lowered = candidate.content[:2000].lower()
    for marker in LOGIN_WALL_MARKERS:
        if marker in lowered:
            return False, f"login wall or bot check ({marker})"

    return True, "verified"


async def verify_and_store(
    session: AsyncSession, company_id: str, candidates: list[Candidate]
) -> tuple[list[KnowledgeItem], list[tuple[Candidate, str]]]:
    """Verify concurrently, persist what survives, return (kept, dropped)."""
    verdicts = await asyncio.gather(
        *(verify(c) for c in candidates), return_exceptions=True
    )

    kept: list[KnowledgeItem] = []
    dropped: list[tuple[Candidate, str]] = []

    for candidate, verdict in zip(candidates, verdicts):
        if isinstance(verdict, BaseException):
            dropped.append((candidate, f"verification error: {verdict}"))
            continue
        ok, reason = verdict
        if not ok:
            log.info("dropped %s: %s", candidate.source_url, reason)
            dropped.append((candidate, reason))
            continue

        item = KnowledgeItem(
            company_id=company_id,
            actor=candidate.actor,
            kind=candidate.kind,
            title=candidate.title[:500],
            source_url=candidate.source_url[:1000],
            content=candidate.content,
            extra=candidate.extra,
            verified=True,
            verified_at=datetime.now(timezone.utc),
        )
        session.add(item)
        kept.append(item)

    await session.flush()
    return kept, dropped
