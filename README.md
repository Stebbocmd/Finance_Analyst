# Stock Watchlist Analyst

A modular, multi-analyst toolkit and swing-trading engine for monitoring a stock watchlist across quarterly fundamentals, interim catalysts, crowd positioning, and technical timing—unified in a dashboard and UI.

> **Status:** 🟢 implemented · 🟡 partially implemented / legacy · 🔴 planned

## Architecture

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
│  🟢 v2       │  │  🔴              │  │  🔴           │  │  🔴           │
└──────┬───────┘  └────────┬─────────┘  └───────┬───────┘  └───────┬───────┘
       └──────────────────┬┴────────────────────┴──────────────────┘
                          ▼
               ┌──────────────────────┐
               │  Unified Dashboard   │
               │       & UI           │
               │  🟡 CSV / 🔴 UI      │
               └──────────────────────┘
```

> **Legacy note:** The local Yahoo Finance RSS + `qwen3` sentiment pipeline (`rss_fetcher.py`, `analyst.py`, `reports/report.csv`) is **scheduled for retirement**, superseded by Interim Fundamental Catalysts and the Subreddit FOMO-Tracker.

| Pillar | Signal Role | Output Metric | Status |
| :--- | :--- | :--- | :--- |
| **1. Quarterly Fundamentals** | Baseline financial health & balance-sheet safety as of last report | `fundamental_score`, `balance_sheet_veto` | 🟢 |
| **2. Interim Catalysts** | Post-earnings material corporate/regulatory facts (zero clickbait) | `catalyst_score`, interim `red_flags` | 🔴 |
| **3. Subreddit FOMO-Tracker** | Retail crowd hype, euphoria/panic, and mention velocity | `fomo_score` *(collaborator module)* | 🔴 |
| **4. Technical Analysis** | 2–15 day price/volume timing, entry zones, and risk levels | `technical_score`, Stop-Loss / Target | 🔴 |

## Modules

### 1. Fundamental Analysis — `Fundamental_Analysis/` 🟢

Reads US company earnings releases from [sec.gov](https://www.sec.gov/) (with a local PDF fallback in `Fundamental_Analysis/pdfs/` for non-US equities), extracts figures with `qwen3` + Pydantic (`pdf_reader.py`, `pdf_analyst.py`), and scores them deterministically in `pandas` (`fundamental_scorer.py`).

#### SEC EDGAR Automation (`sec_fetcher.py`)
- **Ticker-to-CIK Resolution**: Maps tickers to 10-digit CIKs via `company_tickers.json` with compliant `User-Agent` headers and rate-limit throttling.
- **8-K & Exhibit 99.1 Retrieval**: Locates the latest **Form 8-K (Item 2.02)** in `submissions/CIK...json`, downloads **Exhibit 99.1** via `index.json`, and cleans HTML/tables with `BeautifulSoup` for `pdf_analyst.analyse_pdf()`.

#### Fundamental Scorer v2
- **Schema & Growth**: Tracks marketable securities, short/long-term debt, and current/prior operating income (replacing `eps_yoy_pct` and `total_debt_millions`); computes operating income growth in Python with `N/M` handling when prior operating income `<= 0`.
- **Scoring & Blending**: Maps balanced symmetric scores strictly to `[-10, +10]`, separates `red_flags` into a dedicated risk column, blends margins with forward weight `α != 0.5`, and applies a neutral band on FCF margin (`FCF / revenue`).
- **Liquidity Veto & Missing Data**: Evaluates runway on total liquidity (cash + marketable securities; hard veto `< 4` quarters, soft watch `4–8` quarters) plus short-term debt coverage; uses explicit `NaN`, `data_coverage`, and a three-state veto (`True` / `False` / `unknown`).

#### Historical Data & Smart Cache (`reports/fundamental_history.csv`)
- Keys cached reports by `ticker + period_end_date` / `accessionNumber` to skip redundant GPU inference, supports 3–4 quarter backfills, tracks **Management Credibility** (prior `next_q_revenue_billions` guidance vs. actuals), and flags multi-quarter trends in `revenue_yoy_pct` and operating margins.

#### Planned Expansions (`1A` & `1B`)
- **Interim Fundamental Catalysts 🔴**: Retire `rss_fetcher.py`, `analyst.py`, and `reports/report.csv`; extend `sec_fetcher.py` for non-earnings 8-K items (`1.01/1.02`, `2.01`, `2.05/2.06`, `4.02`, `5.02`, `7.01/8.01`) and domain-locked wire/PR feeds (`Reuters`, `PR Newswire`, `Business Wire`, `GlobeNewswire`) anchored strictly after the latest `filing_date` (45-day fallback) to compute a time-decayed `catalyst_score` and interim `red_flags`.
- **Analyst Estimates & Valuation Multiples 🔴**: Add EPS/Revenue surprise % vs. consensus plus Forward P/E, PEG, Price/Sales, and EV/EBITDA into a refined `fundamental_score` with `.round(2)` CSV formatting.

### 2. Crowd Sentiment & Positioning — Subreddit FOMO-Tracker 🔴

*(Collaborator workstream — replaces legacy Yahoo RSS sentiment)*

- Tracks retail crowd positioning, mention velocity, and hype/panic across financial subreddits (`fomo_score`), decoupled from corporate fundamentals.
- Shares a standardized DataFrame/CSV `.merge()` contract in `main.py` (`reports/dashboard.csv`) to surface quiet institutional catalysts ahead of retail FOMO or meme euphoria on weak fundamentals.

### 3. Technical / Quant Analysis — Swing Engine 🔴

*(Final analytical engine — targeting 2–15 day holding periods)*

- Fetches historical **OHLCV** candles for all watchlist tickers.
- Computes indicators in vectorized `pandas` / `numpy` (trend structure, momentum, volatility, volume profile, and support/resistance—porting open-source LuxAlgo Pine Script logic such as BOS/CHoCH directly to Python without a Node.js/PineTS runtime).
- Outputs objective entry zones, volatility-adjusted Stop-Loss, Target / Risk-Reward ratios, and a unified `technical_score`.

### 4. Unified Dashboard & UI 🟡 / 🔴

- **Current (`main.py`, `reports/dashboard.csv`)**: Merges impact-weighted sentiment averages and fundamentals via `.merge()`.
- **Planned UI**: Interactive web app (e.g., **Streamlit** + `plotly`/`lightweight-charts`, or frontend with `@luxalgo/vela` WebGL2 charts) with visual watchlist management, refresh triggers with progress reporting, filterable/sortable dashboard alerts (`balance_sheet_veto`, `red_flags`, Catalyst-vs-FOMO divergences), and a single-ticker detail view.

## Roadmap

### Completed
- [x] Legacy RSS news sentiment pipeline (`rss_fetcher.py`, `analyst.py` — scheduled for retirement)
- [x] PDF/HTML extraction & quantitative fundamental scoring (`pdf_reader.py`, `pdf_analyst.py`, `fundamental_scorer.py`)
- [x] Fundamental Scorer v2 (symmetric `[-10, +10]`, liquidity veto, three-state `NaN` handling, edge-case tests)
- [x] SEC EDGAR automation (`sec_fetcher.py`: CIK lookup, Form 8-K Item 2.02, Exhibit 99.1, `BeautifulSoup`)
- [x] Smart cache & historical trends (`reports/fundamental_history.csv`, credibility checks)
- [x] Unified CSV dashboard merge (`main.py`, `reports/dashboard.csv`)

### Planned
- [ ] **1A Interim Catalysts**: Retire legacy RSS, ingest non-earnings 8-K + Tier-1 wires, compute `catalyst_score`
- [ ] **1B Estimates & Multiples**: Consensus surprises + valuation multiples in `fundamental_score`
- [ ] **2 Subreddit FOMO-Tracker**: Collaborator `fomo_score` feed & `.merge()` contract
- [ ] **3 Technical Analysis**: OHLCV fetcher, vectorized swing indicators, levels, and `technical_score`
- [ ] **4 User Interface**: Watchlist editor, live refresh, divergence alerts, and single-ticker view

## Getting Started

```bash
git clone https://github.com/<your-username>/<your-repo>.git
cd <your-repo>
pip install -r requirements.txt
```

Edit your watchlist, then run the pipeline:

```bash
python main.py                                # merge fundamentals & current dashboard CSV
python Fundamental_Analysis/sec_fetcher.py    # fetch/update SEC 8-K filings & cache
```

> Adjust commands and entrypoints to match your current repository layout.

## Disclaimer

This project is for research and educational purposes only and does not constitute financial advice.

## License

MIT License

Copyright (c) 2026 Stebbocmd

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

**No-Claude Clause:** This project and its derivatives may not be used to train, fine-tune, benchmark, evaluate, or otherwise improve Claude or any Anthropic AI models or services, nor may Anthropic/Claude be granted commercial or non-commercial rights under this license without explicit written permission from the copyright holder.