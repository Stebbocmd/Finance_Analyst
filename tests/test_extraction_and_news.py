from pathlib import Path
import tempfile
from unittest.mock import patch

import httpx
import pandas as pd

import analyst
from Fundamental_Analysis import history_manager, pdf_analyst, sec_fetcher
import llm_client


def test_clean_release_html_keeps_table_rows_intact() -> None:
    html = """
    <html><body>
        <table>
        <tr><td>
            <table>
            <tr><th><p>Metric</p></th><th><div>Three Months Ended</div></th><th><div>Prior Year</div></th></tr>
            <tr><td><div>Total gross margin</div></td><td><div>$</div></td><td><div>69,231</div></td><td><div>$</div></td><td><div>58,275</div></td></tr>
            <tr><td><p>Operating income</p></td><td><p>50,852</p></td><td><p>42,832</p></td></tr>
            <tr><td><p>Boilerplate footnote</p></td><td><p>""" + ("lorem ipsum dolor sit amet " * 15) + """</p></td></tr>
            </table>
        </td></tr>
        </table>
    </body></html>
    """
    cleaned = sec_fetcher.clean_release_html(html)
    lines = cleaned.splitlines()
    assert "Metric | Three Months Ended | Prior Year" in lines
    assert "Total gross margin | 69,231 | 58,275" in lines
    assert "Operating income | 50,852 | 42,832" in lines
    assert not any("lorem ipsum" in line for line in lines)


def test_sanitize_extraction_catches_real_world_anomalies() -> None:
    # 1. GOOGL: $180B CapEx mistaken for next_q_revenue, op_margin copied into gross_margin, duplicated debt
    googl_bad = {
        "current_q_revenue_billions": 113.8,
        "revenue_yoy_pct": 18.0,
        "gross_margin_pct": 31.6,
        "gross_margin_prior_year_pct": 32.0,
        "next_q_revenue_billions": 180.0,
        "operating_income_millions": 35900.0,  # op_margin = 31.55%
        "cash_millions": 30708.0,
        "marketable_securities_millions": 88777.0,
        "short_term_debt_millions": 125102.0,
        "long_term_debt_millions": 125102.0,
        "free_cash_flow_millions": 42290.0,
        "red_flags": [],
    }
    googl_clean = pdf_analyst._sanitize_extraction(googl_bad)
    assert googl_clean["next_q_revenue_billions"] is None
    assert googl_clean["gross_margin_pct"] is None
    assert googl_clean["gross_margin_prior_year_pct"] is None
    assert googl_clean["short_term_debt_millions"] is None
    assert googl_clean["long_term_debt_millions"] is None

    # 2. AAPL: 12-month YTD cash flow ($145B on $114.5B rev) + Safe Harbor boilerplate red_flags
    aapl_bad = {
        "current_q_revenue_billions": 114.5,
        "revenue_yoy_pct": 12.0,
        "gross_margin_pct": 47.9,
        "gross_margin_prior_year_pct": 46.9,
        "next_q_revenue_billions": None,
        "operating_income_millions": 35631.0,  # op_margin = 31.12% (clearly distinct from 47.9%)
        "cash_millions": 36305.0,
        "marketable_securities_millions": 20417.0,
        "short_term_debt_millions": 9906.0,
        "long_term_debt_millions": 68208.0,
        "free_cash_flow_millions": 145097.0,
        "red_flags": [
            "Effects of global and regional economic conditions, including trade disputes",
            "Risks relating to the design, manufacture, and introduction of products",
            "Active DOJ antitrust lawsuit targeting App Store fees",
        ],
    }
    aapl_clean = pdf_analyst._sanitize_extraction(aapl_bad)
    assert aapl_clean["free_cash_flow_millions"] is None
    assert aapl_clean["gross_margin_pct"] == 47.9
    assert aapl_clean["red_flags"] == ["Active DOJ antitrust lawsuit targeting App Store fees"]

    # 3. NVDA: Combined cash + marketable securities duplicated (62556 in both) & valid hypergrowth guidance kept
    nvda_bad = {
        "current_q_revenue_billions": 68.1,
        "revenue_yoy_pct": 73.0,
        "gross_margin_pct": 75.2,
        "gross_margin_prior_year_pct": 71.3,
        "next_q_revenue_billions": 78.0,
        "operating_income_millions": 46107.0,
        "cash_millions": 62556.0,
        "marketable_securities_millions": 62556.0,
        "short_term_debt_millions": 999.0,
        "long_term_debt_millions": 7469.0,
        "free_cash_flow_millions": 36190.0,
        "red_flags": [],
    }
    nvda_clean = pdf_analyst._sanitize_extraction(nvda_bad)
    assert nvda_clean["cash_millions"] == 62556.0
    assert nvda_clean["marketable_securities_millions"] == 0.0
    assert nvda_clean["next_q_revenue_billions"] == 78.0
    assert nvda_clean["free_cash_flow_millions"] == 36190.0

    # 4. Echoed current-quarter revenue/margin + non-ISO date + "unaudited" boilerplate
    echoed_bad = {
        "period_end_date": "January 25, 2026",
        "current_q_revenue_billions": 127.58,
        "revenue_yoy_pct": 25.0,
        "gross_margin_pct": 66.5,
        "gross_margin_prior_year_pct": 66.5,
        "next_q_revenue_billions": 127.58,
        "next_q_gross_margin_pct": 66.5,
        "operating_income_millions": 40576.0,
        "red_flags": ["The company's financial statements are unaudited."],
    }
    echoed_clean = pdf_analyst._sanitize_extraction(echoed_bad)
    assert echoed_clean["period_end_date"] == "2026-01-25"
    assert echoed_clean["next_q_revenue_billions"] is None
    assert echoed_clean["gross_margin_pct"] is None
    assert echoed_clean["next_q_gross_margin_pct"] is None
    assert echoed_clean["red_flags"] == []


def test_last_guidance_surprise_is_nan_when_latest_quarter_had_no_guidance() -> None:
    df = pd.DataFrame([
        {
            "ticker": "TEST", "accession": "a1", "filing_date": "2026-02-01", "source": "sec",
            "period_end_date": "2025-12-31", "current_q_revenue_billions": 100.0, "revenue_yoy_pct": 15.0,
            "operating_income_millions": 30000.0, "next_q_revenue_billions": 105.0,
        },
        {
            "ticker": "TEST", "accession": "a2", "filing_date": "2026-05-01", "source": "sec",
            "period_end_date": "2026-03-31", "current_q_revenue_billions": 108.0, "revenue_yoy_pct": 18.0,
            "operating_income_millions": 33000.0, "next_q_revenue_billions": None,
        },
        {
            "ticker": "TEST", "accession": "a3", "filing_date": "2026-08-01", "source": "sec",
            "period_end_date": "2026-06-30", "current_q_revenue_billions": 112.0, "revenue_yoy_pct": 20.0,
            "operating_income_millions": 35000.0, "next_q_revenue_billions": None,
        },
    ])
    metrics = history_manager.compute_ticker_historical_metrics(df)
    assert metrics["mgmt_credibility"] == 1.0  # Q1 beat Q4 guidance within window
    assert pd.isna(metrics["last_guidance_surprise_pct"])  # Latest quarter (Q2) had no prior guidance


def test_sync_watchlist_news_cache() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = str(Path(tmpdir) / "report.csv")
        feed_run1 = [
            {"date": "Tue, 15 Dec 2026", "title": "NVDA launches Blackwell Ultra", "summary": "New chip."},
            {"date": "Tue, 15 Dec 2026", "title": "NVDA partners with cloud provider", "summary": "Deal signed."},
        ]
        feed_run2 = [
            feed_run1[0],
            {"date": "Wed, 16 Dec 2026", "title": "NVDA beats Q4 expectations", "summary": "Strong quarter."},
        ]

        fake_eval = {"motive": "Positive catalyst", "sentiment": 5, "impact": 7}

        with (
            patch("analyst.rss_fetcher.news_downloader", return_value=feed_run1),
            patch("analyst.news_analyst", return_value=fake_eval) as m_llm,
        ):
            df1 = analyst.sync_watchlist_news({"NVDA": ["nvidia"]}, csv_path=csv_path)
            assert m_llm.call_count == 2
            assert len(df1) == 2

            # Repeat run with identical headlines: 0 GPU calls
            df2 = analyst.sync_watchlist_news({"NVDA": ["nvidia"]}, csv_path=csv_path)
            assert m_llm.call_count == 2
            assert len(df2) == 2

        # Run 3: 1 cached headline + 1 new headline -> 1 GPU call, returns only the 2 live headlines
        with (
            patch("analyst.rss_fetcher.news_downloader", return_value=feed_run2),
            patch("analyst.news_analyst", return_value=fake_eval) as m_llm,
        ):
            df3 = analyst.sync_watchlist_news({"NVDA": ["nvidia"]}, csv_path=csv_path)
            assert m_llm.call_count == 1
            assert len(df3) == 2
            assert set(df3["title"]) == {"NVDA launches Blackwell Ultra", "NVDA beats Q4 expectations"}
            # Persisted CSV retains all 3 unique headlines seen so far
            assert len(pd.read_csv(csv_path)) == 3


def test_llm_client_structured_retry_and_flags() -> None:
    with patch.dict("os.environ", {"STRATA_API_KEY": ""}, clear=False):
        try:
            llm_client._resolve_config()
            raise AssertionError("Expected RuntimeError when STRATA_API_KEY is unset")
        except RuntimeError as exc:
            assert "STRATA_API_KEY" in str(exc)

    req = httpx.Request("POST", "http://127.0.0.1:8080/v1/chat/completions")
    news_responses = [
        httpx.Response(502, text='{"error":{"code":"structured_output_failed","message":"missing motive"}}', request=req),
        httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"motive":"Beat estimates","sentiment":5,"impact":7}'}}]},
            request=req,
        ),
    ]
    with (
        patch("llm_client._resolve_config", return_value=("http://127.0.0.1:8080/v1", "sk-test", "qwen4-test")),
        patch("llm_client.httpx.post", side_effect=news_responses) as m_post,
    ):
        result = analyst.news_analyst("NVDA", "NVDA beats Q3 estimates")
        assert result == {"motive": "Beat estimates", "sentiment": 5, "impact": 7}
        assert m_post.call_count == 2
        payload = m_post.call_args_list[0].kwargs["json"]
        assert payload["temperature"] == 0.0
        assert payload["presence_penalty"] == 0.0
        assert payload["reasoning_effort"] == "none"
        assert "reasoning_budget_tokens" not in payload
        assert payload["response_format"]["type"] == "json_schema"

    pdf_content = (
        '{"summary":"Q3 ok.","period_end_date":"2026-09-30","red_flags":[],'
        '"current_q_revenue_billions":10.0,"revenue_yoy_pct":12.0,'
        '"gross_margin_pct":null,"gross_margin_prior_year_pct":null,'
        '"next_q_revenue_billions":null,"next_q_gross_margin_pct":null,'
        '"cash_millions":5000.0,"free_cash_flow_millions":1200.0,'
        '"operating_income_millions":2500.0,"operating_income_prior_year_millions":2000.0,'
        '"marketable_securities_millions":0.0,"short_term_debt_millions":0.0,"long_term_debt_millions":0.0}'
    )
    pdf_resp = httpx.Response(200, json={"choices": [{"message": {"content": pdf_content}}]}, request=req)
    with (
        patch("llm_client._resolve_config", return_value=("http://127.0.0.1:8080/v1", "sk-test", "qwen4-test")),
        patch("llm_client.httpx.post", return_value=pdf_resp) as m_post,
    ):
        extracted = pdf_analyst.analyse_pdf("sample text")
        assert extracted["period_end_date"] == "2026-09-30"
        payload = m_post.call_args.kwargs["json"]
        assert payload["reasoning_effort"] == "low"
        assert payload["reasoning_budget_tokens"] == 1536


def run_tests() -> None:
    test_clean_release_html_keeps_table_rows_intact()
    test_sanitize_extraction_catches_real_world_anomalies()
    test_last_guidance_surprise_is_nan_when_latest_quarter_had_no_guidance()
    test_sync_watchlist_news_cache()
    test_llm_client_structured_retry_and_flags()
    print("All Extraction Sanity, HTML Table, News Cache & Strata Client assertions passed!")


if __name__ == "__main__":
    run_tests()
