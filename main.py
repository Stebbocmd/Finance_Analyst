import analyst
import rss_fetcher
import pandas as pd

watchlist = {"NVDA":["nvidia"],"ANT":["anthropic"],"GOOGL" :["google", "alphabet"]}

results = []

for ticker,keywords in watchlist.items():
        articles = rss_fetcher.news_downloader(ticker,keywords)
        print(f"Found {len(articles)} news articles for {ticker}")

for art in articles[:5]:
        text = f"{art['title']} - {art['summary']}"
        evaluation = analyst.news_analyst(ticker,text)

        row= {  "ticker": ticker,
                "date": art['date'],
                "title": art['title'],   
        } | evaluation

        results.append(row)


df = pd.DataFrame(results)
df.to_csv("reports/report.csv", index=False)
print(df)