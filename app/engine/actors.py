"""The five actors that go get context the knowledge base does not already hold.

Each actor is an independent async function returning raw `Candidate`s. They run
concurrently, they are allowed to fail, and none of them writes to the database —
the pipeline owns dedup, verification, and persistence.

Adding a sixth actor means adding a function and one line in ACTORS. Nothing
else in the engine changes.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from app import taxonomy
from app.integrations import apify_client
from app.models import Company, Mission

log = logging.getLogger(__name__)


@dataclass
class Candidate:
    actor: str
    kind: str  # own_site | landing_page | ad | signal
    title: str
    source_url: str
    content: str
    extra: dict = field(default_factory=dict)


def _competitor_list(company: Company, mission: Mission) -> list[str]:
    """Mission-level targets win; the company-level list is the fallback."""
    targets = list(mission.target_competitors or [])
    if not targets:
        targets = list(company.competitors or [])
    return targets[:5]


async def own_site(company: Company, mission: Mission, limit: int) -> list[Candidate]:
    """Read the company's own site. Grounds every later 'remix for you' claim."""
    page = await apify_client.scrape_page(company.url)
    if not page or len(page["text"]) < 200:
        return []
    return [
        Candidate(
            actor="own_site",
            kind="own_site",
            title=f"{company.name} — own site",
            source_url=page["url"],
            content=page["text"],
        )
    ]


async def competitor_sites(
    company: Company, mission: Mission, limit: int
) -> list[Candidate]:
    """Fetch each named competitor's landing page.

    Bare names are searched; anything that already looks like a URL is fetched
    directly, which is the common case when the owner pastes links at signup.
    """
    targets = _competitor_list(company, mission)
    if not targets:
        return []

    out: list[Candidate] = []
    for target in targets:
        url = target if target.startswith("http") else None
        if url is None:
            hits = await apify_client.run_actor(
                "google_search",
                {"queries": f"{target} official site", "maxPagesPerQuery": 1},
                limit=1,
            )
            url = _first_organic_url(hits)
        if not url:
            continue

        page = await apify_client.scrape_page(url)
        if not page or len(page["text"]) < 200:
            continue
        out.append(
            Candidate(
                actor="competitor_sites",
                kind="landing_page",
                title=f"{target} — landing page",
                source_url=page["url"],
                content=page["text"],
                extra={"competitor": target},
            )
        )
        if len(out) >= limit:
            break
    return out


async def competitor_ads(
    company: Company, mission: Mission, limit: int
) -> list[Candidate]:
    """Pull live ad creative competitors are actually running.

    This is the highest-signal actor in the set: it is the only one that shows
    what a competitor paid to say, rather than what they chose to publish.
    """
    targets = _competitor_list(company, mission)
    if not targets:
        return []

    out: list[Candidate] = []
    for target in targets:
        items = await apify_client.run_actor(
            "meta_ads",
            {"searchTerms": [target], "count": limit},
            limit=limit,
        )
        for item in items:
            body = (
                item.get("adText")
                or item.get("body")
                or item.get("snapshot", {}).get("body", {}).get("text")
                or ""
            )
            url = item.get("adUrl") or item.get("url") or item.get("snapshotUrl")
            if not body or not url:
                continue
            out.append(
                Candidate(
                    actor="competitor_ads",
                    kind="ad",
                    title=f"{target} — running ad",
                    source_url=url,
                    content=body,
                    extra={"competitor": target, "platform": "meta"},
                )
            )
        if len(out) >= limit:
            break
    return out[:limit]


async def category_benchmarks(
    company: Company, mission: Mission, limit: int
) -> list[Candidate]:
    """Find well-documented campaigns in the same category.

    Inspiration from outside the immediate competitive set — the source of the
    non-obvious recommendations.
    """
    label = taxonomy.describe(company.category, company.subcategory)
    query = f"best performing {label} ad campaign breakdown {mission.product}"
    hits = await apify_client.run_actor(
        "google_search", {"queries": query, "maxPagesPerQuery": 1}, limit=limit
    )

    out: list[Candidate] = []
    for hit in _organic(hits)[:limit]:
        out.append(
            Candidate(
                actor="category_benchmarks",
                kind="signal",
                title=hit.get("title") or "category benchmark",
                source_url=hit.get("url", ""),
                content=hit.get("description") or hit.get("title") or "",
                extra={"query": query},
            )
        )
    return [c for c in out if c.source_url]


async def market_signal(
    company: Company, mission: Mission, limit: int
) -> list[Candidate]:
    """Recent movement in the category: launches, pricing shifts, seasonal hooks."""
    label = taxonomy.describe(company.category, company.subcategory)
    query = f"{label} market trends news {mission.product}"
    hits = await apify_client.run_actor(
        "google_search", {"queries": query, "maxPagesPerQuery": 1}, limit=limit
    )

    out: list[Candidate] = []
    for hit in _organic(hits)[:limit]:
        out.append(
            Candidate(
                actor="market_signal",
                kind="signal",
                title=hit.get("title") or "market signal",
                source_url=hit.get("url", ""),
                content=hit.get("description") or hit.get("title") or "",
                extra={"query": query},
            )
        )
    return [c for c in out if c.source_url]


def _organic(hits: list[dict]) -> list[dict]:
    """Flatten the google-search-scraper dataset into a list of organic results."""
    results: list[dict] = []
    for page in hits:
        results.extend(page.get("organicResults") or [])
    return results


def _first_organic_url(hits: list[dict]) -> str | None:
    organic = _organic(hits)
    return organic[0].get("url") if organic else None


ActorFn = Callable[[Company, Mission, int], Awaitable[list[Candidate]]]

ACTORS: dict[str, ActorFn] = {
    "own_site": own_site,
    "competitor_sites": competitor_sites,
    "competitor_ads": competitor_ads,
    "category_benchmarks": category_benchmarks,
    "market_signal": market_signal,
}


async def gather_all(
    company: Company, mission: Mission, *, limit: int
) -> list[Candidate]:
    """Run every actor concurrently. A failing actor costs its own results only."""
    names = list(ACTORS)
    results = await asyncio.gather(
        *(ACTORS[name](company, mission, limit) for name in names),
        return_exceptions=True,
    )

    candidates: list[Candidate] = []
    for name, result in zip(names, results):
        if isinstance(result, BaseException):
            log.warning("actor %s failed: %s", name, result)
            continue
        log.info("actor %s returned %d candidates", name, len(result))
        candidates.extend(result)
    return candidates
