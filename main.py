import analyst
import os
import rss_fetcher
import pandas as pd
from earnings_logic import fundamental_scorer , pdf_reader , pdf_analyst , sec_fetcher

watchlist = {"NVDA":["nvidia"],"AAPL":["apple"],"GOOGL" :["google", "alphabet"]}

pdf_results = []
news_results = []

for ticker,keywords in watchlist.items():
        articles = rss_fetcher.news_downloader(ticker,keywords)
        print(f"Found {len(articles)} news articles for {ticker}")

        for art in articles:
                text = f"{art['title']} - {art['summary']}"
                evaluation = analyst.news_analyst(ticker,text)

                row= {  "ticker": ticker,
                        "date": art['date'],
                        "title": art['title'],   
                } | evaluation

                news_results.append(row)

for ticker in watchlist:
        sec_report = sec_fetcher.fetch_sec_earnings(ticker)
        pdf_path = f"earnings_logic/pdfs/{ticker}.pdf"
        if sec_report:
                print(f"Analyzing SEC 8-K ({sec_report['filing_date']}) for {ticker}")
                pdf_data = pdf_analyst.analyse_pdf(sec_report["text"][:28000])
                pdf_results.append({"ticker": ticker, "accession": sec_report["accession"]} | pdf_data)
        elif os.path.exists(pdf_path):
                print(f"Analyzing local PDF for {ticker}")
                clean_text = pdf_reader.useful_pages(pdf_path)
                pdf_data = pdf_analyst.analyse_pdf(clean_text)
                pdf_results.append({"ticker": ticker, "accession": f"local_{ticker}"} | pdf_data)

news_df = pd.DataFrame(news_results)
os.makedirs("reports", exist_ok=True)
news_df.to_csv("reports/report.csv", index=False)

dashboard = pd.DataFrame({"ticker": list(watchlist.keys())})

if not news_df.empty:
        news_df["weighted_sentiment"] = news_df["sentiment"] * news_df["impact"]
        news_summary = (
                news_df.groupby("ticker",as_index=False).agg(
                        news_count=("sentiment","count"),
                        max_news_impact=("impact","max"),
                        weighted_sum=("weighted_sentiment","sum"),
                        impact_sum=("impact","sum")
                )       
        )
        news_summary["news_score"] = (
                news_summary["weighted_sum"] / news_summary["impact_sum"]
        ).round(1)
        news_summary = news_summary[["ticker","news_count","max_news_impact","news_score"]]
        dashboard = dashboard.merge(news_summary,on="ticker",how="left")

if pdf_results:
        pdf_df = pd.DataFrame(pdf_results)
        pdf_df = fundamental_scorer.fundamental_analysis(pdf_df)
        pdf_cols = [
                "ticker",
                "period_end_date",
                "fundamental_score",
                "outlook_rev_qoq_pct",
                "op_inc_yoy_pct",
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