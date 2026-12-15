import numpy as np
import pandas as pd

DEFAULT_CREDIBILITY = 0.75

NUMERIC_INPUT_COLS = [
    "current_q_revenue_billions", "revenue_yoy_pct",
    "gross_margin_pct", "gross_margin_prior_year_pct",
    "next_q_revenue_billions", "next_q_gross_margin_pct",
    "cash_millions", "free_cash_flow_millions",
    "operating_income_millions", "operating_income_prior_year_millions",
    "marketable_securities_millions", "short_term_debt_millions", "long_term_debt_millions",
]


def _resolve_credibility(out: pd.DataFrame, credibility: float | pd.Series | None) -> pd.Series:
    if credibility is None:
        if "mgmt_credibility" not in out:
            return pd.Series(1.0, index=out.index, dtype=float)
        raw = out["mgmt_credibility"]
    elif isinstance(credibility, pd.Series):
        raw = credibility.reindex(out.index)
    else:
        return pd.Series(float(np.clip(credibility, 0.0, 1.0)), index=out.index, dtype=float)
    return pd.to_numeric(raw, errors="coerce").fillna(DEFAULT_CREDIBILITY).clip(0.0, 1.0)


def fundamental_analysis(df: pd.DataFrame, credibility: float | pd.Series | None = None) -> pd.DataFrame:
    out = df.copy()
    for col in NUMERIC_INPUT_COLS:
        out[col] = pd.to_numeric(out[col], errors="coerce") if col in out else np.nan
    if "red_flags" not in out:
        out["red_flags"] = [[] for _ in range(len(out))]

    out["data_coverage"] = out[NUMERIC_INPUT_COLS].notna().mean(axis=1).round(2)
    cred = _resolve_credibility(out, credibility)

    with np.errstate(invalid="ignore"):
        # 1. Derived growth, margin deltas, operating margin, and FCF margin
        safe_rev = out["current_q_revenue_billions"].where(out["current_q_revenue_billions"] > 0)
        op_curr, op_prior = out["operating_income_millions"], out["operating_income_prior_year_millions"]
        safe_op_prior = op_prior.where(op_prior > 0)

        out["outlook_rev_qoq_pct"] = ((out["next_q_revenue_billions"] - safe_rev) / safe_rev * 100.0).round(2)
        out["op_inc_yoy_pct"] = ((op_curr - safe_op_prior) / safe_op_prior * 100.0).round(2)
        out["op_margin_pct"] = (op_curr / (safe_rev * 10.0)).round(2)
        out["margin_yoy_delta"] = (out["gross_margin_pct"] - out["gross_margin_prior_year_pct"]).round(2)
        out["margin_outlook_delta"] = (out["next_q_gross_margin_pct"] - out["gross_margin_pct"]).round(2)
        out["fcf_margin_pct"] = (out["free_cash_flow_millions"] / (safe_rev * 10.0)).round(2)

        # 2. Sub-scores: growth [-3, 3], guidance [-3, 3], margin [-3, 3], FCF [-1, 1] -> total [-10, 10]
        rev_pts = (out["revenue_yoy_pct"] / 40.0).clip(-1.5, 1.5).fillna(0.0)
        has_op = op_curr.notna() & op_prior.notna()
        op_pts = np.select(
            [
                has_op & (op_prior > 0),
                has_op & (op_prior <= 0) & (op_curr > 0),
                has_op & (op_prior <= 0) & (op_curr <= 0) & (op_curr < op_prior),
                has_op & (op_prior <= 0) & (op_curr <= 0),
            ],
            [(out["op_inc_yoy_pct"] / 40.0).clip(-1.5, 1.5).fillna(0.0), 1.5, -1.5, -0.5],
            default=0.0,
        )

        # Discount only optimistic (positive) forward guidance; negative warnings keep full weight (1.0).
        raw_guid = (out["outlook_rev_qoq_pct"] / 4.0).clip(-3.0, 3.0).fillna(0.0)
        guidance_pts = np.where(raw_guid > 0, raw_guid * cred, raw_guid)

        fwd_margin = out["margin_outlook_delta"].fillna(0.0)
        margin_pts = (0.5 * out["margin_yoy_delta"].fillna(0.0) + np.where(fwd_margin > 0, cred * fwd_margin, fwd_margin)).clip(-3.0, 3.0)
        fcf_pts = np.select([out["fcf_margin_pct"] > 3.0, out["fcf_margin_pct"] < -3.0], [1.0, -1.0], default=0.0)

        out["fundamental_score"] = (rev_pts + op_pts + guidance_pts + margin_pts + fcf_pts).clip(-10.0, 10.0).round(1)
        out["red_flag_count"] = out["red_flags"].apply(lambda x: len(x) if isinstance(x, list) else 0)

        # 3. Total liquidity, cash runway (quarters), 2-tier status, and 3-state nullable veto
        fcf = out["free_cash_flow_millions"]
        liq = out["cash_millions"] + out["marketable_securities_millions"].fillna(0.0)
        st_debt = out["short_term_debt_millions"].fillna(0.0)

        out["total_liquidity_millions"] = liq
        out["runway_quarters"] = (liq / fcf.where(fcf < 0).abs()).round(1)

        missing = fcf.isna() | liq.isna()
        burning = fcf < 0
        hard_veto = (~missing) & burning & ((out["runway_quarters"] < 4.0) | (st_debt > liq))
        soft_watch = (~missing) & (~hard_veto) & ((burning & (out["runway_quarters"] < 8.0)) | (st_debt > liq))

        out["liquidity_status"] = np.select([missing, hard_veto, soft_watch], ["unknown", "veto", "watch"], default="safe")
        veto = pd.Series(False, index=out.index, dtype="boolean")
        veto[hard_veto] = True
        veto[missing] = pd.NA
        out["balance_sheet_veto"] = veto

    return out
