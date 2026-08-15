"""The amendment channel — the right-hand chat.

This is the only place a human touches the output after signup, and it is
deliberately narrow. Three things an owner can do:

    revise    "make it shorter", "you forgot we ship to Canada"
    more      "this is interesting, give me more like it"
    ask       "why did you drop the Patagonia one?"

A revision never edits a recommendation in place. It writes a new one and points
the old one at it via `superseded_by`, so the ledger keeps both the agent's
original and the human's correction. That history is the honest answer to "how
much of this did the human write?" — and it is also the training signal if the
policy layer ever gets tuned on real feedback.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import taxonomy
from app.engine import pipeline
from app.integrations import llm
from app.models import (
    Amendment,
    Author,
    Company,
    Disposition,
    EngineRun,
    Mission,
    Recommendation,
)

log = logging.getLogger(__name__)

CLASSIFY_SYSTEM = """Classify a small-business owner's chat message about their \
advertising recommendations. Respond with JSON only."""

CLASSIFY_PROMPT = """Message: "{body}"

Return:
{{"intent": "revise" | "more" | "ask", "target_hint": "<what they are referring \
to, or null>"}}

- "revise": they want existing output changed or corrected.
- "more": they want additional recommendations.
- "ask": they are asking a question about the output."""

REVISE_SYSTEM = """You revise advertising recommendations based on owner feedback.

Keep the recommendation grounded in the same source. Apply the feedback \
literally — if they say it is too long, cut it; if they say you missed \
something, incorporate it. Do not invent new competitor facts. JSON only."""

REVISE_PROMPT = """# Company
{company_name} — {category}
{bio}

# Product being pushed
{product}

# Current recommendation
Headline: {headline}
What they did: {what_they_did}
Clever move: {clever_move}
Remix for you: {remix_for_you}
Draft copy: {draft_copy}
Channel: {channel}
Source: {source_url}

# Owner's feedback
"{feedback}"

# Task
Return the revised recommendation:
{{
  "headline": "...",
  "what_they_did": "...",
  "clever_move": "...",
  "remix_for_you": "...",
  "draft_copy": "...",
  "channel": "...",
  "reply": "<one or two sentences to the owner explaining what you changed>"
}}"""

ASK_SYSTEM = """Answer the owner's question about their recommendations. Be \
direct and concrete. If the answer is in the drop reasons, quote it. Plain text, \
no JSON, under 120 words."""


async def handle(
    session: AsyncSession,
    company: Company,
    mission: Mission,
    body: str,
    *,
    recommendation_id: str | None = None,
) -> tuple[Amendment, Amendment, list[Recommendation]]:
    """Process one chat message.

    Returns (human_message, agent_reply, revised_recommendations).
    """
    human = Amendment(
        mission_id=mission.id,
        recommendation_id=recommendation_id,
        author=Author.human,
        body=body,
    )
    session.add(human)
    await session.flush()

    intent = "revise" if recommendation_id else await _classify(body)
    log.info("amendment %s classified as %s", human.id, intent)

    revised: list[Recommendation] = []
    if intent == "revise":
        reply_text, revised = await _revise(
            session, company, mission, body, recommendation_id
        )
    elif intent == "more":
        reply_text = await _more(session, company, mission, body)
    else:
        reply_text = await _ask(session, mission, body)

    human.applied = intent in ("revise", "more")

    agent = Amendment(
        mission_id=mission.id,
        recommendation_id=recommendation_id,
        author=Author.agent,
        body=reply_text,
        in_reply_to=human.id,
        applied=True,
    )
    session.add(agent)
    await session.commit()
    await session.refresh(human)
    await session.refresh(agent)
    return human, agent, revised


async def _classify(body: str) -> str:
    try:
        data = await llm.complete_json(
            CLASSIFY_PROMPT.format(body=body), system=CLASSIFY_SYSTEM, max_tokens=200
        )
        intent = str(data.get("intent", "ask")) if isinstance(data, dict) else "ask"
    except Exception as exc:  # noqa: BLE001
        log.warning("classification failed, defaulting to ask: %s", exc)
        return "ask"
    return intent if intent in ("revise", "more", "ask") else "ask"


async def _target(
    session: AsyncSession, mission: Mission, recommendation_id: str | None
) -> Recommendation | None:
    """The recommendation to revise: the named one, or the top-scoring live one."""
    if recommendation_id:
        return await session.get(Recommendation, recommendation_id)

    rows = await session.execute(
        select(Recommendation)
        .join(EngineRun, Recommendation.run_id == EngineRun.id)
        .where(
            EngineRun.mission_id == mission.id,
            Recommendation.disposition == Disposition.surfaced,
            Recommendation.superseded_by.is_(None),
        )
        .order_by(Recommendation.score.desc())
        .limit(1)
    )
    return rows.scalar_one_or_none()


async def _revise(
    session: AsyncSession,
    company: Company,
    mission: Mission,
    feedback: str,
    recommendation_id: str | None,
) -> tuple[str, list[Recommendation]]:
    target = await _target(session, mission, recommendation_id)
    if target is None:
        return ("There is nothing to revise yet — the engine has not surfaced a "
                "recommendation for this mission."), []

    prompt = REVISE_PROMPT.format(
        company_name=company.name,
        category=taxonomy.describe(company.category, company.subcategory),
        bio=company.bio,
        product=mission.product,
        headline=target.headline,
        what_they_did=target.what_they_did,
        clever_move=target.clever_move,
        remix_for_you=target.remix_for_you,
        draft_copy=target.draft_copy or "(none)",
        channel=target.channel or "(none)",
        source_url=target.source_url,
        feedback=feedback,
    )

    try:
        data = await llm.complete_json(prompt, system=REVISE_SYSTEM, max_tokens=1500)
    except Exception as exc:  # noqa: BLE001
        log.warning("revision failed: %s", exc)
        return f"I could not apply that revision: {exc}", []

    if not isinstance(data, dict):
        return "I could not apply that revision — the model returned nothing usable.", []

    revision = Recommendation(
        run_id=target.run_id,
        knowledge_item_id=target.knowledge_item_id,
        headline=str(data.get("headline", target.headline))[:300],
        what_they_did=str(data.get("what_they_did", target.what_they_did)),
        clever_move=str(data.get("clever_move", target.clever_move)),
        remix_for_you=str(data.get("remix_for_you", target.remix_for_you)),
        artifact_url=target.artifact_url,
        source_url=target.source_url,
        draft_copy=data.get("draft_copy") or target.draft_copy,
        channel=data.get("channel") or target.channel,
        score=target.score,
        score_breakdown=dict(target.score_breakdown or {}),
        disposition=Disposition.surfaced,
    )
    session.add(revision)
    await session.flush()
    target.superseded_by = revision.id

    reply = str(data.get("reply") or "Updated.")
    return reply, [revision]


async def _more(
    session: AsyncSession, company: Company, mission: Mission, body: str
) -> str:
    """Re-run the engine on demand.

    Dedup means this pass ignores everything already in the knowledge base, so
    "give me more" genuinely returns new material rather than a reshuffle.
    """
    run = await pipeline.run_engine(
        session, mission, company, unattended=False, trigger="amendment"
    )
    summary = pipeline.summarize(run)
    if summary["surfaced"] == 0:
        return (
            f"Ran again and found {summary['found']} new candidates, but none "
            f"cleared the bar ({summary['dropped_at_verify']} failed verification). "
            "Widening the competitor list would give me more to work with."
        )
    return (
        f"Found {summary['surfaced']} more worth your time "
        f"({summary['watchlist']} on the watchlist). Added to the list."
    )


async def _ask(session: AsyncSession, mission: Mission, body: str) -> str:
    rows = await session.execute(
        select(Recommendation)
        .join(EngineRun, Recommendation.run_id == EngineRun.id)
        .where(EngineRun.mission_id == mission.id)
        .order_by(Recommendation.score.desc())
        .limit(20)
    )
    recs = rows.scalars().all()

    context = "\n".join(
        f"- [{r.disposition.value} {r.score}] {r.headline}"
        + (f" — dropped: {r.drop_reason}" if r.drop_reason else "")
        for r in recs
    ) or "(no recommendations yet)"

    prompt = f"Recommendations for '{mission.product}':\n{context}\n\nQuestion: {body}"
    try:
        return await llm.complete(prompt, system=ASK_SYSTEM, max_tokens=400)
    except Exception as exc:  # noqa: BLE001
        log.warning("ask failed: %s", exc)
        return f"I could not answer that: {exc}"
