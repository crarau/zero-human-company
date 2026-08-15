# Product spec

Captured from the team discussion on 2026-08-15. This is the source of truth for
what we agreed to build; the README describes how it is built.

## Who it is for

Small companies with a product to sell and nobody whose job is advertising. The
owner knows their product and their market. They do not know what a competitor's
ad account is doing, and they will not go find out.

## Onboarding

Two doors: **log in** to an existing account, or **sign up**.

Signup collects, in one form:

| Field | Type | Feeds |
|---|---|---|
| Company email | email | identity |
| Owner name | text | copy tone, addressing |
| Company name | text | every prompt |
| Company URL | text (normalized to https) | the `own_site` actor |
| Category | dropdown | actor queries, benchmark selection |
| Subcategory | dropdown, populated from category | narrows the same |
| Company bio | free text | positioning context |
| Mission of the business | free text | durable framing |
| Competitors | list | `competitor_sites`, `competitor_ads` |

Both dropdowns come from `GET /taxonomy`, so the form options and the strings
used inside engine prompts cannot drift apart. Categories: consumer products,
technology, B2B SaaS, FinTech, healthcare, services. Subcategory example:
consumer products → food & beverage, apparel, outdoor sports (skis, bikes, gear),
home goods, beauty, pets.

### A note on friction

We collect a lot before showing anything. The zero-friction principle argues for
showing a recommendation first and asking for the account second — run the engine
on the URL alone, show one verified finding, then ask for the rest.

We are shipping the form as specced for the hackathon because it is faster to
build and the judging does not reward onboarding. Worth revisiting the moment
this meets a real user.

## Mission: the one-shot push

Separate from the company profile, because the company's mission is durable and
today's push is not:

- **product** — what we are pushing right now
- **product details** — free text
- **push intensity** — 1 (gentle awareness) to 5 (aggressive direct response)
- **target competitors** — who to go against *for this push*, overriding the
  company-level list
- **goal** — e.g. "200 preorders"

Several missions can run against one knowledge base. The second one is cheap,
because the knowledge base is already warm.

## The recommendation engine

Takes all of the above as context, then sends **four or five actors** out to
scrape relevant content that the knowledge base does not already hold:

1. `own_site` — the company's own positioning
2. `competitor_sites` — each named competitor's landing page
3. `competitor_ads` — live creative from the Meta ad library (highest signal:
   the only actor that shows what a competitor *paid* to say)
4. `category_benchmarks` — documented campaigns in the same category
5. `market_signal` — recent launches, pricing moves, seasonal hooks

Everything found is compared against the company's context, and the output is a
recommendation grounded in a specific competitor move.

**Non-negotiable:** every surfaced recommendation links to a verified source. If
the fetch 404s, hits a login wall, or returns nothing substantive, the candidate
is dropped before it ever reaches the model that would have written advice about
it.

## Human feedback

A chat panel on the right-hand side. Not a one-shot report — the owner can come
back and amend.

- "This is interesting, give me more."
- "You forgot about this one." → the engine incorporates it
- "Why did you drop the Patagonia one?" → answered from the drop reasons

Revisions are versioned, not overwritten. The agent's original and the human's
correction both survive, which is what lets us report honestly on how much of the
output a person authored — and what gives us a real feedback corpus if we ever
tune the recommendation policy.

## Decisions

**2026-08-15 — Lovable is the UI only.** No Supabase, no Lovable Cloud. The
frontend holds no data of its own; every read and write goes through the FastAPI
service, which owns Postgres on Render.

The alternative was giving Lovable its own Supabase project and letting both
sides share one database. That would have bought realtime subscriptions — the
frontend showing recommendations appear as the unattended engine produces them —
but it splits ownership of the schema across two codebases mid-hackathon.
Rejected in favour of a single source of truth.

Consequence: **the dashboard polls.** Every 5 seconds against
`GET /missions/{id}/recommendations`. Cheap, and it still produces the "rows
appear while nobody touches the keyboard" moment, just on a 5-second beat rather
than instantly. See `docs/frontend-brief.md` for the full contract.

Lovable Cloud is enabled by default on new projects and does not expose a
Postgres connection string, with no automated migration off it. Anyone starting
a new Lovable project for this build should turn it off.

## Open questions

- **Pioneer as the backend agent.** Fastino's Pioneer was raised as the model
  behind the chat, with real-time tuning of the recommendation policy. Slots into
  `app/integrations/llm.py` via `LLM_PROVIDER=openai_compatible` and nothing else
  changes. Undecided.
- **Where Gemma runs.** Open weights still need a host, and Render will not do
  it. Decide before demo day or default to hosted Claude.
- **What the business sells.** The hackathon rewards an agent that earns actual
  revenue. Stripe is wired and the webhook is the only writer of the revenue
  ledger, but nobody has decided what the checkout is *for* — subscription to the
  engine, or per-report. This is the biggest open item.
