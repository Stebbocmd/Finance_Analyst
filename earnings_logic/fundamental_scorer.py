import pandas as pd
import numpy as np
from earnings_logic import pdf_reader , pdf_analyst

def fundamental_analysis(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()

    # Sequential expected revenue growth for next Q vs current Q
    out["outlook_rev_qoq_pct"] = ((out["next_q_revenue_billions"] - out["current_q_revenue_billions"]) / out["current_q_revenue_billions"] * 100.0)
    
    #Past margin trend
    out["margin_yoy_delta"] = (out["gross_margin_pct"] - out["gross_margin_prior_year_pct"]).round(2)
    
    #Future margin trend
    out["margin_outlook_delta"] = (out["next_q_gross_margin_pct"] - out["gross_margin_pct"]).round(2)

    # Sum of YoY revenue % and YoY EPS % divided by 40
    # e.g. +20% rev and +20% EPS -> (20 + 20) / 40 = +1.0 pt; >= +60%/+60% hits the +3.0 cap
    growth_pts = ((out["revenue_yoy_pct"].fillna(0.0) + out["eps_yoy_pct"].fillna(0.0)) / 40.0).clip(-3.0,3.0)

    #Next quarter sequential growth divided by 4
    guidance_pts = (out["outlook_rev_qoq_pct"] / 4.0).clip(-3.0 , 3.0).fillna(0.0)

    #Percentage point of gross margin change = 1 score point
    margin_pts = (out["margin_yoy_delta"].fillna(0.0) + out["margin_outlook_delta"].fillna(0.0)).clip(-3.0 , 3.0)

    # Cash generation asymmetry: +1 pt if FCF positive, -2 pts if burning cash, 0 if missing
    fcf_pts = np.where(out["free_cash_flow_millions"].isna(),0.0,np.where(out["free_cash_flow_millions"] > 0, 1.0 , -2.0))

    # -1 pt per concrete governance/legal red flag, up to -3 pts max
    red_flag_penalty = (out["red_flags"].apply(lambda x: len(x) if isinstance(x,list) else 0).clip(0,3))

    out["fundamental_score"] = (growth_pts + guidance_pts + margin_pts + fcf_pts - red_flag_penalty).clip(-10.0, 10.0).round(1)

    out["balance_sheet_veto"] = ((out["free_cash_flow_millions"] < 0) & (out["cash_millions"] < 0.15 * out["total_debt_millions"])).fillna(False)

    return out

if __name__ == "__main__":
    clean_text = pdf_reader.useful_pages(pdf_reader.path,pdf_reader.useful_words)
    data = pdf_analyst.analyse_pdf(clean_text)
    df_test = pd.DataFrame([data])
    scored = fundamental_analysis(df_test)
    cols = [
        "period_end_date",  # Last day of the analised data
        "outlook_rev_qoq_pct",  # Expected revenue of next 3 months based on the last 3
        "margin_yoy_delta", # Product margin
        "margin_outlook_delta", # Gross margin
        "fundamental_score",    
        "balance_sheet_veto",   # True if they continously lose cash
    ]
    print(scored[cols].to_string(index=False))

