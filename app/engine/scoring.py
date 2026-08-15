"""Turn one verified KnowledgeItem into one scored Recommendation.

The eval schema is A-E, borrowed from the prism curation pattern because the
failure mode is identical: a single model call over a noisy corpus produces
confident, generic, unsourced advice. Structure forces the model to name the
concrete thing it saw before it is allowed to recommend anything.

    A. What they did        — the observable move, on the record
    B. The clever move      — the transferable mechanism, not the surface
    C. Remix for you        — the same mechanism applied to THIS product
    D. Artifact             — the creative/page a human can go look at
    E. Source               — the verified URL it came from

Anything scoring below the watchlist threshold is dropped *with a reason*, and
the reason is persisted. When a judge asks what got cut and why, that is the
answer.
"""

from __future__ import annotations

import logging

from app import taxonomy
from app.config import get_settings
from app.integrations import llm
from app.models import Company, Disposition, KnowledgeItem, Mission, Recommendation

log = logging.getLogger(__name__)

DIMENSIONS = (
    "relevance",  # does it bear on this product, not just this industry
    "specificity",  # a concrete move, not "post more video"
    "actionability",  # shippable today by a small team
    "differentiation",  # not what this company is already doing
    "evidence",  # grounded in the source, not invented
)

SYSTEM = """You advise small companies on advertising. You are analytical and \
specific, never promotional.

Hard rules:
- Every claim about a competitor must be traceable to the SOURCE MATERIAL you \
are given. If the source does not support a claim, do not make it.
- Never invent metrics, spend figures, or results that are not in the source.
- "Post more content", "improve SEO", "leverage AI" and similar are worthless. \
Score them 1.
- The unit of value is a move the owner could copy this week, not a channel to \
consider.
- Respond with JSON only. No prose, no code fence."""

PROMPT = """# The company
Name: {company_name}
URL: {company_url}
Category: {category}
Bio: {bio}
Mission: {mission}

# Today's push
Product: {product}
Details: {product_details}
Push intensity: {push_intensity}/5 ({intensity_label})
Goal: {goal}

# Source material ({kind}, found by the {actor} actor)
Title: {title}
URL: {source_url}

{content}

# Task
Judge whether this source yields ONE advertising recommendation worth putting in \
front of the owner today. Then return this JSON:

{{
  "headline": "<one line, what to do, imperative>",
  "what_they_did": "<A: the observable move in the source>",
  "clever_move": "<B: the transferable mechanism behind it>",
  "remix_for_you": "<C: that mechanism applied to {product} specifically>",
  "artifact_url": "<D: URL of the specific creative/page, or null>",
  "draft_copy": "<ad copy the owner could ship, matching the push intensity>",
  "channel": "<one of: meta | google | email | landing_page | organic_social | video>",
  "scores": {{
    "relevance": <0-5>,
    "specificity": <0-5>,
    "actionability": <0-5>,
    "differentiation": <0-5>,
    "evidence": <0-5>
  }},
  "drop_reason": "<if this source yields nothing useful, say why; else null>"
}}"""

INTENSITY_LABELS = {
    1: "gentle awareness",
    2: "soft awareness",
    3: "balanced",
    4: "strong direct response",
    5: "aggressive direct response",
}


def _truncate(text: str, limit: int = 6000) -> str:
    return text if len(text) <= limit else text[:limit] + "\n[...truncated]"


async def score_item(
    company: Company, mission: Mission, item: KnowledgeItem, run_id: str
) -> Recommendation:
    """Score one item. Always returns a Recommendation, possibly a dropped one."""
    settings = get_settings()

    prompt = PROMPT.format(
        company_name=company.name,
        company_url=company.url,
        category=taxonomy.describe(company.category, company.subcategory),
        bio=company.bio,
        mission=company.mission or "(not provided)",
        product=mission.product,
        product_details=mission.product_details or "(not provided)",
        push_intensity=mission.push_intensity,
        intensity_label=INTENSITY_LABELS.get(mission.push_intensity, "balanced"),
        goal=mission.goal or "(not provided)",
        kind=item.kind,
        actor=item.actor,
        title=item.title,
        source_url=item.source_url,
        content=_truncate(item.content),
    )

    try:
        data = await llm.complete_json(prompt, system=SYSTEM, max_tokens=1500)
    except Exception as exc:  # noqa: BLE001 - one bad item must not kill the run
        log.warning("scoring failed for %s: %s", item.source_url, exc)
        return _dropped(run_id, item, f"scoring error: {exc}")

    if not isinstance(data, dict):
        return _dropped(run_id, item, "model returned a non-object")

    scores = data.get("scores") or {}
    breakdown = {d: _clamp(scores.get(d)) for d in DIMENSIONS}
    overall = round(sum(breakdown.values()) / len(DIMENSIONS), 2)

    # Evidence is a gate, not an average. An ungrounded recommendation is worse
    # than no recommendation, however good the other four dimensions look.
    if breakdown["evidence"] < 3:
        return _dropped(
            run_id, item, "not grounded in the source material", score=overall,
            breakdown=breakdown,
        )

    if data.get("drop_reason"):
        return _dropped(
            run_id, item, str(data["drop_reason"]), score=overall, breakdown=breakdown
        )

    if overall >= settings.surface_threshold:
        disposition = Disposition.surfaced
    elif overall >= settings.watchlist_threshold:
        disposition = Disposition.watchlist
    else:
        return _dropped(
            run_id, item, f"scored {overall}, below watchlist threshold",
            score=overall, breakdown=breakdown,
        )

    return Recommendation(
        run_id=run_id,
        knowledge_item_id=item.id,
        headline=str(data.get("headline", ""))[:300],
        what_they_did=str(data.get("what_they_did", "")),
        clever_move=str(data.get("clever_move", "")),
        remix_for_you=str(data.get("remix_for_you", "")),
        artifact_url=(data.get("artifact_url") or None),
        source_url=item.source_url,
        draft_copy=data.get("draft_copy"),
        channel=data.get("channel"),
        score=overall,
        score_breakdown=breakdown,
        disposition=disposition,
    )


def _clamp(value: object) -> float:
    try:
        return max(0.0, min(5.0, float(value)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def _dropped(
    run_id: str,
    item: KnowledgeItem,
    reason: str,
    *,
    score: float = 0.0,
    breakdown: dict | None = None,
) -> Recommendation:
    return Recommendation(
        run_id=run_id,
        knowledge_item_id=item.id,
        headline=f"(dropped) {item.title}"[:300],
        what_they_did="",
        clever_move="",
        remix_for_you="",
        source_url=item.source_url,
        score=score,
        score_breakdown=breakdown or {},
        disposition=Disposition.dropped,
        drop_reason=reason,
    )
