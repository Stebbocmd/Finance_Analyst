import numpy as np
import pandas as pd
from Fundamental_Analysis.fundamental_scorer import DEFAULT_CREDIBILITY, fundamental_analysis

BASE_ROW = {
    "current_q_revenue_billions": 10.0,
    "revenue_yoy_pct": 20.0,
    "operating_income_millions": 2400.0,
    "operating_income_prior_year_millions": 2000.0,
    "gross_margin_pct": 70.5,
    "gross_margin_prior_year_pct": 70.0,
    "next_q_revenue_billions": 10.4,
    "next_q_gross_margin_pct": 71.0,
    "cash_millions": 5000.0,
    "marketable_securities_millions": 0.0,
    "free_cash_flow_millions": 1000.0,
    "short_term_debt_millions": 0.0,
    "long_term_debt_millions": 1000.0,
    "red_flags": [],
}


def run_tests() -> None:
    cases = [
        BASE_ROW | {"case": "Co_A_Peaking_Margin", "gross_margin_pct": 76.0, "next_q_gross_margin_pct": 71.0},
        BASE_ROW | {"case": "Co_B_Steady_Margin"},
        BASE_ROW | {"case": "Zero_Debt_Burner", "cash_millions": 50.0, "free_cash_flow_millions": -25.0, "long_term_debt_millions": 0.0, "red_flags": ["going concern"]},
        BASE_ROW | {"case": "FCF_Plus_Noise", "free_cash_flow_millions": 1.0},    # +0.01% FCF margin -> 0 pts
        BASE_ROW | {"case": "FCF_Minus_Noise", "free_cash_flow_millions": -1.0},  # -0.01% FCF margin -> 0 pts (no whipsaw!)
        BASE_ROW | {"case": "Turnaround_No_FCF", "operating_income_prior_year_millions": -100.0, "next_q_revenue_billions": None, "next_q_gross_margin_pct": None, "free_cash_flow_millions": None},
    ]

    res = fundamental_analysis(pd.DataFrame(cases)).set_index("case")

    assert res.loc["Co_B_Steady_Margin", "fundamental_score"] > res.loc["Co_A_Peaking_Margin", "fundamental_score"]
    assert bool(res.loc["Zero_Debt_Burner", "balance_sheet_veto"]) is True
    assert res.loc["Zero_Debt_Burner", "red_flag_count"] == 1
    assert res.loc["FCF_Plus_Noise", "fundamental_score"] == res.loc["FCF_Minus_Noise", "fundamental_score"]
    assert pd.isna(res.loc["Turnaround_No_FCF", "balance_sheet_veto"])
    assert res.loc["Co_B_Steady_Margin", "op_margin_pct"] == 24.0

    # Per-row asymmetric credibility tests:
    # 1. Low credibility discounts optimistic forward revenue & margin guidance.
    # 2. Low credibility does NOT discount negative forward warnings.
    # 3. NaN mgmt_credibility falls back to DEFAULT_CREDIBILITY (0.75).
    cred_cases = [
        BASE_ROW | {"case": "Pos_HighCred", "next_q_revenue_billions": 11.2, "next_q_gross_margin_pct": 72.5, "mgmt_credibility": 1.0},
        BASE_ROW | {"case": "Pos_LowCred", "next_q_revenue_billions": 11.2, "next_q_gross_margin_pct": 72.5, "mgmt_credibility": 0.2},
        BASE_ROW | {"case": "Pos_NanCred", "next_q_revenue_billions": 11.2, "next_q_gross_margin_pct": 72.5, "mgmt_credibility": np.nan},
        BASE_ROW | {"case": "Pos_DefaultCred", "next_q_revenue_billions": 11.2, "next_q_gross_margin_pct": 72.5, "mgmt_credibility": DEFAULT_CREDIBILITY},
        BASE_ROW | {"case": "Neg_HighCred", "next_q_revenue_billions": 9.2, "next_q_gross_margin_pct": 68.5, "mgmt_credibility": 1.0},
        BASE_ROW | {"case": "Neg_LowCred", "next_q_revenue_billions": 9.2, "next_q_gross_margin_pct": 68.5, "mgmt_credibility": 0.2},
    ]
    cred_res = fundamental_analysis(pd.DataFrame(cred_cases)).set_index("case")

    assert cred_res.loc["Pos_HighCred", "fundamental_score"] > cred_res.loc["Pos_LowCred", "fundamental_score"]
    assert cred_res.loc["Pos_NanCred", "fundamental_score"] == cred_res.loc["Pos_DefaultCred", "fundamental_score"]
    assert cred_res.loc["Neg_HighCred", "fundamental_score"] == cred_res.loc["Neg_LowCred", "fundamental_score"]

    cols = ["fundamental_score", "op_margin_pct", "liquidity_status", "balance_sheet_veto", "runway_quarters", "red_flag_count", "data_coverage"]
    print(res[cols].to_string())
    print("\nAll Scorer v2 + Credibility assertions passed!")


if __name__ == "__main__":
    run_tests()
