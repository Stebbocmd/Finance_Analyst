import os

import pandas as pd

import analyst
from Fundamental_Analysis import history_manager

watchlist = {"NVDA": ["nvidia"], "AAPL": ["apple"], "GOOGL": ["google", "alphabet"]}

os.makedirs("reports", exist_ok=True)
news_df = analyst.sync_watchlist_news(watchlist)

dashboard = pd.DataFrame({"ticker": list(watchlist.keys())})

if not news_df.empty:
    news_df["weighted_sentiment"] = news_df["sentiment"] * news_df["impact"]
    news_summary = news_df.groupby("ticker", as_index=False).agg(
        news_count=("sentiment", "count"),
        max_news_impact=("impact", "max"),
        weighted_sum=("weighted_sentiment", "sum"),
        impact_sum=("impact", "sum"),
    )
    news_summary["news_score"] = (
        news_summary["weighted_sum"] / news_summary["impact_sum"]
    ).round(1)
    news_summary = news_summary[["ticker", "news_count", "max_news_impact", "news_score"]]
    dashboard = dashboard.merge(news_summary, on="ticker", how="left")

pdf_df = history_manager.sync_watchlist_fundamentals(list(watchlist.keys()))

if not pdf_df.empty:
    pdf_cols = [
        "ticker",
        "period_end_date",
        "quarters_cached",
        "fundamental_score",
        "mgmt_credibility",
        "last_guidance_surprise_pct",
        "rev_growth_trend",
        "op_margin_trend",
        "outlook_rev_qoq_pct",
        "op_inc_yoy_pct",
        "op_margin_pct",
        "margin_yoy_delta",
        "margin_outlook_delta",
        "liquidity_status",
        "runway_quarters",
        "balance_sheet_veto",
        "red_flag_count",
        "data_coverage",
    ]
    dashboard = dashboard.merge(pdf_df[pdf_cols], on="ticker", how="left")

dashboard.to_csv("reports/dashboard.csv", index=False)
print(dashboard.to_string(index=False))
