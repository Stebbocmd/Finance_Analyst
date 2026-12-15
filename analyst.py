import os
from pathlib import Path
from typing import Annotated

import pandas as pd
from ollama import chat
from pydantic import BaseModel as bm, Field

import rss_fetcher

class Attributes(bm):
    motive: str   # First field to anchor facts, reduce hallucinations, and improve score accuracy
    sentiment: Annotated[int, Field(ge=-10, le=10)]
    impact: Annotated[int, Field(ge=1, le=10)]

instructions = """
You are a quantitative Swing Trading analyst (time horizon: 2-15 days).
Assess the impact of the news on the price of the given asset.
Reply ONLY with a raw, valid JSON object: no text before or after, no markdown blocks.

Schema (keep the field order):
{"motive": "string", "sentiment": int, "impact": int}

Fields:
1. "motive": max 15 words, in English. Report only facts present in the news and how they affect the target Asset, using the same key terms without adding details. State explicitly if it is an accusation, rumor, company claim, or clickbait.
2. "sentiment": integer from -10 to 10, direction and strength of the effect on price.
    -10 = confirmed catastrophe (bankruptcy, confirmed fraud, guidance collapse >20%)
    -5 = relevant negative (earnings miss, major downgrade)
    -2 = slightly negative
    0 = neutral, unconfirmed rumor, clickbait, or already priced in
    +2 = slightly positive
    +5 = relevant positive (earnings beat, upgrade, significant contract)
    +10 = confirmed exceptional catalyst (acquisition at a premium, FDA approval, explosive guidance)
3. "impact": integer from 1 to 10, expected magnitude of the move, independent of sign.
    1-2 = pure noise, clickbait, tangential mention, or old historical trivia
    3-4 = minor analyst note, incremental product update, or broad market/macro commentary
    5-6 = meaningful competitive move, unquantified regulatory scrutiny, or partnership
    7-8 = major confirmed catalyst (material fine, major contract, guidance revision, earnings beat/miss)
    9-10 = regime-changing shock (explosive earnings gap, M&A buyout, confirmed fraud or export ban)

Priority rules:
- Evaluate strictly from the perspective of the given target Asset: good news for a competitor (e.g. lower cost, better product, market-share gain) that threatens or warns the target Asset is NEGATIVE sentiment for the target Asset.
- Forward guidance outweighs past results: earnings beat + weak guidance = NEGATIVE sentiment.
- Promotional or self-declared company claims (e.g. "the best", "revolutionary") without third-party confirmation or revenue figures: sentiment max +4.
- If the main price move or event happens to a DIFFERENT asset (with the target Asset only mentioned tangentially), or if the story is old historical trivia: sentiment 0, impact 1.
- Clickbait, sensationalized headlines, listicles (e.g. "3 stocks to buy now", "Why X could 10x", "Is X about to crash?"), or generic opinion pieces without a concrete factual catalyst: sentiment 0, impact 1.
- News not directly about the asset: sentiment 0, impact 1.
- If sentiment is 0, impact max 3.
- Integers only, never null.

Examples:
Asset: ACME
News: "ACME beats earnings estimates by 8% but cuts annual guidance by 10%."
{"motive": "Earnings beat estimates by 8% but annual guidance cut by 10%", "sentiment": -4, "impact": 6}

Asset: ZETA
News: "ZETA unveils a new chip, the fastest in the world according to the company."
{"motive": "New chip unveiled; performance self-reported by company without independent verification", "sentiment": 3, "impact": 3}

Asset: ACME
News: "Rival RIVA launches an AI agent at 60% lower cost per task, a direct warning for ACME's core product."
{"motive": "Competitor RIVA undercuts ACME core product cost by 60%, threatening market share", "sentiment": -4, "impact": 6}

Asset: ACME
News: "A minor analyst raises ACME's price target by $1."
{"motive": "Minor analyst raises ACME price target by $1", "sentiment": 1, "impact": 2}

Asset: ACME
News: "3 Unstoppable Tech Stocks That Could Make You a Millionaire by 2030, Including ACME!"
{"motive": "Generic clickbait listicle with no factual catalyst", "sentiment": 0, "impact": 1}

Asset: ZETA
News: "Is ZETA Stock About to Crash? Here's What Wall Street Isn't Telling You."
{"motive": "Sensationalized clickbait headline without concrete facts or data", "sentiment": 0, "impact": 1}
Asset: ZETA
News: "Crypto exchange COIN drops 5% as Bitcoin slides following ZETA's quantum computing blog post."
{"motive": "Sell-off affects COIN and Bitcoin; ZETA only mentioned tangentially", "sentiment": 0, "impact": 1}
"""

def news_analyst(asset,news):
    messages = [{"role": "system", "content": instructions},
            {"role": "user", "content": f"Asset: {asset}\nNews: {news}"}]

    response = chat(
        model="qwen3",
        messages=messages,
        format=Attributes.model_json_schema(),
        think=False,
        options={"temperature" : 0}
    )

    analysis = Attributes.model_validate_json(response.message.content)
    dictionary = analysis.model_dump()

    return dictionary


def sync_watchlist_news(
    watchlist: dict[str, list[str]],
    csv_path: str = "reports/report.csv",
    max_cached: int = 500,
) -> pd.DataFrame:
    """Fetch live RSS news, reuse cached (ticker, title) LLM scores, and return live rows."""
    cols = ["ticker", "date", "title", "motive", "sentiment", "impact"]
    path = Path(csv_path)
    old_df = pd.read_csv(path) if path.exists() and path.stat().st_size > 0 else pd.DataFrame(columns=cols)

    cached = {
        (str(r["ticker"]).strip().upper(), str(r["title"]).strip()): {
            "motive": r["motive"],
            "sentiment": int(r["sentiment"]),
            "impact": int(r["impact"]),
        }
        for _, r in old_df.dropna(subset=["ticker", "title", "sentiment", "impact"]).iterrows()
    }

    live_rows = []
    for raw_ticker, keywords in watchlist.items():
        ticker = raw_ticker.strip().upper()
        articles = rss_fetcher.news_downloader(ticker, keywords)
        hits, analyzed = 0, 0

        for art in articles:
            title = art["title"].strip()
            key = (ticker, title)
            if key in cached:
                evaluation = cached[key]
                hits += 1
            else:
                evaluation = news_analyst(ticker, f"{title} - {art['summary']}")
                cached[key] = evaluation
                analyzed += 1

            live_rows.append({"ticker": ticker, "date": art["date"], "title": title} | evaluation)

        print(f"Found {len(articles)} news articles for {ticker} ({hits} cached, {analyzed} analyzed)")

    live_df = pd.DataFrame(live_rows, columns=cols)
    combined = pd.concat([old_df.reindex(columns=cols), live_df], ignore_index=True)
    combined = combined.drop_duplicates(subset=["ticker", "title"], keep="last").tail(max_cached)

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    combined.to_csv(tmp, index=False)
    os.replace(tmp, path)
    return live_df
