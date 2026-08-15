"""The unattended worker.

This is the process that makes the claim true. It wakes on a fixed interval,
finds every active mission, and runs the engine against each one with no human
in the loop. Nobody triggers it, nobody approves its output, and it keeps going
when the browser is closed.

Run it as a separate service (`python -m app.scheduler`) so a crashed API cannot
take the autonomy story down with it.
"""

from __future__ import annotations

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.engine import pipeline
from app.models import Company, Mission

settings = get_settings()
logging.basicConfig(level=settings.log_level)
log = logging.getLogger("scheduler")

# Guards against a slow run overlapping the next tick.
_tick_lock = asyncio.Lock()


async def tick() -> None:
    if _tick_lock.locked():
        log.info("previous tick still running; skipping")
        return

    async with _tick_lock, SessionLocal() as session:
        rows = await session.execute(select(Mission).where(Mission.active.is_(True)))
        missions = list(rows.scalars().all())
        log.info("tick: %d active mission(s)", len(missions))

        for mission in missions:
            company = await session.get(Company, mission.company_id)
            if company is None:
                continue
            try:
                run = await pipeline.run_engine(
                    session, mission, company, unattended=True, trigger="scheduler"
                )
                log.info("mission %s: %s", mission.id, pipeline.summarize(run))
            except Exception:  # noqa: BLE001 - one bad mission must not stop the rest
                log.exception("mission %s failed", mission.id)


async def main() -> None:
    await init_db()

    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        tick,
        "interval",
        seconds=settings.engine_tick_seconds,
        next_run_time=None,
        id="engine_tick",
    )
    scheduler.start()
    log.info("scheduler up, tick every %ss", settings.engine_tick_seconds)

    # One immediate pass so a fresh deploy has output before the first interval.
    await tick()

    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
