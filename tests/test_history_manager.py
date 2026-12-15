from contextlib import contextmanager
from pathlib import Path
import tempfile
from unittest.mock import patch

import pandas as pd

from Fundamental_Analysis import history_manager


def _make_extraction(
    period_end_date: str,
    rev: float,
    rev_yoy: float,
    op_inc: float,
    next_q_rev: float | None = None,
    red_flags: list[str] | None = None,
) -> dict:
    return {
        "summary": f"Quarter ended {period_end_date}.",
        "period_end_date": period_end_date,
        "red_flags": red_flags or [],
        "current_q_revenue_billions": rev,
        "revenue_yoy_pct": rev_yoy,
        "gross_margin_pct": 72.0,
        "gross_margin_prior_year_pct": 71.0,
        "next_q_revenue_billions": next_q_rev,
        "next_q_gross_margin_pct": 72.5 if next_q_rev is not None else None,
        "cash_millions": 8000.0,
        "free_cash_flow_millions": 2500.0,
        "operating_income_millions": op_inc,
        "operating_income_prior_year_millions": 2000.0,
        "marketable_securities_millions": 4000.0,
        "short_term_debt_millions": 500.0,
        "long_term_debt_millions": 1000.0,
    }


@contextmanager
def _mock_sec_pipeline(candidates: list[dict], extractions_by_acc: dict[str, dict]):
    def fake_resolve(cik, cand):
        return {"filing_date": cand["filing_date"], "accession": cand["accession"], "url": f"https://sec/{cand['accession']}"}

    with (
        patch("Fundamental_Analysis.history_manager.sec_fetcher.get_cik", return_value="0001045810"),
        patch("Fundamental_Analysis.history_manager.sec_fetcher.list_earnings_8k_candidates", return_value=candidates),
        patch("Fundamental_Analysis.history_manager.sec_fetcher.resolve_exhibit_url", side_effect=fake_resolve) as m_res,
        patch("Fundamental_Analysis.history_manager.sec_fetcher.download_and_clean_release", side_effect=lambda u: u.rsplit("/", 1)[-1]) as m_dl,
        patch("Fundamental_Analysis.history_manager.pdf_analyst.analyse_pdf", side_effect=lambda acc: extractions_by_acc[acc]) as m_llm,
    ):
        yield m_res, m_dl, m_llm


def test_sec_backfill_cache_hit_and_incremental_update() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = str(Path(tmpdir) / "fundamental_history.csv")
        candidates_4q = [
            {"accession": "0001-26-0004", "filing_date": "2026-02-25", "primary_doc": "d4.htm"},
            {"accession": "0001-25-0003", "filing_date": "2025-11-20", "primary_doc": "d3.htm"},
            {"accession": "0001-25-0002", "filing_date": "2025-08-22", "primary_doc": "d2.htm"},
            {"accession": "0001-25-0001", "filing_date": "2025-05-24", "primary_doc": "d1.htm"},
        ]
        extractions = {
            "0001-25-0001": _make_extraction("2025-04-27", 10.0, 15.0, 2500.0, next_q_rev=10.5, red_flags=["export rule"]),
            "0001-25-0002": _make_extraction("2025-07-27", 11.0, 22.0, 3080.0, next_q_rev=11.5),
            "0001-25-0003": _make_extraction("2025-10-26", 12.0, 31.0, 3720.0, next_q_rev=12.5),
            "0001-26-0004": _make_extraction("2026-01-25", 13.0, 40.0, 4550.0, next_q_rev=14.0),
        }

        with _mock_sec_pipeline(candidates_4q, extractions) as (m_res, m_dl, m_llm):
            res1 = history_manager.sync_watchlist_fundamentals(["NVDA"], max_quarters=4, csv_path=csv_path)
            assert (m_res.call_count, m_dl.call_count, m_llm.call_count) == (4, 4, 4)
            row = res1.iloc[0]
            assert (row["quarters_cached"], row["period_end_date"], row["mgmt_credibility"]) == (4, "2026-01-25", 1.0)
            assert (row["last_guidance_surprise_pct"], row["rev_growth_trend"], row["op_margin_trend"]) == (4.0, "accelerating", "expanding")

            hist = history_manager.load_history(csv_path)
            assert hist["period_end_date"].tolist() == ["2025-04-27", "2025-07-27", "2025-10-26", "2026-01-25"]
            assert hist.iloc[0]["red_flags"] == ["export rule"] and hist.iloc[1]["red_flags"] == []

            for m in (m_res, m_dl, m_llm):
                m.reset_mock()
            res2 = history_manager.sync_watchlist_fundamentals(["NVDA"], max_quarters=4, csv_path=csv_path)
            assert (m_res.call_count, m_dl.call_count, m_llm.call_count) == (0, 0, 0)
            assert res2.iloc[0]["fundamental_score"] == row["fundamental_score"]

        candidates_5q = [{"accession": "0001-26-0005", "filing_date": "2026-05-25", "primary_doc": "d5.htm"}, *candidates_4q]
        extractions["0001-26-0005"] = _make_extraction("2026-04-26", 14.7, 47.0, 5292.0, next_q_rev=15.5)
        with _mock_sec_pipeline(candidates_5q, extractions) as (m_res, m_dl, m_llm):
            res3 = history_manager.sync_watchlist_fundamentals(["NVDA"], max_quarters=4, csv_path=csv_path)
            assert (m_res.call_count, m_dl.call_count, m_llm.call_count) == (1, 1, 1)
            assert (res3.iloc[0]["quarters_cached"], res3.iloc[0]["period_end_date"]) == (5, "2026-04-26")
            assert len(history_manager.load_history(csv_path)) == 5


def test_amended_filing_deduplication() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = str(Path(tmpdir) / "fundamental_history.csv")
        orig = {"ticker": "NVDA", "accession": "0001-26-0001", "filing_date": "2026-02-20", "source": "sec"} | _make_extraction("2026-01-25", 10.0, 20.0, 2500.0)
        amended = {"ticker": "NVDA", "accession": "0001-26-0002", "filing_date": "2026-02-28", "source": "sec"} | _make_extraction("2026-01-25", 10.5, 25.0, 2700.0)
        df = history_manager.save_history(pd.DataFrame([orig, amended]), csv_path)
        assert len(df) == 1 and df.iloc[0]["accession"] == "0001-26-0002" and df.iloc[0]["current_q_revenue_billions"] == 10.5


def test_local_pdf_hash_cache() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path, pdf_dir = str(Path(tmpdir) / "fundamental_history.csv"), Path(tmpdir) / "pdfs"
        pdf_dir.mkdir()
        pdf_file = pdf_dir / "RACE.pdf"
        pdf_file.write_bytes(b"%PDF-1.4 quarter-1-content")

        q1 = _make_extraction("2025-09-30", 1.8, 12.0, 500.0, next_q_rev=1.9)
        q2 = _make_extraction("2025-12-31", 2.0, 15.0, 580.0, next_q_rev=2.1)

        with (
            patch("Fundamental_Analysis.history_manager.sec_fetcher.get_cik", return_value=None),
            patch("Fundamental_Analysis.history_manager.pdf_reader.useful_pages", return_value="clean pdf text"),
            patch("Fundamental_Analysis.history_manager.pdf_analyst.analyse_pdf", side_effect=[q1, q2]) as m_llm,
        ):
            assert history_manager.sync_watchlist_fundamentals(["RACE"], csv_path=csv_path, pdf_dir=str(pdf_dir)).iloc[0]["quarters_cached"] == 1
            assert history_manager.sync_watchlist_fundamentals(["RACE"], csv_path=csv_path, pdf_dir=str(pdf_dir)).iloc[0]["quarters_cached"] == 1
            assert m_llm.call_count == 1

            pdf_file.write_bytes(b"%PDF-1.4 quarter-2-new-content")
            res3 = history_manager.sync_watchlist_fundamentals(["RACE"], csv_path=csv_path, pdf_dir=str(pdf_dir))
            assert m_llm.call_count == 2 and res3.iloc[0]["quarters_cached"] == 2 and res3.iloc[0]["period_end_date"] == "2025-12-31"


def test_credibility_gap_guard_and_trends() -> None:
    miss_df = pd.DataFrame([
        {"ticker": "MISS", "accession": "a1", "filing_date": "2025-05-01", "source": "sec"} | _make_extraction("2025-03-31", 10.0, 80.0, 3000.0, next_q_rev=10.0),
        {"ticker": "MISS", "accession": "a2", "filing_date": "2025-08-01", "source": "sec"} | _make_extraction("2025-06-30", 9.4, 60.0, 2600.0, next_q_rev=9.5),
    ])
    m_miss = history_manager.compute_ticker_historical_metrics(miss_df)
    assert (m_miss["mgmt_credibility"], m_miss["last_guidance_surprise_pct"]) == (0.5, -6.0)
    assert (m_miss["rev_growth_trend"], m_miss["op_margin_trend"]) == ("decelerating", "contracting")

    no_guid_df = pd.DataFrame([
        {"ticker": "AAPL", "accession": "b1", "filing_date": "2025-05-01", "source": "sec"} | _make_extraction("2025-03-31", 90.0, 5.0, 27000.0),
        {"ticker": "AAPL", "accession": "b2", "filing_date": "2025-08-01", "source": "sec"} | _make_extraction("2025-06-30", 92.0, 5.4, 27600.0),
    ])
    m_aapl = history_manager.compute_ticker_historical_metrics(no_guid_df)
    assert pd.isna(m_aapl["mgmt_credibility"]) and (m_aapl["rev_growth_trend"], m_aapl["op_margin_trend"]) == ("stable", "stable")

    gap_df = pd.DataFrame([
        {"ticker": "GAP", "accession": "g1", "filing_date": "2025-05-01", "source": "sec"} | _make_extraction("2025-03-31", 10.0, 20.0, 2500.0, next_q_rev=10.5),
        {"ticker": "GAP", "accession": "g2", "filing_date": "2025-11-01", "source": "sec"} | _make_extraction("2025-09-30", 12.0, 20.0, 3000.0, next_q_rev=12.5),
    ])
    assert pd.isna(history_manager.compute_ticker_historical_metrics(gap_df)["mgmt_credibility"])

    m_single = history_manager.compute_ticker_historical_metrics(miss_df.iloc[[0]])
    assert (m_single["rev_growth_trend"], m_single["op_margin_trend"]) == ("insufficient_data", "insufficient_data")


def run_tests() -> None:
    test_sec_backfill_cache_hit_and_incremental_update()
    test_amended_filing_deduplication()
    test_local_pdf_hash_cache()
    test_credibility_gap_guard_and_trends()
    print("All History Manager & Smart Cache assertions passed!")


if __name__ == "__main__":
    run_tests()
