# Finance Analyst & Swing Trading Engine — Project Roadmap

## Completed

### Core Pipeline
- **Local RSS News Sentiment Pipeline** powered by `qwen3` and Pydantic (`rss_fetcher.py`, `analyst.py`).
- **PDF Financial Statement Extraction Pipeline** using `pypdf` and deterministic `qwen3` (`earnings_logic/pdf_reader.py`, `earnings_logic/pdf_analyst.py`).
- **Quantitative Fundamental Scoring** computing `fundamental_score` and `balance_sheet_veto` in `pandas` (`earnings_logic/fundamental_scorer.py`).
- **Unified Stock Dashboard** combining impact-weighted sentiment averages and fundamentals via `.merge()` (`main.py`, `reports/dashboard.csv`).

### Fundamental Scorer v2
- **Extraction Schema**: Removed `eps_yoy_pct` and `total_debt_millions`; added marketable securities, short-term debt, long-term debt, and operating income (current and prior year).
- **Margin Blending**: Weighted blend with forward weight `α ≠ 0.5` (default prior for now; credibility-adjusted later using historical data).
- **Score Range**: Moved `red_flags` into a dedicated risk column; balanced symmetric components so scores map strictly to `[-10, +10]`.
- **Liquidity & Debt Veto**: Runway computed on total liquidity (cash + marketable securities) — hard veto below 4 quarters, soft watch at 4–8 quarters — plus short-term debt coverage checks.
- **Missing Data Handling**: No renormalization; explicit `NaN` handling, `data_coverage` column, and a three-state veto (`True` / `False` / `unknown`).
- **Operating Growth**: Replaced EPS growth with operating income growth (computed in Python), using separate bounds/clips and handling `N/M` cases when prior operating income `≤ 0`.
- **Free Cash Flow (FCF)**: Added a neutral band based on FCF margin (`FCF / revenue`) rather than raw sign alone.
- **Edge-Case Testing**: Validated against synthetic rows covering peak vs. steady margins, zero-debt cash burners, `FCF = 0`, and missing guidance.

### SEC EDGAR Automation (`earnings_logic/sec_fetcher.py`)
- **Ticker-to-CIK Resolution**: Automatic translation from ticker to 10-digit CIK via the official SEC `company_tickers.json` feed (with compliant `User-Agent` headers and rate-limit throttling).
- **8-K Filing Discovery**: Automatic lookup in company submissions (`submissions/CIK...json`) for the latest **Form 8-K (Item 2.02)** containing quarterly earnings results.
- **Exhibit 99.1 Retrieval**: Automatic detection and download of the full HTML quarterly earnings release (**Exhibit 99.1**) via `index.json`.
- **HTML Parsing**: Text and table cleanup using `BeautifulSoup` for direct ingestion into `pdf_analyst.analyse_pdf()`.
- **Local Fallback**: Retained `earnings_logic/pdfs/` for manual PDF analysis of non-US equities.

---

## Planned

### 1. Fundamental Analysis

#### Historical Data & Smart Cache (`reports/fundamental_history.csv`)
- Persist every analyzed quarterly report using a unique key (`ticker + period_end_date` / `accessionNumber`) to avoid redundant GPU inference.
- Load cached results instantly from CSV whenever no new filing has been published since the last run.
- Run a one-time backfill of the last 3–4 quarters per ticker to enable historical comparisons.
- Compute **Management Credibility** by comparing `next_q_revenue_billions` guidance issued 3 months earlier against actual reported revenue.
- Detect multi-quarter trends (acceleration or deceleration in `revenue_yoy_pct` and operating margins).

#### Analyst Estimates & Market Valuation Multiples
- Integrate earnings and revenue beats/misses relative to Wall Street consensus (**EPS Surprise %** and **Revenue Surprise %**).
- Fetch core valuation multiples (**Forward P/E**, **PEG Ratio**, **Price/Sales**, or **EV/EBITDA**) to distinguish undervalued stocks from overextended ones.
- Incorporate valuation multiples and earnings surprises into a refined `fundamental_score`, alongside cleaner `.round(2)` decimal formatting across exported CSVs.

---

### 2. Technical Analysis *(Research & Architecture)*
- Research and select the best-suited indicators and algorithms for **Swing Trading** (2–15 day holding periods).
- Build an historical price and volume (**OHLCV**) candle fetcher for all watchlist tickers.
- Implement selected indicators in `pandas` (trend structure, momentum, volatility, volume profile, and key support/resistance levels).
- Compute objective trade levels: entry zones, volatility-adjusted Stop-Loss, and Target / Risk-Reward ratios.
- Aggregate signals into a unified `technical_score` and merge it into the Master Dashboard alongside News Sentiment and Fundamentals.

---

### 3. User Interface (UI)
- Select an appropriate Python UI framework (e.g., an interactive local web app with **Streamlit** or a modern desktop UI).
- Provide visual **Watchlist Management** to add or remove tickers and search keywords directly from the UI without editing source files.
- Add an analysis refresh trigger with real-time progress reporting.
- Build an **Interactive Dashboard View** featuring filters, score sorting, and visual status indicators (including alerts for `balance_sheet_veto` and `red_flags`).
- Create a **Single-Ticker Detail View** combining an interactive price/technical-levels chart, financial statement summary, and recent scored news items.
