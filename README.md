# Stock Watchlist Analyst

A modular, multi-analyst toolkit for monitoring a stock watchlist. Each module looks at the same stocks from a different angle (news sentiment, company fundamentals, price action), and a UI brings the results together in one place.

> **Status:** 🟢 implemented · 🟡 partially implemented · 🔴 planned

## Architecture

```
                    ┌──────────────────────────┐
                    │        Watchlist         │
                    └────────────┬─────────────┘
         ┌───────────────────────┼───────────────────────┐
         ▼                       ▼                       ▼
┌─────────────────┐   ┌─────────────────────┐   ┌──────────────────┐
│ 1. RSS / News   │   │ 2. Earnings Logic   │   │ 3. Technical     │
│    Sentiment    │   │    (Fundamentals)   │   │    Strategy      │
│  🟡             │   │  🟢                 │   │  🔴              │
└────────┬────────┘   └──────────┬──────────┘   └────────┬─────────┘
         └───────────────────────┼───────────────────────┘
                                 ▼
                    ┌──────────────────────────┐
                    │   4. UI / Dashboard      │
                    └──────────────────────────┘
```

## Modules

### 1. News Sentiment — `main_rss_fetcher_analyst`

Sentiment analysis of the news affecting the stocks in your watchlist.

- **Source:** Yahoo Finance news (RSS)
- **Model:** headlines and articles are analysed with [Qwen](https://github.com/QwenLM/Qwen)
- **FOMO measurer** 🔴 *(to be implemented)*: a metric gauging how much hype/fear-of-missing-out surrounds a ticker

### 2. Fundamental Analysis — `earnings_logic`

Acts as a fundamental analyst by reading the latest US company filings from [sec.gov](https://www.sec.gov/).

The pipeline is intentionally split so the LLM never does the maths:

| Step | Component | Responsibility |
|------|-----------|----------------|
| 1 | `pdf_reader` | Defines the keywords/terms to look for in the report and locates the relevant sections. |
| 2 | `pdf_analyst` | Fills in the predefined fields considered useful for the analysis. **To prevent LLM hallucinations, it only extracts numbers.** |
| 3 | `fundamental_scorer` | Takes the extracted figures and applies deterministic mathematical operations to assess whether the report is financially healthy. |

**Why this design?** LLMs are good at locating information in long documents but unreliable at arithmetic and prone to inventing values. Restricting the LLM to number extraction, and scoring with plain code, keeps the results auditable and reproducible.

### 3. Technical / Quant Analysis — `technical_strategy` 🔴

*(to be implemented)*

A technical/quant-style analyst that will:

- Download OHLCV (Open, High, Low, Close, Volume) price data
- Compute indicators and strategy signals
- Return a score together with some key indications

### 4. User Interface 🔴

A UI that helps the user organise and explore everything the project produces: sentiment, fundamental scores, and technical signals per ticker.

## Roadmap

- [x] News sentiment analysis with Qwen (Yahoo Finance)
- [x] SEC filing pipeline: `pdf_reader` → `pdf_analyst` → `fundamental_scorer`
- [ ] FOMO measurer
- [ ] Technical strategy module (OHLCV)
- [ ] UI

## Getting Started

```bash
git clone https://github.com/<your-username>/<your-repo>.git
cd <your-repo>
pip install -r requirements.txt
```

Edit your watchlist, then run the module you want:

```bash
python main_rss_fetcher_analyst.py      # news sentiment
python earnings_logic/run.py            # fundamental analysis
```

> Adjust the commands and paths above to match your actual repository layout.

## Disclaimer

This project is for research and educational purposes only and does not constitute financial advice.

## License

Add your license here (e.g. MIT).
