# PolyArbitrage

A password-protected terminal for finding related Polymarket markets and trading
them as arbitrage pairs. Sports and esports markets are excluded.

```
            ┌──────────── Polymarket ─────────────┐
            │ Gamma API   Data API v2   CLOB      │
            └──┬──────────────┬───────────┬───────┘
   discovery ──┤  updater ────┤           │
   archiver  ──┘  (prices)    │           │
                              │           │
   ┌──────────┐   ┌────────┐  │   ┌───────┴──────┐   ┌─────────────┐
   │ Postgres │◄──┤ bots   │◄─┘   │ API (FastAPI)│◄──┤ web (Next.js)│◄── you
   └──────────┘   │ finder │      │ + trading SDK│   └─────────────┘
        ▲         └────────┘      └──────┬───────┘
        └────────────────────────────────┘
```

## Components

| Service | What it does |
| - | - |
| `web` | Light-mode terminal UI (Next.js). Proxies `/api/*` to the API so the session cookie stays first-party. |
| `api` | FastAPI: login, market data, order books, order entry, portfolio and arbitrage P&L. |
| `discovery` | Sweeps all active events (keyset pagination, full sweep every 6h, newest-first check every 5 min), stores new markets, then backfills each market's price history (hourly for the last 30 days, 12-hourly before that). |
| `updater` | Rotates through active markets, least recently updated first, 100 markets per Gamma request. A market is refreshed at most every 3 minutes; when nothing is due the bot idles. Each refresh records the Yes price for the current hour. |
| `archiver` | Every 5 minutes, archives markets past their end date (or closed early), records the resolved outcome, and drops their correlations. |
| `finder` | Every 30 minutes, per category: pairs markets whose questions are similar (TF-IDF, top 25 neighbours), keeps pairs whose start dates are within 30 days, aligns both price series from the later start date, and stores the Pearson correlation of prices and of price changes. |

### How correlation is measured

For each candidate pair in the same category:

1. **Start window.** Start dates must be within 30 days of each other. The later
   start date becomes the start of the comparison for both markets.
2. **Common grid.** Both Yes-price series are sampled hourly (12-hourly for
   windows over 31 days) from that start to now, forward-filling gaps.
3. **Scores.** *Correlation* is Pearson on price levels. *Change corr* is
   Pearson on period-to-period changes, which is harder to fool with two trending
   series. *Text match* is the question similarity that made them a candidate.
4. **Per market.** *Correlated* counts partners with |correlation| ≥
   `CORRELATION_THRESHOLD` (0.6). *Max corr* is the strongest signed correlation.

Pairs without enough overlapping history are still listed as text matches, with
an empty correlation.

### Being polite to Polymarket

Every process has a token bucket per host (Gamma 3 req/s, Data API 6 req/s,
CLOB 6 req/s), which is 10–30% of Polymarket's published limits. Requests retry
with exponential back-off, and a `429` pauses that host for its `Retry-After`.
Discovery uses keyset pagination, and the updater batches 100 markets per call.

### Market filters

* Events tagged with any of `EXCLUDED_TAGS` are skipped. The default list covers
  sports, esports and sports-like tags that sometimes lack the `sports` tag
  (`nfl`, `ufc`, `mma`, `soccer`, …).
* Markets whose trading window is shorter than `MIN_MARKET_LIFETIME_HOURS`
  (24h) are skipped. This removes the 5-minute and hourly crypto "Up or Down"
  series. They are created a day in advance, so the window is measured from
  `eventStartTime`, and they could never produce a meaningful correlation.
  Set the value to `0` to keep them.

## Trading

Trading uses Polymarket's unified Python SDK (`polymarket-client`). It detects
the wallet type automatically, including legacy Magic/email proxy wallets.

1. Export the private key of your Polymarket signer. For a Magic/email account,
   use polymarket.com → Settings → Export private key.
2. Copy your account wallet address from the Polymarket profile menu.
3. Set `POLYMARKET_PRIVATE_KEY` and `POLYMARKET_WALLET_ADDRESS` on the `api`
   service. Only the API container receives them.

Order entry supports limit orders (price and shares) and market orders (FAK:
spend pUSD to buy, or sell a number of shares, each with an optional price
limit). Every order goes through a review step before it is sent.

Orders placed while two markets are open side by side are saved as an
**arbitrage pair**. The Portfolio page (F2) shows each pair's legs, cost, current
value and P&L. Fills of market orders come from the order response, and resting
limit orders are re-checked when the page loads. Balance, positions and
transaction history come from Polymarket for the configured wallet.

Without these variables the terminal still runs, but read-only.

## Deploying on Coolify

1. Push this repository to your Git provider.
2. In Coolify: **New resource → Docker Compose**, pick the repository and
   `docker-compose.yml`.
3. Set the environment variables (see `.env.example`). Required:
   `DASHBOARD_PASSWORD`, `SESSION_SECRET` (`openssl rand -hex 32`) and
   `POSTGRES_PASSWORD`. For trading, also set the `POLYMARKET_*` variables.
4. In the **web** service's settings, set **Domains** to your domain with the
   container port appended, for example `https://poly.example.com:3000`. The
   `:3000` tells Coolify's proxy which port to forward to; visitors still use
   plain `https://poly.example.com`. Leave the other services without a domain.
   If you use Cloudflare's proxy, set its SSL mode to Full.
5. Deploy. The first discovery sweep takes about a minute. The initial
   price-history backfill for roughly 17k markets takes about an hour, and the
   finder fills in correlations on its next runs.

The tables are created on startup. Bots and the API take a Postgres advisory
lock while doing it, so all services can start at once.

## Running locally

Requirements: Python 3.11+, Node 20+, Postgres.

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp ../.env.example .env   # set DATABASE_URL, DASHBOARD_PASSWORD, SESSION_SECRET, COOKIE_SECURE=false
.venv/bin/uvicorn polyarb.api.main:app --port 8000
.venv/bin/python -m polyarb.bots discovery   # likewise: updater, archiver, finder
```

```bash
cd frontend
npm install
npm run dev   # http://localhost:3000, proxies to API_URL (default http://localhost:8000)
```

## Keyboard

| Key | Action |
| - | - |
| F1 / F2 / F3 | Markets / Portfolio / System |
| `/` | Search markets |
| ↑ ↓ (or j k), Enter | Move through the market list, open a market |
| Click a book level | Fill the order ticket with that price |

## Configuration reference

All settings are environment variables. See `backend/polyarb/config.py` for the
full list with defaults, including bot intervals (`DISCOVERY_INTERVAL_S`,
`UPDATER_MIN_INTERVAL_S`, `ARCHIVER_INTERVAL_S`, `FINDER_INTERVAL_S`), finder
parameters (`FINDER_NEIGHBORS`, `FINDER_MIN_SEMANTIC`,
`FINDER_START_WINDOW_DAYS`, `FINDER_MIN_POINTS`) and request budgets
(`GAMMA_RPS`, `DATA_API_RPS`, `CLOB_RPS`).
