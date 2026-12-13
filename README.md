# PolyArbitrage

A password-protected terminal for finding related Polymarket markets, spotting
logical arbitrage between them, and trading them as pairs. Sports and esports
markets are excluded.

```
            ┌──────────── Polymarket ─────────────┐
            │ Gamma API   Data API v2   CLOB      │
            └──┬──────────────┬───────────┬───────┘
   discovery ──┤  updater ────┤           │
   archiver  ──┘  (prices)    │           │
                              │           │
   ┌──────────┐   ┌────────┐  │   ┌───────┴──────┐   ┌─────────────┐
   │ Postgres │◄──┤ finder │◄─┘   │ API (FastAPI)│◄──┤ web (Next.js)│◄── you
   └──────────┘   │ scanner│      │ + trading SDK│   └─────────────┘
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
| `scanner` | Every minute: looks for sets of markets that pay more in the worst case than they cost (see below), checks the candidates against live order books, and sizes each one after taker fees. |

### How arbitrage is detected

Correlation finds related markets but never proves a profit. The scanner only
uses logical links that hold whatever happens, with no AI involved:

| Kind | Rule | Buy | Worst-case payout |
| - | - | - | - |
| Ladder | Same question apart from the threshold and the same end date, e.g. "above $2.80" and "above $3.00". The broader rung always wins when the narrower one does. | Yes on the broader rung, No on the narrower one | $1 |
| All No | Markets in one neg-risk event: at most one resolves Yes. | No on k of them | $(k − 1) |
| All Yes | A neg-risk event whose outcome list can't grow and is fully tracked: exactly one resolves Yes. | Yes on every outcome | $1 |

"Hit" and "reach" questions only count as ladders when they say which way the
price moves, e.g. "hit (HIGH) $76", because "Will gas hit $3.20 (Low)?" means a
fall.

Each minute the scanner screens every market with the top-of-book prices the
updater keeps, allowing 2¢ of slack for staleness. It then fetches live books for
the candidates and buys sets level by level for as long as each extra set still
profits after the taker fee (`rate × p × (1 − p)` per share, with the rate read
from each market). Opportunities above `ARB_MIN_PROFIT_USD` appear on the
Arbitrage page (F2), sorted by profit, with each leg's limit price and the
annualized return until the last leg ends. Opportunities that disappear stay
under "Recently gone" for 7 days.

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
**arbitrage pair**. The Portfolio page (F3) shows each pair's legs, cost, current
value and P&L. Fills of market orders come from the order response, and resting
limit orders are re-checked when the page loads. Balance, positions and
transaction history come from Polymarket for the configured wallet.

Without these variables the terminal still runs, but read-only.

## Deploying on Coolify

Follow [DEPLOY.md](DEPLOY.md). It walks through the AWS instance, Cloudflare
DNS and the Coolify resource, with a check after each step and fixes for the
common errors.

The tables are created on startup. Bots and the API take a Postgres advisory
lock while doing it, so all services can start at once.

## Running locally

Requirements: Python 3.11+, Node 20+, Postgres.

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp ../.env.example .env   # set DATABASE_URL, DASHBOARD_PASSWORD, SESSION_SECRET, COOKIE_SECURE=false
.venv/bin/uvicorn polyarb.api.main:app --port 8000
.venv/bin/python -m polyarb.bots discovery   # likewise: updater, archiver, finder, scanner
```

```bash
cd frontend
npm install
npm run dev   # http://localhost:3000, proxies to API_URL (default http://localhost:8000)
```

## Keyboard

| Key | Action |
| - | - |
| F1 / F2 / F3 / F4 | Markets / Arbitrage / Portfolio / System |
| `/` | Search markets |
| ↑ ↓ (or j k), Enter | Move through the market list, open a market |
| Click a book level | Fill the order ticket with that price |

## Configuration reference

All settings are environment variables. See `backend/polyarb/config.py` for the
full list with defaults, including bot intervals (`DISCOVERY_INTERVAL_S`,
`UPDATER_MIN_INTERVAL_S`, `ARCHIVER_INTERVAL_S`, `FINDER_INTERVAL_S`), finder
parameters (`FINDER_NEIGHBORS`, `FINDER_MIN_SEMANTIC`,
`FINDER_START_WINDOW_DAYS`, `FINDER_MIN_POINTS`), scanner parameters
(`SCANNER_INTERVAL_S`, `ARB_SCREEN_SLACK`, `ARB_MIN_PROFIT_USD`,
`ARB_DEFAULT_FEE_RATE`) and request budgets
(`GAMMA_RPS`, `DATA_API_RPS`, `CLOB_RPS`).
