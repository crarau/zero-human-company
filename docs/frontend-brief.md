# Frontend brief (Lovable)

**Architecture decision, 2026-08-15: Lovable is the UI only.** No Supabase, no
Lovable Cloud, no direct database access from the frontend. Every read and write
goes through the FastAPI service in this repo, which owns Postgres.

Consequence to design around: there is **no realtime subscription**. The
recommendations list must poll (see below). Everything else is a plain REST app.

## Base URL and auth

```
Local:      http://localhost:8000
Deployed:   https://zhc-api.onrender.com        (set once Render is provisioned)
```

Auth is one header on every request after signup:

```
X-Company-Id: <company id returned by /signup or /login>
```

Store it in `localStorage` on signup/login. No password, no refresh, no expiry.
Signup and login themselves take no header.

Interactive docs (and an OpenAPI spec Lovable can import): `GET /docs` and
`GET /openapi.json`.

## Screens

### 1. Signup

Fields, in order. The two dropdowns are dependent — the second populates from the
first.

| Field | Control | Required |
|---|---|---|
| Company email | email | yes |
| Your name | text | yes |
| Company name | text | yes |
| Company URL | text | yes |
| Category | select | yes |
| Subcategory | select, options depend on category | no |
| About the company | textarea | yes |
| Mission of the business | textarea | no |
| Competitors | tag input, free text | no |

Load both dropdowns from `GET /taxonomy` on mount:

```json
{
  "categories": [{"value": "consumer_products", "label": "Consumer products"}, ...],
  "subcategories": {
    "consumer_products": [{"value": "outdoor_sports", "label": "Outdoor & sports (skis, bikes, gear)"}, ...],
    ...
  }
}
```

`POST /signup` with:

```json
{
  "email": "owner@peakskis.com",
  "owner_name": "Dana Reid",
  "company_name": "Peak Skis",
  "url": "peakskis.com",
  "category": "consumer_products",
  "subcategory": "outdoor_sports",
  "bio": "All-mountain skis for weekend skiers.",
  "mission": "Get more people onto good skis.",
  "competitors": ["Blizzard", "Nordica"]
}
```

Returns `201` with the company object — **save `id` as `X-Company-Id`**.
`409` means the email is taken. `422` means a bad category/subcategory pair, so
never let the user submit a subcategory that isn't in the selected category's list.

Bare URLs are fine, the API prepends `https://`.

`POST /login?email=...` returns the same object for an existing account.

### 2. Mission — "what are we pushing today"

Shown right after signup. This is the one-shot mission.

| Field | Control |
|---|---|
| Product | text |
| Details | textarea |
| Push intensity | slider 1–5, labelled "gentle awareness" → "aggressive direct response" |
| Go against (competitors for this push) | tag input |
| Goal | text, e.g. "200 preorders" |

`POST /missions` → `201` with the mission. **Creating a mission kicks off the
first engine run automatically in the background.** Go straight to the dashboard
and start polling; do not make the user press anything.

### 3. Dashboard — the main panel

Two columns: recommendations on the left (wide), chat on the right (narrow).

**`GET /missions/{mission_id}/recommendations?disposition=surfaced`**

Returns an array sorted by score, highest first:

```json
[{
  "id": "...",
  "headline": "Lead with a ship-date guarantee",
  "what_they_did": "Blizzard fronted a November delivery date.",
  "clever_move": "Converting preorder anxiety into a commitment device.",
  "remix_for_you": "Guarantee Ridgeline 92 delivery before first chairlift.",
  "artifact_url": "https://...",
  "source_url": "https://...",
  "draft_copy": "On snow by opening day, or your money back.",
  "channel": "meta",
  "score": 4.8,
  "score_breakdown": {"relevance": 5, "specificity": 5, "actionability": 4, "differentiation": 5, "evidence": 5},
  "disposition": "surfaced",
  "superseded_by": null,
  "created_at": "..."
}]
```

Card layout, one per recommendation:

- **Headline** as the card title, with the score as a badge
- **`remix_for_you`** as the body — this is the part the owner cares about; give it the most visual weight
- **`draft_copy`** in a distinct block with a copy-to-clipboard button
- `channel` as a small tag
- **"Why" disclosure** that expands to show `what_they_did` and `clever_move`
- **`source_url` as a visible link, always.** Never render a recommendation
  without it. It is the proof the engine didn't make this up, and it is what a
  judge will click.

`?disposition=watchlist` → a collapsed secondary list, one line each.

`?disposition=dropped` → an **"What the engine rejected"** panel, collapsed by
default. Show `headline` and `drop_reason`. Do not hide this — an engine that can
explain what it cut is more convincing than one that only shows wins. It is a
differentiator, not clutter.

**Polling.** Every 5 seconds while the dashboard is open, re-fetch
recommendations. New cards should animate in. Also poll
`GET /missions/{mission_id}/runs` and show a status strip:

```
Last run: 2 min ago (unattended) · 23 found · 9 verified · 14 dropped
```

When a run is in flight (`status` is `gathering` / `verifying` / `scoring`), show
that stage live. **Emphasise the word "unattended"** — a run with
`"unattended": true` and `"trigger": "scheduler"` happened with nobody touching
the app, and that is the entire pitch.

### 4. Chat sidebar

`GET /missions/{mission_id}/chat` → message history, ascending. Each message has
`author` of `"agent"` or `"human"`; style them distinctly.

`POST /missions/{mission_id}/chat`:

```json
{ "body": "make the copy shorter", "recommendation_id": "optional" }
```

Returns:

```json
{
  "human_message": {...},
  "agent_message": {...},
  "revised": [ ...full recommendation objects... ]
}
```

If `revised` is non-empty, update those cards in place and mark them "revised".
Send `recommendation_id` when the user opens chat from a specific card, so the
amendment targets it; omit it for general messages.

This can take several seconds — "give me more" re-runs the whole engine. Show a
typing indicator, and don't time out under 90s.

### 5. Autonomy panel

`GET /ops/summary` — put this somewhere permanently visible. It is the closing
slide of the demo.

```json
{
  "runs_total": 12, "runs_unattended": 11,
  "human_messages": 3, "agent_messages": 3,
  "recommendations_surfaced": 9, "recommendations_watchlist": 4,
  "recommendations_dropped": 22, "knowledge_items": 31,
  "revenue_cents": 0, "autonomy_ratio": 0.917
}
```

Render `autonomy_ratio` as a big number: **"92% of runs had no human trigger."**

## Paste this into Lovable

> Build a React + Tailwind dashboard for an advertising recommendation engine
> that runs autonomously. It talks to an existing REST API — do not create a
> database, do not use Supabase or Lovable Cloud. Import the API from
> `{BASE_URL}/openapi.json`.
>
> Auth: after signup or login, store the returned company `id` in localStorage
> and send it as the `X-Company-Id` header on every subsequent request.
>
> Screens:
> 1. **Signup** — company email, owner name, company name, company URL, a
>    Category dropdown and a Subcategory dropdown whose options depend on the
>    category (both loaded from `GET /taxonomy`), a company bio textarea, a
>    mission textarea, and a competitors tag input. POST to `/signup`.
> 2. **Mission** — product name, details, a 1–5 "push intensity" slider labelled
>    "gentle awareness" to "aggressive direct response", a competitors tag input,
>    and a goal. POST to `/missions`, then go straight to the dashboard.
> 3. **Dashboard** — two columns. Left: recommendation cards from
>    `GET /missions/{id}/recommendations?disposition=surfaced`, sorted by score.
>    Each card shows the headline with a score badge, the `remix_for_you` text as
>    the main body, the `draft_copy` in a highlighted block with a copy button,
>    the channel as a tag, an expandable "Why" section with `what_they_did` and
>    `clever_move`, and the `source_url` as a always-visible link. Below them, a
>    collapsed "What the engine rejected" panel listing dropped items with their
>    `drop_reason`. Poll every 5 seconds and animate new cards in. A status strip
>    at the top shows the latest run from `GET /missions/{id}/runs`, highlighting
>    when a run was unattended.
>    Right: a chat sidebar using `GET`/`POST /missions/{id}/chat`, with distinct
>    styling for agent vs human messages, a typing indicator, and no timeout
>    under 90 seconds.
> 4. A persistent header stat from `GET /ops/summary` showing `autonomy_ratio` as
>    a large percentage labelled "of runs had no human trigger".
>
> Design: clean, dense, data-forward. Dark mode. This is an operator dashboard,
> not a marketing page.

## Contract stability

The endpoints above are implemented and tested. If the frontend needs a shape
that doesn't exist, say so rather than working around it — adding a field to the
API is a two-minute change and beats reshaping data in the client.
