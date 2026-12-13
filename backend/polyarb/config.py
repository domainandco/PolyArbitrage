"""Runtime configuration, read from environment variables (and an optional .env file)."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_EXCLUDED_TAGS = (
    "sports,esports,nfl,nba,mlb,nhl,ncaa,football,soccer,basketball,baseball,hockey,"
    "tennis,golf,cricket,f1,formula-1,boxing,mma,ufc,combat-sports,mixed-martial-arts,"
    "olympics,chess,games"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- core -------------------------------------------------------------
    database_url: str = "postgresql+asyncpg://polyarb:polyarb@localhost:5432/polyarb"
    log_level: str = "INFO"

    # --- dashboard auth ---------------------------------------------------
    dashboard_password: str = ""
    session_secret: str = ""
    session_max_age_hours: int = 24 * 7
    cookie_secure: bool = True

    # --- Polymarket endpoints --------------------------------------------
    gamma_url: str = "https://gamma-api.polymarket.com"
    clob_url: str = "https://clob.polymarket.com"
    data_api_url: str = "https://data-api.polymarket.com"
    user_agent: str = "PolyArbitrage/1.0"

    # Per-process request budgets (requests/second). Each bot runs in its own
    # process, so the sum across bots stays well below Polymarket's limits.
    gamma_rps: float = 3.0
    clob_rps: float = 6.0
    data_api_rps: float = 6.0

    # --- market filters ---------------------------------------------------
    # Comma-separated tag slugs; empty means DEFAULT_EXCLUDED_TAGS.
    excluded_tags: str = ""
    # Markets that live shorter than this (end - start) are skipped. Keeps out the
    # 5m/15m/hourly recurring series that cannot produce meaningful correlations.
    min_market_lifetime_hours: float = 24.0

    # --- bot cadence ------------------------------------------------------
    discovery_interval_s: int = 300
    discovery_full_sweep_every_s: int = 6 * 3600
    backfill_batch: int = 200
    updater_batch: int = 100
    updater_min_interval_s: int = 180
    updater_idle_sleep_s: int = 15
    archiver_interval_s: int = 300
    finder_interval_s: int = 1800

    # --- opportunities finder --------------------------------------------
    finder_neighbors: int = 25
    finder_min_semantic: float = 0.25
    finder_start_window_days: int = 30
    finder_min_points: int = 12
    correlation_threshold: float = 0.6

    # --- arbitrage scanner ----------------------------------------------
    scanner_interval_s: int = 60
    # Candidates within this many dollars of breaking even (on top-of-book
    # prices from the updater) get their live order books checked.
    arb_screen_slack: float = 0.02
    # Opportunities below this total profit (after fees) are not listed.
    arb_min_profit_usd: float = 0.5
    # Taker fee rate assumed when Gamma doesn't say (the "Other / General" rate).
    arb_default_fee_rate: float = 0.05
    arb_keep_gone_days: int = 7

    # --- trading (Polymarket unified SDK) --------------------------------
    polymarket_private_key: str = Field(default="", repr=False)
    polymarket_wallet_address: str = ""
    polymarket_relayer_api_key: str = Field(default="", repr=False)
    polymarket_relayer_api_key_address: str = ""

    @property
    def excluded_tag_set(self) -> set[str]:
        raw = self.excluded_tags.strip() or DEFAULT_EXCLUDED_TAGS
        return {t.strip().lower() for t in raw.split(",") if t.strip()}

    @property
    def trading_enabled(self) -> bool:
        return bool(self.polymarket_private_key and self.polymarket_wallet_address)


@lru_cache
def get_settings() -> Settings:
    return Settings()
