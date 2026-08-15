"""FastAPI application.

Serves the Lovable frontend and the Stripe webhook. It does NOT run the engine
loop — that lives in the worker (`python -m app.scheduler`) so the unattended
path keeps running whether or not anyone has the browser open. That separation
is the point of the whole project; do not "simplify" it by starting the
scheduler here.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import accounts, chat, missions, ops, recommendations, stripe_webhook
from app.config import get_settings
from app.db import init_db

settings = get_settings()
logging.basicConfig(level=settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title="zero-human-company",
    description="An ad recommendation engine that runs itself.",
    version="0.1.0",
    lifespan=lifespan,
)

# Lovable previews are served from generated origins, so the allowlist is wide
# in local/dev. Narrow it to the published frontend origin before this is real.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ops.router)
app.include_router(accounts.router)
app.include_router(missions.router)
app.include_router(recommendations.router)
app.include_router(chat.router)
app.include_router(stripe_webhook.router)
