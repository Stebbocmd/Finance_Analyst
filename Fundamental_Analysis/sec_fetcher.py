import json
import time
import warnings
from pathlib import Path
from typing import Optional

import requests
from bs4 import BeautifulSoup as bs, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore",category=XMLParsedAsHTMLWarning)
MATERIAL_8K_ITEMS= {"1.01","1.02","2.01","2.05","2.06","4.02","5.02","7.01","8.01"}
HEADER = {"User-Agent": "Personal_Analyst stefanotisiii@gmail.com"}
SEC_RATE_LIMIT_SECONDS = 0.15
EXHIBIT_TAGS = ("99-1", "99_1", "991", "ex99", "pr")
KEEP_TERMS = (
    "revenue", "sales", "gross", "margin", "cost of", "outlook", "guidance", "expect",
    "operating income", "cash", "debt", "assets", "liabilities", "securities",
    "activities", "three months", "ended", "investigation", "interim", "subpoena", "going concern",
)

_TICKER_DB = Path(__file__).resolve().parent / "pdfs" / "company_tickers.json"
with open(_TICKER_DB, "r", encoding="utf-8") as f:
    _TICKERS = json.load(f)


def _sec_get(url: str, timeout: int = 10) -> requests.Response:
    if SEC_RATE_LIMIT_SECONDS > 0:
        time.sleep(SEC_RATE_LIMIT_SECONDS)
    resp = requests.get(url, headers=HEADER, timeout=timeout)
    resp.raise_for_status()
    return resp


def get_cik(ticker: str) -> Optional[str]:
    target = ticker.upper()
    for entry in _TICKERS.values():
        if entry["ticker"] == target:
            return str(entry["cik_str"]).zfill(10)
    return None

def list_interim_8k_candidates(cik:str,since_date: str) -> list[dict]:
    recent = _sec_get(f"https://data.sec.gov/submissions/CIK{cik}.json").json()["filings"]["recent"]
    candidates = []
    for i, form in enumerate(recent["form"]):
        if form not in ("8-K","8-K/A"):
            continue
        if recent["filingDate"][i] <= since_date:
            continue
        topic = recent["items"][i].split(",")
        if "2.02" in topic:
            continue 
        matched = [code for code in topic if code in MATERIAL_8K_ITEMS]
        if not matched:
            continue
        candidates.append({"filing_date": recent["filingDate"][i],"accession": recent["accessionNumber"][i],"primary_doc": recent["primaryDocument"][i],"items": matched})

    return candidates

    
def list_earnings_8k_candidates(cik: str) -> list[dict]:
    """Fetch submissions JSON once and return all 8-K (Item 2.02) filings newest-first."""
    recent = _sec_get(f"https://data.sec.gov/submissions/CIK{cik}.json").json()["filings"]["recent"]
    return [
        {
            "filing_date": recent["filingDate"][i],
            "accession": recent["accessionNumber"][i],
            "primary_doc": recent["primaryDocument"][i],
        }
        for i, form in enumerate(recent["form"])
        if form == "8-K" and "2.02" in recent["items"][i]
    ]


def resolve_exhibit_url(cik: str, candidate: dict) -> Optional[dict]:
    """Locate Exhibit 99.1 HTML inside an 8-K filing directory via index.json."""
    accession = candidate["accession"]
    primary_doc = candidate.get("primary_doc", "")
    folder_url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
    items = _sec_get(f"{folder_url}/index.json").json()["directory"]["item"]

    html_files = [
        item for item in items
        if (name := item.get("name", "")).lower().endswith((".htm", ".html"))
        and name != primary_doc
        and "index" not in name.lower()
        and not (name.startswith("R") and name[1:2].isdigit())
    ]
    if not html_files:
        return None

    preferred = [f for f in html_files if any(tag in f["name"].lower() for tag in EXHIBIT_TAGS)]
    best = preferred[0] if preferred else max(html_files, key=lambda c: int(c.get("size") or 0))
    return {"filing_date": candidate["filing_date"], "accession": accession, "url": f"{folder_url}/{best['name']}"}


def clean_release_html(content: bytes | str,filter_lines: bool = True) -> str:
    """Clean Exhibit 99.1 HTML, keeping each table row on one pipe-separated line."""
    try:
        soup = bs(content, "lxml")
    except Exception:
        soup = bs(content, "html.parser")

    for tag in soup(["script", "style"]):
        tag.decompose()

    for tr in soup.find_all("tr"):
        if tr.find("tr"):  # Skip outer layout tables containing nested rows
            continue
        cells = [" ".join(td.get_text(" ", strip=True).split()) for td in tr.find_all(["td", "th"], recursive=False)]
        cells = [c for c in cells if c and c != "$"]
        tr.replace_with(f"\n{' | '.join(cells)}\n" if cells else "\n")

    for block in soup.find_all(["p", "div", "li", "h1", "h2", "h3"]):
        block.append("\n")

    raw_lines = [" ".join(line.split()) for line in soup.get_text(separator=" ").splitlines() if line.strip()]
    if not filter_lines:
        return "\n".join(raw_lines)
    kept = [line for line in raw_lines if len(line) < 220 or any(t in line.lower() for t in KEEP_TERMS)]
    return "\n".join(kept)


def download_and_clean_release(url: str) -> str:
    """Download an Exhibit 99.1 HTML release and clean tables/text for LLM extraction."""
    return clean_release_html(_sec_get(url, timeout=15).content)

def fetch_interim_8k_text(cik:str , candidate: dict) -> str:
    accession_clean = candidate["accession"].replace("-","")
    folder_url= f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession_clean}"
    parts = []

    primary_doc = candidate.get("primary_doc","")
    if primary_doc:
        raw_html = _sec_get(f"{folder_url}/{primary_doc}",timeout=15).content
        parts.append(clean_release_html(raw_html,filter_lines=False))
    items = _sec_get(f"{folder_url}/index.json").json()["directory"]["item"]
    for item in items:
        name = item.get("name","")
        if name==primary_doc or "index" in name.lower() or not name.lower().endswith((".htm",".html")):
            continue
        if any(tag in name.lower() for tag in EXHIBIT_TAGS):
            exhibit_html = _sec_get(f"{folder_url}/{name}",timeout=15).content
            parts.append(clean_release_html(exhibit_html,filter_lines=False))
            break
    return "\n\n".join(parts)

def get_latest_earnings_url(cik: str) -> Optional[dict]:
    """Backwards-compatible helper returning the latest 8-K (Item 2.02) Exhibit 99.1 metadata."""
    for candidate in list_earnings_8k_candidates(cik):
        if resolved := resolve_exhibit_url(cik, candidate):
            return resolved
    return None


def fetch_sec_earnings(ticker: str) -> Optional[dict]:
    """Convenience wrapper returning the latest single-quarter SEC earnings release text."""
    cik = get_cik(ticker)
    meta = get_latest_earnings_url(cik) if cik else None
    return (meta | {"text": download_and_clean_release(meta["url"])}) if meta else None

def fetch_sec_interim_8ks(ticker: str,since_date: str) -> list[dict]:
    cik = get_cik(ticker)
    if not cik: return []
    results = []
    for cand in list_interim_8k_candidates(cik,since_date):
        text = fetch_interim_8k_text(cik,cand)
        if text:
            cand["text"] = text
            results.append(cand)
    return results

if __name__ == "__main__":
    for ticker, last_earnings in [("NVDA", "2026-11-17"), ("AAPL", "2026-11-02"), ("GOOGL","2026-10-28")]:
        filings = fetch_sec_interim_8ks(ticker, last_earnings)
        print(f"{ticker}: {len(filings)} interim 8-K(s) -> {[ (f['filing_date'], f['items'],
        len(f['text'])) for f in filings ]}")
