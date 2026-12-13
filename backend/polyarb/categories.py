"""Map Polymarket event tags to the sidebar categories, and decide exclusions."""

from .config import get_settings

# Ordered: the first category whose tag set intersects the event's tags wins.
CATEGORIES: list[tuple[str, str, set[str]]] = [
    ("crypto", "Crypto", {"crypto", "crypto-prices", "bitcoin", "ethereum", "solana", "xrp", "defi", "stablecoins"}),
    ("climate", "Climate & Weather", {"weather", "climate", "daily-temperature", "climate-science", "hurricanes"}),
    ("geopolitics", "Geopolitics", {"geopolitics", "middle-east", "ukraine", "russia", "iran", "israel", "china", "war"}),
    ("politics", "Politics", {"politics", "elections", "global-elections", "world-elections", "us-presidential-election", "trump", "primaries", "poltics"}),
    ("economy", "Economy", {"economy", "fed", "fed-rates", "fomc", "macro-indicators", "inflation", "cpi", "gdp", "Global-Rates"}),
    ("finance", "Finance", {"finance", "stocks", "equities", "business", "pre-market", "ipos", "commodities"}),
    ("tech", "Tech & AI", {"tech", "ai", "big-tech", "openai", "ai-rankings", "compute", "gpu-prices", "space", "science"}),
    ("culture", "Culture", {"pop-culture", "culture", "movies", "music", "awards", "celebrities", "tv", "oscars", "streamer"}),
    ("world", "World", {"world", "united-nations", "uk", "france", "mexico", "india", "europe"}),
    ("mentions", "Mentions", {"mentions"}),
]
OTHER = ("other", "Other")

CATEGORY_NAMES: dict[str, str] = {slug: name for slug, name, _ in CATEGORIES} | {OTHER[0]: OTHER[1]}


def tag_slugs(tags: list[dict] | None) -> list[str]:
    return [str(t.get("slug") or "").lower() for t in (tags or []) if t.get("slug")]


def is_excluded(slugs: list[str]) -> bool:
    return bool(get_settings().excluded_tag_set.intersection(slugs))


def classify(slugs: list[str]) -> str:
    s = set(slugs)
    for slug, _name, tags in CATEGORIES:
        if s & {t.lower() for t in tags}:
            return slug
    return OTHER[0]
