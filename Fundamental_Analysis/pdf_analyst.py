from typing import Optional

import pandas as pd
from ollama import chat
from pydantic import BaseModel, Field

try:
    from Fundamental_Analysis import pdf_reader
except ImportError:
    import pdf_reader

EXTRACTION_PROMPT = """
You are a financial data extractor reading an official quarterly earnings release.
Rules:
- Extract single-quarter figures (from Q1/Q2/Q3/Q4 summary tables or "Three Months Ended" tables) and forward "Outlook" figures. NEVER extract cumulative Six, Nine, or Twelve Months Ended totals.
- Prefer Non-GAAP figures over GAAP when both are reported, keeping the same basis across comparisons.
- Summary and Outlook sections often report in billions while detailed statements report in millions: use whichever section matches each field's requested unit.
- When Outlook gives a range (e.g. "71.0% and 72.0%" or "$130.0 billion, plus or minus 3%"), extract the midpoint (e.g. 71.5 or 130.0).
- Never copy the same balance-sheet total into two separate fields, and never confuse Operating Margin with Gross Margin or CapEx with Revenue.
- Return null ONLY if a metric is genuinely absent from the entire document.
"""

BOILERPLATE_RED_FLAG_PHRASES = (
    "effects of global",
    "risks relating to",
    "forward-looking statements",
    "effects of unfavorable legal proceedings, government investigations, and complex",
    "unaudited",
    "significant amount of cash",
)


class EarningsExtraction(BaseModel):
    summary: str = Field(description="Max 3 factual sentences summarizing quarterly revenue, margins, and next-quarter outlook with key numbers")
    period_end_date: str = Field(description="Quarter end date in YYYY-MM-DD format from the table headers")
    red_flags: list[str] = Field(description="Concrete company-specific events only (e.g. active DOJ/SEC subpoena, interim CEO, going-concern warning, material export ban). NEVER extract generic Forward-Looking Statements or Safe Harbor risk-factor disclaimers. Empty list if none")
    current_q_revenue_billions: Optional[float] = Field(description="Current quarter total revenue in billions")
    revenue_yoy_pct: Optional[float] = Field(description="Quarterly Year-over-Year (Y/Y) revenue growth in %")
    gross_margin_pct: Optional[float] = Field(description="Current quarter gross margin ONLY if explicitly printed as a percentage with '%' (0-100), e.g. '75.0%' or '47.9%' (prefer Non-GAAP). NEVER extract or decimal-shift a dollar 'Total gross margin' or 'Gross profit' table row (e.g. $69,231M is dollars, NOT 69.23%), and NEVER extract Operating Margin %. Return null if no explicit gross margin % is printed.")
    gross_margin_prior_year_pct: Optional[float] = Field(description="Prior-year same-quarter gross margin ONLY if explicitly printed as a percentage with '%' (0-100), using the same basis (Non-GAAP or GAAP) as gross_margin_pct. NEVER extract dollar gross profit or Operating Margin %. Return null if unavailable.")
    next_q_revenue_billions: Optional[float] = Field(description="Explicit expected single-quarter revenue midpoint for the upcoming quarter from an Outlook/Guidance section, in billions. NEVER extract Capital Expenditures (CapEx), full-year/annual totals, share buybacks, or annualized run-rates. Null if no explicit next-quarter revenue guidance is given.")
    next_q_gross_margin_pct: Optional[float] = Field(description="Expected gross margin midpoint in % for the next quarter from the Outlook section (prefer Non-GAAP). Null if not provided.")
    cash_millions: Optional[float] = Field(description="Quarter-end Cash and cash equivalents from the Balance Sheet, in millions. If reported as a single combined line 'Cash, cash equivalents and marketable securities', put the total here and 0 in marketable_securities_millions.")
    free_cash_flow_millions: Optional[float] = Field(description="SINGLE-QUARTER ('Three Months Ended') Free Cash Flow in millions (operating cash flow minus CapEx). NEVER extract cumulative Six, Nine, or Twelve Months Ended cash flow totals or unadjusted operating cash flow; return null if single-quarter FCF is absent.")
    operating_income_millions: Optional[float] = Field(description="Current quarter (Three Months Ended) operating income in millions (prefer Non-GAAP if available, e.g. from the reconciliation table; otherwise GAAP).")
    operating_income_prior_year_millions: Optional[float] = Field(description="Operating income for the same quarter one year ago in millions, using the exact same basis (Non-GAAP or GAAP) as operating_income_millions. In 3-column summary tables (Current Q | Previous Q | Prior-Year Q), skip the middle previous-quarter column and take the Prior-Year Q column.")
    marketable_securities_millions: Optional[float] = Field(description="Quarter-end short-term marketable securities under Current Assets, in millions (0 if none OR if already combined into cash_millions; NEVER copy the same number into both fields).")
    short_term_debt_millions: Optional[float] = Field(description="Quarter-end short-term debt, commercial paper, or current portion of term debt under Current Liabilities, in millions (0 if none). NEVER extract 'Total current liabilities' or 'Total liabilities'.")
    long_term_debt_millions: Optional[float] = Field(description="Quarter-end long-term debt under Non-Current Liabilities, in millions (0 if none). NEVER extract 'Total liabilities' and NEVER duplicate short_term_debt_millions.")


def _sanitize_extraction(data: dict) -> dict:
    """Apply deterministic accounting sanity guards to catch common LLM extraction errors."""
    out = dict(data)
    rev = out.get("current_q_revenue_billions")
    op_inc = out.get("operating_income_millions")

    # 0. Normalize period_end_date to ISO YYYY-MM-DD (e.g. "January 25, 2026" -> "2026-01-25")
    parsed_dt = pd.to_datetime(out.get("period_end_date"), errors="coerce")
    if pd.notna(parsed_dt):
        out["period_end_date"] = parsed_dt.strftime("%Y-%m-%d")

    # 1. Reject echoed current-quarter revenue/margin copied verbatim into next-quarter outlook
    next_rev = out.get("next_q_revenue_billions")
    gm = out.get("gross_margin_pct")
    if rev is not None and next_rev is not None and abs(next_rev - rev) < 1e-2:
        if gm is not None and gm == out.get("gross_margin_prior_year_pct") == out.get("next_q_gross_margin_pct"):
            out["gross_margin_pct"] = None
            out["gross_margin_prior_year_pct"] = None
            out["next_q_gross_margin_pct"] = None
        out["next_q_revenue_billions"] = None
        if out.get("next_q_gross_margin_pct") == out.get("gross_margin_pct"):
            out["next_q_gross_margin_pct"] = None

    # 2. Deduplicate combined balance-sheet lines (cash/securities or copied liability totals)
    cash, mkt = out.get("cash_millions"), out.get("marketable_securities_millions")
    if cash is not None and mkt is not None and cash > 0 and cash == mkt:
        out["marketable_securities_millions"] = 0.0

    st_debt, lt_debt = out.get("short_term_debt_millions"), out.get("long_term_debt_millions")
    if st_debt is not None and lt_debt is not None and st_debt > 0 and st_debt == lt_debt:
        out["short_term_debt_millions"] = None
        out["long_term_debt_millions"] = None

    # 2. Reject invalid gross margin % or Operating Margin copied into Gross Margin
    gm = out.get("gross_margin_pct")
    if gm is not None and not (0.0 < gm < 100.0):
        out["gross_margin_pct"] = None
        out["gross_margin_prior_year_pct"] = None
    elif gm is not None and rev and rev > 0 and op_inc is not None:
        op_margin = op_inc / (rev * 10.0)
        if abs(gm - op_margin) < 0.35:
            out["gross_margin_pct"] = None
            out["gross_margin_prior_year_pct"] = None

    # 3. Reject cumulative 6/9/12-month cash flow (>65% of single-quarter revenue)
    fcf = out.get("free_cash_flow_millions")
    if rev is not None and rev >= 1.0 and fcf is not None and fcf > rev * 650.0:
        out["free_cash_flow_millions"] = None

    # 4. Reject full-year or CapEx budgets mistaken for next-quarter revenue (>+50% QoQ when YoY <60%)
    next_rev, rev_yoy = out.get("next_q_revenue_billions"), out.get("revenue_yoy_pct")
    if rev is not None and rev >= 1.0 and next_rev is not None and next_rev > rev * 1.50:
        if rev_yoy is None or rev_yoy < 60.0:
            out["next_q_revenue_billions"] = None

    # 5. Strip generic Safe-Harbor / Forward-Looking Statements boilerplate from red_flags
    flags = out.get("red_flags") or []
    out["red_flags"] = [
        flag for flag in flags
        if not any(phrase in str(flag).lower() for phrase in BOILERPLATE_RED_FLAG_PHRASES)
    ]
    return out


def analyse_pdf(clean_text: str) -> dict:
    clean_text = clean_text[:22000]
    scheme = EarningsExtraction.model_json_schema()
    fields_help = "\n".join(
        f"- {name}: {info.get('description', '')}"
        for name, info in scheme["properties"].items()
    )
    messages = [
        {"role": "system", "content": f"{EXTRACTION_PROMPT}\n\nField to extract:\n{fields_help}"},
        {"role": "user", "content": clean_text},
    ]

    response = chat(
        model="qwen3",
        messages=messages,
        format=EarningsExtraction.model_json_schema(),
        think=False,
        options={"temperature": 0, "num_ctx": 16384},
    )

    validated = EarningsExtraction.model_validate_json(response.message.content)
    return _sanitize_extraction(validated.model_dump())


if __name__ == "__main__":
    text = pdf_reader.useful_pages(pdf_reader.path, pdf_reader.useful_words)
    report = analyse_pdf(text)
    print(report)
