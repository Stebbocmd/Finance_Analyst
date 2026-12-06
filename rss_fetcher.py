import requests
from bs4 import BeautifulSoup as bs

def news_downloader(ticker,keywords):
    url= f"https://finance.yahoo.com/rss/headline?s={ticker}"
    header = {"User-Agent": "Mozilla/5.0"}

    response = requests.get(url,headers=header,timeout=10)
    response.raise_for_status() # Block the program if site error (404)
    soup = bs(response.content, "xml")
    articles = soup.find_all("item")

    filtered_news = []

    for art in articles:
        title = art.title.text if art.title else ""
        summary = art.description.text if art.description else ""
        date = art.pubDate.text if art.pubDate else ""

        complete_news = f"{title} {summary}".lower()

        if any(word.lower() in complete_news for word in keywords):
            filtered_news.append({
                "date": date,
                "title": title,
                "summary": summary,
            })

    return filtered_news