"""The recommendation engine, as four stages.

    gather   → five actors run concurrently, no LLM cost
    dedup    → drop what the knowledge base already holds
    verify   → fetch each new source; unreachable or empty means dropped
    score    → A-E eval per surviving item, concurrently

Staged rather than one big call, deliberately. A single prompt over five scraped
corpora produces plausible advice about competitors that are not running the ads
it describes. Verifying before scoring is what keeps the output honest.

The run is recorded either way. A run that surfaces nothing still writes its
counts and its drop reasons, because "the engine ran unattended and found
nothing worth your time" is a legitimate — and demonstrable — outcome.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.engine import actors, knowledge_base, scoring
from app.models import Company, Disposition, EngineRun, Mission, RunStatus

log = logging.getLogger(__name__)


async def run_engine(
    session: AsyncSession,
    mission: Mission,
    company: Company,
    *,
    unattended: bool = True,
    trigger: str = "scheduler",
) -> EngineRun:
    settings = get_settings()

    run = EngineRun(
        mission_id=mission.id,
        status=RunStatus.gathering,
        unattended=unattended,
        trigger=trigger,
    )
    session.add(run)
    await session.flush()

    try:
        # 1. gather -------------------------------------------------------
        candidates = await actors.gather_all(
            company, mission, limit=settings.actor_max_candidates
        )
        run.candidates_found = len(candidates)

        # 2. dedup against the knowledge base ------------------------------
        known = await knowledge_base.existing_urls(session, company.id)
        fresh = knowledge_base.dedup(candidates, known)
        log.info(
            "run %s: %d candidates, %d fresh after dedup",
            run.id, len(candidates), len(fresh),
        )

        # 3. verify --------------------------------------------------------
        run.status = RunStatus.verifying
        kept, dropped = await knowledge_base.verify_and_store(
            session, company.id, fresh
        )
        run.candidates_verified = len(kept)
        run.candidates_dropped = len(dropped)
        for candidate, reason in dropped:
            log.info("run %s dropped %s: %s", run.id, candidate.source_url, reason)

        # 4. score ---------------------------------------------------------
        run.status = RunStatus.scoring
        results = await asyncio.gather(
            *(scoring.score_item(company, mission, item, run.id) for item in kept),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                log.warning("run %s: scoring raised %s", run.id, result)
                continue
            session.add(result)

        run.status = RunStatus.complete

    except Exception as exc:  # noqa: BLE001 - the run record must survive the failure
        log.exception("run %s failed", run.id)
        run.status = RunStatus.failed
        run.error = str(exc)

    run.finished_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(run)
    return run


def summarize(run: EngineRun) -> dict:
    """Counts by disposition. Cheap enough to call in a response."""
    counts = {d.value: 0 for d in Disposition}
    for rec in run.recommendations:
        counts[rec.disposition.value] += 1
    return {
        "run_id": run.id,
        "status": run.status.value,
        "found": run.candidates_found,
        "verified": run.candidates_verified,
        "dropped_at_verify": run.candidates_dropped,
        **counts,
    }
