from typing import Optional
from bs4 import BeautifulSoup as bs
import json
import requests

header = {"User-Agent": "Personal_Analyst stefanotisiii@gmail.com"}

database = "earnings_logic/pdfs/company_tickers.json"
with open(database, "r", encoding="utf-8") as f:
    data = json.load(f)

def get_cik(ticker):
    for entry in data.values():
        if entry['ticker'] == ticker.upper():
            return str(entry["cik_str"]).zfill(10)

def get_latest_earnings_url(cik):
    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    response = requests.get(url,headers=header,timeout=10)
    response.raise_for_status()
    sub = response.json()
    recent = sub["filings"]["recent"]

    for idx, form in enumerate(recent["form"]):
        if form=="8-K" and "2.02" in recent["items"][idx]:
            filing_date = recent["filingDate"][idx]
            accession = recent["accessionNumber"][idx]
            primary_doc = recent["primaryDocument"][idx]

            folder_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
            idx_resp = requests.get(f"{folder_url}/index.json",headers=header,timeout=10)
            idx_resp.raise_for_status()

            candidates = []
            for file_info in idx_resp.json()["directory"]["item"]:
                name = file_info.get("name","")
                low = name.lower()

                is_html= low.endswith((".htm", ".html"))
                is_junk = (name == primary_doc) or ("index" in low) or (name.startswith("R") and name[1:2].isdigit())

                if is_html and not is_junk:
                    candidates.append(file_info)

            if candidates:
                preferred = [
                    c for c in candidates
                    if any(tag in c["name"].lower() for tag in ("99-1", "99_1", "991", "ex99", "pr"))
                ]
                best = preferred[0] if preferred else max(candidates, key=lambda c: int(c.get("size") or 0))
                return {
                    "filing_date": filing_date,
                    "accession": accession,
                    "url": f"{folder_url}/{best['name']}",
                }

def fetch_sec_earnings(ticker: str):
    cik = get_cik(ticker)
    if not cik:
        return None
    meta = get_latest_earnings_url(cik)
    if not meta:
        return None
    html_resp = requests.get(meta["url"],headers=header,timeout=15)
    html_resp.raise_for_status()

    soup = bs(html_resp.content, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    for block in soup.find_all(["tr", "p", "div", "li", "h1", "h2", "h3"]):
        block.append("\n")

    keep_terms = (
        "revenue", "margin", "outlook", "guidance", "expect",
        "operating income", "cash", "debt", "investigation",
        "interim", "subpoena", "going concern",
    )
    raw_lines = [
        " ".join(line.split())
        for line in soup.get_text(separator=" ").splitlines()
        if line.strip()
    ]
    filtered_lines = [
        line for line in raw_lines
        if len(line) < 160 or any(term in line.lower() for term in keep_terms)
    ]
    clean_text = "\n".join(filtered_lines)

    return meta | {"text": clean_text}
    

if __name__ == "__main__":
    for ticker in ("NVDA", "GOOGL", "ANT"):
        res = fetch_sec_earnings(ticker)
        if res:
            print(f"\n=== {ticker} ({res['filing_date']}) ===")
            print("URL:", res["url"])
            print("Text length:", len(res["text"]))
            print("Preview:\n", res["text"][:400])
        else:
            print(f"\n=== {ticker}: not found on SEC EDGAR ===")
    
