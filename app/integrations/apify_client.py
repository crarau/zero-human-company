"""Apify: the scraping arm of the gather stage.

Two shapes are used. `run_actor` drives a named actor synchronously and returns
its dataset; `scrape_page` is the cheap single-URL fetch used both for the
company's own site and for the verify stage.

Actor IDs live here rather than in the engine so swapping a scraper never
touches pipeline code.
"""

from __future__ import annotations

import logging

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

APIFY_BASE = "https://api.apify.com/v2"

# Public Apify actors. Confirm availability on your account before the demo —
# actor slugs do get renamed, and a 404 here silently empties a gather stage.
ACTORS = {
    "website_content": "apify~website-content-crawler",
    "google_search": "apify~google-search-scraper",
    "meta_ads": "curious_coder~facebook-ads-library-scraper",
}


class ApifyError(RuntimeError):
    pass


async def run_actor(
    actor_key: str, payload: dict, *, timeout: int = 180, limit: int = 25
) -> list[dict]:
    """Run an actor and return its dataset items.

    Returns [] rather than raising when Apify is unconfigured, so the engine
    degrades to whatever other actors are available instead of failing the run.
    """
    settings = get_settings()
    if not settings.apify_token:
        log.warning("APIFY_TOKEN unset; skipping actor %s", actor_key)
        return []

    actor_id = ACTORS.get(actor_key, actor_key)
    url = f"{APIFY_BASE}/acts/{actor_id}/run-sync-get-dataset-items"

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            url,
            params={"token": settings.apify_token, "limit": limit},
            json=payload,
        )
        if resp.status_code >= 400:
            log.warning("apify actor %s failed: %s %s", actor_id, resp.status_code, resp.text[:200])
            return []
        items = resp.json()

    return items if isinstance(items, list) else []


async def scrape_page(url: str, *, timeout: int = 30) -> dict | None:
    """Fetch one URL as text. Used for own-site intake and for verification.

    Plain httpx, not Apify — most pages do not need a browser, and the ones that
    do should go through `run_actor("website_content", ...)`.
    """
    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "zero-human-company/0.1 (hackathon research bot)"},
        ) as client:
            resp = await client.get(url)
    except httpx.HTTPError as exc:
        log.info("fetch failed for %s: %s", url, exc)
        return None

    if resp.status_code >= 400:
        log.info("fetch returned %s for %s", resp.status_code, url)
        return None

    return {
        "url": str(resp.url),
        "status": resp.status_code,
        "text": _strip_html(resp.text)[:20000],
    }


def _strip_html(html: str) -> str:
    """Crude tag strip. Good enough to feed a model, not a parser."""
    import re

    html = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.DOTALL | re.I)
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"&nbsp;?", " ", text)
    return re.sub(r"\s+", " ", text).strip()
