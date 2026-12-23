# Finance Analyst & Swing Trading Engine — Project Roadmap

## Completed

### Core Pipeline
- **Local RSS News Sentiment Pipeline** *(legacy — scheduled for retirement; superseded by Interim Fundamental Catalysts + Subreddit FOMO-Tracker)* powered by `qwen3` and Pydantic (`rss_fetcher.py`, `analyst.py`).
- **PDF Financial Statement Extraction Pipeline** using `pypdf` and deterministic `qwen3` (`Fundamental_Analysis/pdf_reader.py`, `Fundamental_Analysis/pdf_analyst.py`).
- **Quantitative Fundamental Scoring** computing `fundamental_score` and `balance_sheet_veto` in `pandas` (`Fundamental_Analysis/fundamental_scorer.py`).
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

### SEC EDGAR Automation (`Fundamental_Analysis/sec_fetcher.py`)
- **Ticker-to-CIK Resolution**: Automatic translation from ticker to 10-digit CIK via the official SEC `company_tickers.json` feed (with compliant `User-Agent` headers and rate-limit throttling).
- **8-K Filing Discovery**: Automatic lookup in company submissions (`submissions/CIK...json`) for the latest **Form 8-K (Item 2.02)** containing quarterly earnings results.
- **Exhibit 99.1 Retrieval**: Automatic detection and download of the full HTML quarterly earnings release (**Exhibit 99.1**) via `index.json`.
- **HTML Parsing**: Text and table cleanup using `BeautifulSoup` for direct ingestion into `pdf_analyst.analyse_pdf()`.
- **Local Fallback**: Retained `Fundamental_Analysis/pdfs/` for manual PDF analysis of non-US equities.

#### Historical Data & Smart Cache (`reports/fundamental_history.csv`)
- Persist every analyzed quarterly report using a unique key (`ticker + period_end_date` / `accessionNumber`) to avoid redundant GPU inference.
- Load cached results instantly from CSV whenever no new filing has been published since the last run.
- Run a one-time backfill of the last 3–4 quarters per ticker to enable historical comparisons.
- Compute **Management Credibility** by comparing `next_q_revenue_billions` guidance issued 3 months earlier against actual reported revenue.
- Detect multi-quarter trends (acceleration or deceleration in `revenue_yoy_pct` and operating margins).
---

## Planned

### Target 4-Pillar Architecture

```text
                        ┌──────────────────────────┐
                        │     Watchlist Tickers    │
                        └────────────┬─────────────┘
       ┌──────────────────┬──────────┴──────────┬──────────────────┐
       ▼                  ▼                     ▼                  ▼
┌──────────────┐  ┌──────────────────┐  ┌───────────────┐  ┌───────────────┐
│ 1. Quarterly │  │ 2. Interim       │  │ 3. Subreddit  │  │ 4. Technical  │
│ Fundamentals │─▶│    Catalysts     │  │ FOMO-Tracker  │  │    Analysis   │
│ (8-K 2.02)   │  │ (8-K + Wires/PR) │  │ (Collaborator)│  │ (Final Engine)│
└──────┬───────┘  └────────┬─────────┘  └───────┬───────┘  └───────┬───────┘
       └──────────────────┬┴────────────────────┴──────────────────┘
                          ▼
               ┌──────────────────────┐
               │  Unified Dashboard   │
               │       & UI           │
               └──────────────────────┘
```

| Pillar | Signal Role | Output Metric |
| :--- | :--- | :--- |
| **1. Quarterly Fundamentals** | Baseline financial health & balance-sheet safety as of last report | `fundamental_score`, `balance_sheet_veto` |
| **2. Interim Catalysts** | Post-earnings material corporate/regulatory facts (zero clickbait) | `catalyst_score`, interim `red_flags` |
| **3. Subreddit FOMO-Tracker** | Retail crowd hype, euphoria/panic, and mention velocity | `fomo_score` *(collaborator module)* |
| **4. Technical Analysis** | 2–15 day price/volume timing, entry zones, and risk levels | `technical_score`, Stop-Loss / Target |

---

### 1. Fundamental Analysis Expansion (`Fundamental_Analysis/`)

#### 1A. Interim Fundamental Catalysts *(Replaces Yahoo RSS Pipeline)*
- **Retire Legacy Yahoo RSS Sentiment**: Remove `rss_fetcher.py`, `analyst.py`, and `reports/report.csv` to eliminate retail clickbait, duplicate syndication bias, and overlap with the Subreddit FOMO-Tracker.
- **Non-Earnings SEC Form 8-K Fetcher**: Extend `Fundamental_Analysis/sec_fetcher.py` (`submissions/CIK...json`) to ingest material interim filings beyond `Item 2.02` (`Item 1.01/1.02` definitive agreements, `2.01` M&A, `2.05/2.06` restructurings/impairments, `4.02` restatements, `5.02` executive/board changes, `7.01/8.01` guidance, legal, or export-control disclosures).
- **Tier-1 Wire & Official PR Feed**: Add a domain-locked factual RSS fetcher (`Reuters`, `PR Newswire`, `Business Wire`, `GlobeNewswire`) with event deduplication to capture external fundamental shocks (antitrust rulings, tariffs, supplier/customer catalysts, and non-US equities) with zero opinion/listicle noise.
- **Post-Earnings Window Anchoring**: Filter strictly for events published **after** each ticker's latest quarterly `filing_date` in `reports/fundamental_history.csv` (with a 45-day fallback lookback when uncached), isolating post-earnings fundamental drift.
- **Structured Extraction & Deterministic Scoring**: Restrict `qwen3` + Pydantic to factual classification (`is_material_fact`, `event_category`, `affected_driver`, `direction`, `materiality_tier`, and interim `red_flags`), computing a time-decayed `catalyst_score` deterministically in Python.

#### 1B. Analyst Estimates & Market Valuation Multiples
- Integrate earnings and revenue beats/misses relative to Wall Street consensus (**EPS Surprise %** and **Revenue Surprise %**).
- Fetch core valuation multiples (**Forward P/E**, **PEG Ratio**, **Price/Sales**, or **EV/EBITDA**) to distinguish undervalued stocks from overextended ones.
- Incorporate valuation multiples and earnings surprises into a refined `fundamental_score`, alongside cleaner `.round(2)` decimal formatting across exported CSVs.

---

### 2. Crowd Sentiment & Positioning — Subreddit FOMO-Tracker *(Collaborator Workstream)*
- Track retail crowd positioning, mention velocity, and hype/panic across financial subreddits (`fomo_score`), keeping retail sentiment strictly decoupled from corporate fundamentals.
- Define a standardized DataFrame/CSV `.merge()` contract in `main.py` (`reports/dashboard.csv`) so `fundamental_score` and `catalyst_score` can be compared directly against `fomo_score` (spotting quiet institutional catalysts before retail FOMO spikes, or flagging meme euphoria on weak fundamentals).

---

### 3. Technical Analysis *(Final Analytical Engine)*
- Research and select the best-suited indicators and algorithms for **Swing Trading** (2–15 day holding periods).
- Build a historical price and volume (**OHLCV**) candle fetcher for all watchlist tickers.
- Implement selected indicators purely in vectorized `pandas` / `numpy` (trend structure, momentum, volatility, volume profile, and key support/resistance — porting any desired open-source LuxAlgo Pine Script formulas such as market structure / BOS-CHoCH directly into Python rather than adding a Node.js/PineTS runtime).
- Compute objective trade levels: entry zones, volatility-adjusted Stop-Loss, and Target / Risk-Reward ratios.
- Aggregate signals into a unified `technical_score` and merge it into the Master Dashboard alongside Quarterly Fundamentals, Interim Catalysts, and Reddit FOMO.

---

### 4. User Interface (UI)
- Select an appropriate UI framework (e.g., an interactive Python web app with **Streamlit** + `plotly`/`lightweight-charts`, or a web frontend capable of embedding **Vela by LuxAlgo** `@luxalgo/vela` WebGL2 charts).
- Provide visual **Watchlist Management** to add or remove tickers and ecosystem aliases directly from the UI without editing source files.
- Add an analysis refresh trigger with real-time progress reporting.
- Build an **Interactive Dashboard View** featuring filters, score sorting, and visual status indicators (including alerts for `balance_sheet_veto`, `red_flags`, and Catalyst-vs-FOMO divergences).
- Create a **Single-Ticker Detail View** combining an interactive price/technical-levels chart, financial statement summary, recent material catalysts (8-K / Tier-1 wires), and Reddit FOMO trends.
