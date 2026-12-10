from typing import Optional
from pydantic import BaseModel , Field
from ollama import chat
try:
    from earnings_logic import pdf_reader
except ImportError:
    import pdf_reader

EXTRACTION_PROMPT = """
You are a financial data extractor reading an official quarterly earnings release.
Rules:
- Extract single-quarter figures (from Q1/Q2/Q3/Q4 summary tables or "Three Months Ended" tables) and forward "Outlook" figures. Do NOT extract cumulative Six, Nine, or Twelve Months Ended totals.
- Prefer Non-GAAP figures over GAAP when both are reported, keeping the same basis across comparisons.
- Summary and Outlook sections often report in billions while detailed statements report in millions: use whichever section matches each field's requested unit.
- When Outlook gives a range (e.g. "71.0% and 72.0%" or "$130.0 billion, plus or minus 3%"), extract the midpoint (e.g. 71.5 or 130.0).
- Return null ONLY if a metric is genuinely absent from the entire document.
"""

class EarningsExtraction(BaseModel):
    summary: str = Field(description="Max 3 factual sentences summarizing quarterly revenue, margins, and next-quarter outlook with key numbers")
    period_end_date : str = Field(description="Quarter end date in YYYY-MM-DD format from the table headers")
    red_flags: list[str] = Field(description="Concrete governance, legal, accounting, or geopolitical risks mentioned in the text (e.g. interim CEO, board/SEC investigations, China/market exclusions). Ignore standard table or unit footnotes. Empty list if none")
    current_q_revenue_billions: Optional[float] = Field(description="Current quarter total revenue in billions")
    revenue_yoy_pct : Optional[float] = Field(description="Quarterly Year-over-Year (Y/Y) revenue growth in %")
    gross_margin_pct : Optional[float] = Field(description="Current quarter gross margin in %. Prefer Non-GAAP if available")
    gross_margin_prior_year_pct : Optional[float] = Field(description="Gross margin in % for the same quarter a year ago, using the exact same basis (Non-GAAP or GAAP) as gross_margin_pct")
    next_q_revenue_billions: Optional[float] = Field(description="Expected revenue midpoint for the next quarter from the Outlook/Guidance section, in billions. Null if not provided")
    next_q_gross_margin_pct: Optional[float] = Field(description="Expected gross margin midpoint in % for the next quarter from the Outlook section (prefer Non-GAAP). Null if not provided.")
    cash_millions: Optional[float] = Field(description="Quarter-end Cash and cash equivalents from the Balance Sheet, in millions.") 
    free_cash_flow_millions: Optional[float] = Field(description="Quarterly (Three Months Ended) Free Cash Flow in millions. Null if only 6/9/12-month cash flow is shown.")
    operating_income_millions: Optional[float] = Field(description="Current quarter (Three Months Ended) operating income in millions (prefer Non-GAAP if available, e.g. from the reconciliation table; otherwise GAAP).")
    operating_income_prior_year_millions: Optional[float] = Field(description="Operating income for the same quarter one year ago in millions, using the exact same basis (Non-GAAP or GAAP) as operating_income_millions. In 3-column summary tables (Current Q | Previous Q | Prior-Year Q), skip the middle previous-quarter column and take the Prior-Year Q column.")
    marketable_securities_millions: Optional[float] = Field(description="Quarter-end short-term marketable securities (including marketable debt and equity securities under Current Assets on the Balance Sheet), in millions (0 if none).")
    short_term_debt_millions: Optional[float] = Field(description="Quarter-end short-term debt (or current portion of long-term debt) under Current Liabilities, in millions (0 if - or none).")
    long_term_debt_millions: Optional[float] = Field(description="Quarter-end long-term debt under Non-Current Liabilities, in millions (0 if - or none)")
    

def analyse_pdf(clean_text: str) -> dict:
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
        options={"temperature": 0, "num_ctx": 8192},
    )

    validated = EarningsExtraction.model_validate_json(response.message.content)
    return validated.model_dump()

if __name__ == "__main__":
    text = pdf_reader.useful_pages(pdf_reader.path,pdf_reader.useful_words)
    report = analyse_pdf(text)
    print(report)