from datetime import datetime
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from Fundamental_Analysis import fundamental_scorer, pdf_analyst, pdf_reader, sec_fetcher
from Fundamental_Analysis.fundamental_scorer import NUMERIC_INPUT_COLS

DEFAULT_HISTORY_PATH = "reports/fundamental_history.csv"
DEFAULT_PDF_DIR = "Fundamental_Analysis/pdfs"

META_COLS = ["ticker", "period_end_date", "accession", "filing_date", "source"]
TEXT_COLS = ["summary", "red_flags"]
AUDIT_COLS = ["op_margin_pct", "promised_rev_prev_q_billions", "guidance_surprise_pct"]
HISTORY_COLS = META_COLS + TEXT_COLS + list(NUMERIC_INPUT_COLS) + AUDIT_COLS


# --- 1. Public Pipeline Entrypoints ---

def sync_watchlist_fundamentals(
    tickers: list[str],
    max_quarters: int = 4,
    csv_path: str = DEFAULT_HISTORY_PATH,
    pdf_dir: str = DEFAULT_PDF_DIR,
) -> pd.DataFrame:
    """Sync all tickers against the cache, attach credibility/trends, and score the latest quarter."""
    history_df = load_history(csv_path)
    for ticker in tickers:
        history_df = sync_ticker_history(ticker, history_df, max_quarters, csv_path, pdf_dir)

    latest_rows = []
    for raw in tickers:
        t_df = history_df[history_df["ticker"] == raw.strip().upper()]
        if not t_df.empty:
            metrics = compute_ticker_historical_metrics(t_df, max_quarters)
            latest_rows.append(t_df.iloc[-1].to_dict() | metrics)

    return fundamental_scorer.fundamental_analysis(pd.DataFrame(latest_rows)) if latest_rows else pd.DataFrame()


def sync_ticker_history(
    ticker: str,
    history_df: pd.DataFrame,
    max_quarters: int = 4,
    csv_path: str = DEFAULT_HISTORY_PATH,
    pdf_dir: str = DEFAULT_PDF_DIR,
) -> pd.DataFrame:
    """Ensure up to `max_quarters` recent filings for `ticker` are cached (SEC first, local PDF fallback)."""
    ticker = ticker.strip().upper()
    cik = sec_fetcher.get_cik(ticker)
    if cik:
        history_df, has_sec_data = _sync_sec(ticker, cik, history_df, max_quarters, csv_path)
        if has_sec_data:
            return history_df
    return _sync_local_pdfs(ticker, history_df, csv_path, pdf_dir)


# --- 2. Source Sync Helpers ---

def _cached_accessions(history_df: pd.DataFrame, ticker: str) -> set[str]:
    return set(history_df.loc[history_df["ticker"] == ticker, "accession"].dropna().astype(str))


def _append_quarter(
    history_df: pd.DataFrame,
    csv_path: str,
    ticker: str,
    accession: str,
    filing_date: str,
    source: str,
    extracted: dict,
) -> pd.DataFrame:
    row = {"ticker": ticker, "accession": accession, "filing_date": filing_date, "source": source} | extracted
    updated = pd.concat([history_df, pd.DataFrame([row])], ignore_index=True)
    return save_history(updated, csv_path)


def _sync_sec(
    ticker: str,
    cik: str,
    history_df: pd.DataFrame,
    max_quarters: int,
    csv_path: str,
) -> tuple[pd.DataFrame, bool]:
    candidates = sec_fetcher.list_earnings_8k_candidates(cik)
    cached = _cached_accessions(history_df, ticker)

    if candidates and candidates[0]["accession"] in cached and len(cached) >= max_quarters:
        print(f"[Cache Hit] {ticker}: using {len(cached)} cached quarters from {csv_path}")
        return history_df, True

    collected = 0
    for cand in candidates:
        if collected >= max_quarters:
            break
        acc = cand["accession"]
        if acc in cached:
            collected += 1
            continue

        exhibit = sec_fetcher.resolve_exhibit_url(cik, cand)
        if not exhibit:
            continue

        print(f"[SEC Fetch + LLM] Analyzing {ticker} 8-K ({cand['filing_date']}, {acc})")
        clean_text = sec_fetcher.download_and_clean_release(exhibit["url"])
        extracted = pdf_analyst.analyse_pdf(clean_text)
        history_df = _append_quarter(history_df, csv_path, ticker, acc, cand["filing_date"], "sec", extracted)
        cached.add(acc)
        collected += 1

    return history_df, (collected > 0 or bool(cached))


def _sync_local_pdfs(ticker: str, history_df: pd.DataFrame, csv_path: str, pdf_dir: str) -> pd.DataFrame:
    base = Path(pdf_dir)
    if not base.exists():
        return history_df

    pdfs = [p for p in [base / f"{ticker}.pdf", *sorted(base.glob(f"{ticker}_*.pdf"))] if p.is_file()]
    cached = _cached_accessions(history_df, ticker)

    for pdf_path in dict.fromkeys(p.resolve() for p in pdfs):
        acc = f"local_{ticker}_{hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:12]}"
        if acc in cached:
            print(f"[Cache Hit] {ticker}: local PDF {pdf_path.name} already cached")
            continue

        print(f"[Local PDF + LLM] Analyzing {pdf_path.name} for {ticker}")
        extracted = pdf_analyst.analyse_pdf(pdf_reader.useful_pages(str(pdf_path)))
        filing_date = extracted.get("period_end_date") or datetime.fromtimestamp(pdf_path.stat().st_mtime).strftime("%Y-%m-%d")
        history_df = _append_quarter(history_df, csv_path, ticker, acc, filing_date, "local_pdf", extracted)
        cached.add(acc)

    return history_df


# --- 3. Historical Financial Math (Credibility & Multi-Quarter Trends) ---

def compute_ticker_historical_metrics(ticker_df: pd.DataFrame, max_quarters: int = 4) -> dict:
    """Compute Management Credibility and multi-quarter Revenue YoY & Operating Margin trends."""
    if ticker_df is None or ticker_df.empty:
        return {
            "quarters_cached": 0,
            "mgmt_credibility": np.nan,
            "last_guidance_surprise_pct": np.nan,
            "rev_growth_trend": "insufficient_data",
            "op_margin_trend": "insufficient_data",
        }

    ordered = _prepare_history(ticker_df)
    window = ordered.tail(max_quarters)
    surprises = window["guidance_surprise_pct"].dropna()

    if surprises.empty:
        cred = np.nan
    else:
        scores = [1.0 if s >= -1.0 else float(np.clip(1.0 + (s + 1.0) / 10.0, 0.0, 1.0)) for s in surprises]
        cred = round(_recency_average(scores), 2)

    latest_surp = window["guidance_surprise_pct"].iloc[-1]
    last_surprise = np.nan if pd.isna(latest_surp) else round(float(latest_surp), 2)

    return {
        "quarters_cached": len(ordered),
        "mgmt_credibility": cred,
        "last_guidance_surprise_pct": last_surprise,
        "rev_growth_trend": _classify_trend(window["revenue_yoy_pct"], 1.5, "accelerating", "decelerating"),
        "op_margin_trend": _classify_trend(window["op_margin_pct"], 0.75, "expanding", "contracting"),
    }


def _recency_average(values) -> float:
    arr = np.asarray(values, dtype=float)
    return float(np.average(arr, weights=np.arange(1, len(arr) + 1, dtype=float)))


def _classify_trend(series: pd.Series, threshold: float, pos_label: str, neg_label: str) -> str:
    vals = pd.to_numeric(series, errors="coerce").dropna()
    if len(vals) < 2:
        return "insufficient_data"
    avg_step = _recency_average(vals.diff().dropna())
    if avg_step > threshold:
        return pos_label
    return neg_label if avg_step < -threshold else "stable"


# --- 4. CSV Storage & Deduplication ---

def load_history(csv_path: str = DEFAULT_HISTORY_PATH) -> pd.DataFrame:
    """Load persisted fundamental history CSV, or an empty canonical DataFrame if absent."""
    path = Path(csv_path)
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame(columns=HISTORY_COLS)
    raw = pd.read_csv(path, dtype={col: str for col in META_COLS + TEXT_COLS})
    return _prepare_history(raw)


def save_history(df: pd.DataFrame, csv_path: str = DEFAULT_HISTORY_PATH) -> pd.DataFrame:
    """Deduplicate, sort chronologically, enrich audit columns, and atomically write CSV."""
    clean = _prepare_history(df)
    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    serialized = clean.copy()
    serialized["red_flags"] = serialized["red_flags"].apply(lambda x: json.dumps(x, ensure_ascii=False))
    tmp = path.with_suffix(path.suffix + ".tmp")
    serialized.to_csv(tmp, index=False)
    os.replace(tmp, path)
    return clean


def _prepare_history(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=HISTORY_COLS)

    out = df.reindex(columns=HISTORY_COLS).copy()
    out["ticker"] = out["ticker"].fillna("").astype(str).str.strip().str.upper()
    for col in ("period_end_date", "accession", "filing_date", "source", "summary"):
        out[col] = out[col].fillna("").astype(str).str.strip()
    out["red_flags"] = out["red_flags"].apply(_parse_red_flags)
    out[NUMERIC_INPUT_COLS] = out[NUMERIC_INPUT_COLS].apply(pd.to_numeric, errors="coerce")

    # Sort oldest filing first so amended filings (newer filing_date) win on dedup.
    filing_dt = pd.to_datetime(out["filing_date"], errors="coerce")
    out = out.assign(_fdt=filing_dt).sort_values(["ticker", "_fdt"], kind="mergesort", na_position="first").drop(columns="_fdt")
    out = out.drop_duplicates(["ticker", "accession"], keep="last")
    out = out[~((out["period_end_date"] != "") & out.duplicated(["ticker", "period_end_date"], keep="last"))]

    # Sort strictly chronologically per ticker and compute per-quarter audit metrics.
    sort_dt = pd.to_datetime(out["period_end_date"], errors="coerce").fillna(pd.to_datetime(out["filing_date"], errors="coerce"))
    out = out.assign(_dt=sort_dt).sort_values(["ticker", "_dt"], kind="mergesort", na_position="last").reset_index(drop=True)

    with np.errstate(invalid="ignore"):
        safe_rev = out["current_q_revenue_billions"].where(out["current_q_revenue_billions"] > 0)
        out["op_margin_pct"] = (out["operating_income_millions"] / (safe_rev * 10.0)).round(2)

        prev_dt = out.groupby("ticker", sort=False)["_dt"].shift(1)
        is_adjacent = (out["_dt"] - prev_dt).dt.days.between(60, 125)
        prev_guid = out.groupby("ticker", sort=False)["next_q_revenue_billions"].shift(1)
        promised = prev_guid.where(is_adjacent & (prev_guid > 0))

        out["promised_rev_prev_q_billions"] = promised.round(2)
        out["guidance_surprise_pct"] = ((safe_rev - promised) / promised * 100.0).where(promised.notna() & safe_rev.notna()).round(2)

    out[list(NUMERIC_INPUT_COLS) + AUDIT_COLS] = out[list(NUMERIC_INPUT_COLS) + AUDIT_COLS].apply(pd.to_numeric, errors="coerce").round(2)
    return out[HISTORY_COLS]


def _parse_red_flags(val) -> list[str]:
    if isinstance(val, list):
        return [str(x) for x in val if str(x).strip()]
    text = "" if val is None or (isinstance(val, float) and np.isnan(val)) else str(val).strip()
    if not text or text.lower() in {"nan", "none", "[]"}:
        return []
    try:
        parsed = json.loads(text)
        return [str(x) for x in parsed if str(x).strip()] if isinstance(parsed, list) else [text]
    except (json.JSONDecodeError, TypeError):
        return [text]
