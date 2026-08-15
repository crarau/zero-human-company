# zero-human-company

An advertising recommendation engine that runs itself.

A small business signs up once. From then on the engine keeps working with nobody
watching: it sends actors out to find what competitors are actually running,
verifies every source, scores what it finds against the product being pushed
today, and drops what does not clear the bar. The owner's only input afterwards
is a chat sidebar for corrections.

Built for the **Zero-Human Company Hackathon** by Terac — Humanmade, 655 Bryant
St, San Francisco.

## The one design decision that matters

The brief says *little to no human input*. The product has a human in a chat
sidebar. Those only reconcile one way: **the engine is the driver and the chat is
an amendment channel.**

So the scheduler (`app/scheduler.py`) runs on an interval in its own process and
produces recommendations whether or not anyone is logged in. The chat can revise
what the agent produced, but it cannot be the reason the agent produced
something. Every `EngineRun` records whether it was `unattended`, every
`Amendment` records whether the author was `agent` or `human`, and
`GET /ops/summary` reports the ratio.

That ratio is the demo. A judge asking "how much of this did a person write?"
gets a number, not a story.

## How it works

```
signup ──▶ Company (bio, category, mission, competitors)
              │
              ▼
         Mission  "push the Ridgeline 92 ski, intensity 4, go against Blizzard"
              │
   scheduler tick (nobody triggered this)
              │
              ▼
   ┌──────────────────────────────────────────────────┐
   │ 1. GATHER   five actors, concurrent, zero LLM cost│
   │    own_site · competitor_sites · competitor_ads   │
   │    category_benchmarks · market_signal            │
   ├──────────────────────────────────────────────────┤
   │ 2. DEDUP    against this company's knowledge base │
   ├──────────────────────────────────────────────────┤
   │ 3. VERIFY   fetch every new source                │
   │    404 / login wall / no substance → dropped      │
   ├──────────────────────────────────────────────────┤
   │ 4. SCORE    A–E eval per surviving item           │
   │    ≥4.5 surfaced · 3.5–4.4 watchlist · else drop  │
   └──────────────────────────────────────────────────┘
              │
              ▼
      Recommendations ◀──── chat: revise · more · ask
```

### Why four stages instead of one prompt

A single call over five scraped corpora produces confident advice about ads that
nobody is running. It cites pages that 404 and attributes campaigns to the wrong
company, and it does it fluently enough that you won't catch it on stage.

So nothing gets scored until a live fetch has confirmed it exists, and no
recommendation ships without a verified `source_url`. The eval is structured A–E:

| | |
|---|---|
| **A. What they did** | the observable move, on the record |
| **B. The clever move** | the transferable mechanism, not the surface |
| **C. Remix for you** | that mechanism applied to *this* product |
| **D. Artifact** | the creative or page a human can go look at |
| **E. Source** | the verified URL |

Scored 0–5 on relevance, specificity, actionability, differentiation, and
evidence. **Evidence is a gate, not an average** — a recommendation the source
doesn't support is dropped no matter how good the other four look.

Dropped items are persisted with their reason. `GET /missions/{id}/recommendations?disposition=dropped`
is the audit trail, and it is worth showing judges: an engine that can say *why*
it cut something is more convincing than one that only shows its wins.

## Signup fields

Captured once, and every one of them feeds the engine prompts:

- company email, owner name, company name, company URL
- **category** dropdown → **subcategory** dropdown (populated from the first;
  both served from `GET /taxonomy` so the form and the engine never drift)
- free-text company bio
- durable mission of the business
- competitors to benchmark against

Then per-push, as a **Mission**: the product, how hard to push it (1–5), who to
go against for this specific push, and the goal.

Missions are separate from the company on purpose. The company's mission is
durable; today's push is not, and the same knowledge base should serve several
of them.

## The chat

Three intents, classified per message:

- **revise** — "make it shorter", "you forgot we ship to Canada"
- **more** — "this is interesting, give me more like it" (re-runs the engine;
  dedup means it returns genuinely new material, not a reshuffle)
- **ask** — "why did you drop the Patagonia one?"

A revision never edits in place. It writes a new recommendation and points the
old one at it via `superseded_by`, so both the agent's original and the human's
correction survive. That history is the honest answer to the autonomy question,
and it is the training signal if the policy layer ever gets tuned on real
feedback.

## API

```
GET  /healthz
GET  /taxonomy                                   both signup dropdowns
POST /signup                                     the form
POST /login                                      email only (see deps.py)
GET  /me

POST /missions                                   create + kick off first run
GET  /missions
POST /missions/{id}/run                          force a run (recorded as attended)
GET  /missions/{id}/recommendations              ?disposition=surfaced|watchlist|dropped
GET  /missions/{id}/runs
GET  /missions/{id}/chat                         history
POST /missions/{id}/chat                         send a message

GET  /ops/summary                                the judging slide
POST /webhooks/stripe                            the only writer of revenue
```

Auth is a `X-Company-Id` header. No password, no session. Swap it before this
touches a real customer, but don't spend demo hours on it — no judge scores login.

## Stack

| Layer | Choice | Notes |
|---|---|---|
| API | FastAPI + Pydantic v2 | typed contracts the frontend binds to |
| DB | Postgres (SQLAlchemy 2.0 async, asyncpg) | `create_all` at boot; Alembic if it outlives the weekend |
| Worker | APScheduler, separate process | the unattended path |
| Scraping | Apify | actor IDs in `integrations/apify_client.py` |
| Model | Claude, or Gemma via any OpenAI-compatible host | one env var to switch |
| Payments | Stripe | signature-verified, idempotent |
| Voice | ElevenLabs | only for surfaced recommendations |
| Frontend | Lovable | binds to the API above |
| Deploy | Render | `render.yaml`: web + worker + Postgres |
| Env | conda | `environment.yml` |

### Model hosting

Gemma is open-weights, which means **you still have to run inference somewhere**,
and Render's standard instances will not host a checkpoint comfortably. Point
`LLM_BASE_URL` at anything speaking `/v1/chat/completions` (Ollama, Groq,
Together, Fastino's Pioneer) or leave `LLM_PROVIDER=anthropic`. The engine only
touches the interface in `app/integrations/llm.py`.

If Pioneer is going to be the backend agent, it slots in here and nowhere else.

### Sponsor tools not wired yet

`sandbox0` — sandboxed execution, the natural home for agent-authored code.
`Replay` — record engine runs for time-travel debugging; worth grabbing early,
because debugging a misbehaving agent at 2 AM is the actual failure mode of these
hackathons. `Whop` / `Dodo Payments` — alternative storefront and merchant of
record. `Band` / `Superserve` — orchestration, if the in-process loop stops being
enough. `Remotion` — video generation from surfaced recommendations.

## Run it

```bash
conda env create -f environment.yml
conda activate zhc
cp .env.example .env          # DATABASE_URL + ANTHROPIC_API_KEY at minimum

make db-up                    # local Postgres in Docker
make dev                      # API on :8000
make agent                    # the unattended worker, separate process
make test
```

`GET http://localhost:8000/healthz` → `{"status":"ok","db":true}`.
Interactive docs at `/docs`.

The engine degrades rather than fails when tools are unconfigured: no
`APIFY_TOKEN` means the scraping actors return nothing and the run completes with
zero candidates. Set `DRY_RUN=false` only when you want outbound side effects.

### Stripe webhooks locally

```bash
stripe listen --forward-to localhost:8000/webhooks/stripe
```

Put the printed `whsec_...` in `STRIPE_WEBHOOK_SECRET`. Unsigned payloads are
rejected — a faked revenue event should not be able to enter the ledger, and
there is a test asserting exactly that.

## Deploy

`render.yaml` defines the web service, the worker, and Postgres. Push, connect
the repo in Render, set the `sync: false` secrets in the dashboard.

## Division of work

Fill this in before building. The demo fails when two people build the frontend
and nobody builds the loop.

| Area | Owner |
|---|---|
| Engine: actors + verification | |
| Engine: scoring + prompts | |
| Chat / amendments | |
| Signup + API + data model | |
| Lovable frontend | |
| Stripe + revenue proof | |
| Deploy + demo script | |

## Demo script

1. Sign up a real small business live. Create the mission. **Walk away.**
2. Scheduler tick fires with nobody touching anything. Show the run log:
   candidates found, verified, dropped.
3. Show a surfaced recommendation next to its verified source. Open the source.
4. Show the dropped list *with reasons*. This is the part nobody else will have.
5. Owner types one correction into the chat. Show the revision, and show the
   original preserved beside it.
6. `GET /ops/summary`: N runs, M unattended, autonomy ratio, human messages
   versus agent messages.

Step 6 is the pitch. Build backward from it.
