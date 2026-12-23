import re

import pandas as pd
import requests
from bs4 import BeautifulSoup as bs

ALLOWED_DOMAINS = ("reuters.com", "prnewswire.com", "businesswire.com", "globenewswire.com")
HEADER = {"User-Agent": "Mozilla/5.0"}
STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "its", "are",
    "was", "has", "have", "over", "amid", "says", "after", "into", "inc", "corp",
}


def fetch_raw_wires(ticker: str, keywords: list[str], since_date: str) -> list[dict]:
    sites = " OR ".join(f"site:{d}" for d in ALLOWED_DOMAINS)
    search_words = [ticker, *keywords]
    terms = " OR ".join(f'"{w}"' for w in search_words)
    url = "https://news.google.com/rss/search"
    params = {"q": f"({terms}) ({sites})", "hl": "en-US", "gl": "US", "ceid": "US:en"}

    response = requests.get(url, params=params, headers=HEADER, timeout=10)
    response.raise_for_status()
    soup = bs(response.content, "xml")

    filtered_wires = []
    for art in soup.find_all("item"):
        source_tag = art.find("source")
        if not source_tag:
            continue

        source_url = (source_tag.get("url") or "").lower()
        if not any(d in source_url for d in ALLOWED_DOMAINS):
            continue

        raw_date = art.pubDate.text if art.pubDate else ""
        parsed_dt = pd.to_datetime(raw_date, utc=True, errors="coerce")
        if pd.isna(parsed_dt):
            continue
        pub_date = parsed_dt.strftime("%Y-%m-%d")
        if pub_date <= since_date:
            continue

        title = art.title.text.strip() if art.title else ""
        if not any(w.lower() in title.lower() for w in search_words):
            continue

        filtered_wires.append({
            "date": pub_date,
            "source": source_tag.text.strip(),
            "title": title,
        })

    return filtered_wires


def _title_words(title: str, ignore_words: set[str]) -> set[str]:
    clean = title.rsplit(" - ", 1)[0].lower()
    tokens = re.findall(r"[a-z0-9]+", clean)
    return {w for w in tokens if len(w) >= 3 and w not in STOPWORDS and w not in ignore_words}


def deduplicate_events(
    events: list[dict],
    ignore_words: list[str] | tuple[str, ...] = (),
    max_days_apart: int = 3,
    threshold: float = 0.55,
) -> list[dict]:
    ignored = {w.lower() for phrase in ignore_words for w in re.findall(r"[a-z0-9]+", phrase.lower())}
    kept: list[dict] = []
    seen: list[tuple[pd.Timestamp, set[str]]] = []

    for event in events:
        dt = pd.to_datetime(event["date"], errors="coerce")
        words = _title_words(event["title"], ignored)

        is_dup = False
        if words and pd.notna(dt):
            for seen_dt, seen_words in seen:
                if abs((dt - seen_dt).days) <= max_days_apart and seen_words:
                    overlap = len(words & seen_words) / len(words | seen_words)
                    if overlap >= threshold:
                        is_dup = True
                        break

        if not is_dup:
            kept.append(event)
            if words and pd.notna(dt):
                seen.append((dt, words))

    return kept


def fetch_wires(ticker: str, keywords: list[str], since_date: str) -> list[dict]:
    raw = fetch_raw_wires(ticker, keywords, since_date)
    raw.sort(key=lambda e: 0 if "reuters" in e["source"].lower() else 1)
    unique = deduplicate_events(raw, ignore_words=[ticker, *keywords])
    return sorted(unique, key=lambda e: e["date"], reverse=True)


if __name__ == "__main__":
    raw_wires = fetch_raw_wires("NVDA", ["nvidia"], "2026-11-17")
    unique_wires = fetch_wires("NVDA", ["nvidia"], "2026-11-17")
    print(f"Raw: {len(raw_wires)} -> Deduplicated: {len(unique_wires)} wire items since 2026-11-17")
    for w in unique_wires[:5]:
        print(" ", w)
