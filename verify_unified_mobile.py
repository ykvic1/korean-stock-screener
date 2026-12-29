"""Manual Chromium smoke test of unified public research workspace at 390x844."""
from pathlib import Path
from zipfile import ZipFile
from io import StringIO
import csv
import json
import os
import re
from datetime import date
from playwright.sync_api import sync_playwright

# Production by default; CI also tests real checked-in market snapshots
# through a local static server, avoiding any external API calls.
URL = os.environ.get("V3_UNIFIED_URL", "https://ykvic1.github.io/korean-stock-screener/")
OUT = Path("verification")
OUT.mkdir(exist_ok=True)

with sync_playwright() as p:
    # CI uses verified preinstalled Chrome on the GitHub Ubuntu image;
    # manual local runs may still use Playwright's bundled Chromium.
    browser = p.chromium.launch(
        channel=os.environ.get('V3_MOBILE_BROWSER_CHANNEL') or 'chromium',
        headless=True,
    )
    context = browser.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=2, is_mobile=True, has_touch=True, accept_downloads=True
    )
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "[V3 workspace load]" in m.text else None)
    live_requests = []
    page.on("request", lambda req: live_requests.append(req.url.split("?")[0].rsplit("/", 1)[-1]))
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    assert page.url.rstrip("/") == URL.rstrip("/"), "root should serve unified UI directly"
    current = context.request.get(URL + "v3-operational-research-scores.json").json()
    rows = current["rows"]
    page.locator(".u-stock").first.wait_for(timeout=45000)
    assert page.locator("#stockSearch").is_visible()
    assert not page.locator("#researchPanel").is_visible()
    assert not page.locator("#personalRank").is_visible()
    assert not page.locator("#dataCollectionStatus").is_visible()
    assert page.locator("#stockSearch").evaluate("(e) => e.compareDocumentPosition(document.querySelector('#liveUpdates')) & Node.DOCUMENT_POSITION_FOLLOWING") 
    assert page.locator("#stockSearch").evaluate("(e) => e.compareDocumentPosition(document.querySelector('#krxCloseAlert')) & Node.DOCUMENT_POSITION_FOLLOWING")
    for skipped in ("quant.json", "official.json", "v3-current-observed-all-listed.csv",
                    "v3-issuer-last-observed-factors.json", "v3-forward-validation-results.json",
                    "v3-krx-derived-backfill-progress.json", "v3-dart-cashflow-gap-summary.json"):
        assert skipped not in live_requests, skipped
    assert "v3-operational-research-scores.json" in live_requests
    assert "v3-rank-history.json" in live_requests
    first_card = page.locator(".u-stock").first
    first_code = first_card.get_attribute("data-stock")
    assert first_card.locator(".u-rank-history").is_visible()
    assert f'{rows[first_code]["rank"]}위' in first_card.locator(".u-rank-history-label").inner_text()
    assert first_card.locator(".u-rank-spark").is_visible()
    assert page.locator("#liveProgressAsOf").inner_text() == current["asof"]
    assert page.locator("#liveProgressCoverage").inner_text() == (
        f'{sum(v["available"] >= 100 for v in rows.values()):,} / {len(rows):,}종목'
    )
    assert page.locator("#resultCount").inner_text().startswith(f'{len(rows):,}종목')
    for key in ("volume", "technical", "financial", "valuation", "momentum"):
        button = page.locator(f'[data-score-sort="area:{key}"]')
        button.click()
        assert button.get_attribute("aria-pressed") == "true"
        codes = page.locator(".u-stock").evaluate_all("(els) => els.map(e => e.dataset.stock)")
        expected = sorted(rows, key=lambda c: (
            -rows[c]["areas"][key]["points"] if rows[c]["score"] is not None else 1,
            -rows[c]["areas"][key]["available"] if rows[c]["score"] is not None else 0,
            -rows[c]["score"] if rows[c]["score"] is not None else 1,
            -rows[c]["available"], c))
        # Compare metric order rather than locale-dependent alphanumeric tie order.
        assert len(codes) == min(20, len(rows))
        assert [rows[c]["areas"][key]["points"] for c in codes] == [
            rows[c]["areas"][key]["points"] for c in expected[:len(codes)]]
        for code in codes:
            card = page.locator(f'[data-stock="{code}"]')
            assert card.locator(f'[data-pillar="{key}"]').evaluate("(e) => e.classList.contains('u-selected-pillar')")
            assert abs(float(card.locator(f'[data-pillar="{key}"] b').inner_text()) -
                       rows[code]["areas"][key]["points"]) <= 0.051
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#top100Only").click()
    assert page.locator("#resultCount").inner_text().startswith("100종목")
    page.locator("#stockSearch").fill("005930")
    page.locator('[data-stock="005930"]').click()
    assert page.locator(".u-operational-detail").is_visible()
    rank_detail = page.locator(".u-rank-detail")
    assert rank_detail.is_visible()
    rank_detail.locator("summary").click()
    latest_rank_row = rank_detail.locator("tbody tr").first
    assert current["asof"] in latest_rank_row.inner_text()
    if rows["005930"]["rank"] is not None:
        assert f'{rows["005930"]["rank"]}위' in latest_rank_row.inner_text()
    rank_detail.locator("summary").click()
    assert "기존 모델" not in page.locator(".u-operational-detail").inner_text()
    assert page.locator(".u-detail-market").evaluate("(e) => e.compareDocumentPosition(document.querySelector('.u-operational-detail')) & Node.DOCUMENT_POSITION_FOLLOWING")
    source_details = page.locator(".u-price-source-details")
    assert source_details.count() == 1
    assert source_details.get_attribute("open") is None
    assert not source_details.locator(".u-session-scope").is_visible()
    source_details.locator("summary").click()
    assert source_details.locator(".u-session-scope").is_visible()
    source_details.locator("summary").click()
    assert page.locator(".u-operational-detail table").evaluate("""t => {
      const cells = [...t.querySelectorAll('tbody tr td:nth-child(2)')];
      return cells.length >= 5 && cells.every(c => {
        const range=document.createRange(); range.selectNodeContents(c);
        return range.getClientRects().length === 1 && getComputedStyle(c).whiteSpace === 'nowrap'
          && c.scrollWidth <= c.clientWidth + 1;
      });
    }""")
    assert page.locator(".u-operational-detail").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    assert not page.locator(".u-legacy-model").count()
    page.locator("#detailClose").click()
    page.locator("#stockSearch").fill("")
    page.locator("#top100Only").click()
    page.locator('[data-score-sort="ops"]').click()
    assert page.locator(".u-stock").first.get_attribute("data-stock") == next(
        code for code, row in rows.items() if row["rank"] == 1)
    page.screenshot(path=str(OUT / "unified-mobile-live.png"), full_page=True)
    assert not errors, errors
    # Performance page uses only the saved aggregate feeds; no provider calls or invented outcomes.
    coverage = context.request.get(URL + "v3-forward-validation-coverage.json").json()
    outcomes = context.request.get(URL + "v3-forward-validation-results.json").json()
    page.locator(".u-header-more > summary").click()
    page.get_by_role("link", name="투자 성과 검증", exact=True).click()
    assert page.url.endswith("/performance.html")
    page.locator("#schedule tr").first.wait_for(timeout=20000)
    assert page.locator("#schedule tr").count() == 5
    assert coverage["latest_score_asof"] in page.locator("#status").inner_text()
    for months in ("1", "2", "3", "6", "12"):
        page.locator("#period").select_option(months)
        assert page.locator("#results tr").count() == 9
        if not coverage["horizons"][months]["archive_ready_count"]:
            assert "평가 대기" in page.locator("#window").inner_text()
            assert page.locator("#results td").evaluate_all(
                "(cells) => cells.every(c => c.textContent === '—')"
            )
        page.locator("#factorMarket").select_option("KOSDAQ")
        page.locator("#factorMarket").select_option("KOSPI")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert outcomes["performance_validated"] is False
    assert not errors, errors
    page.screenshot(path=str(OUT / "v31-performance-mobile.png"), full_page=True)
    # V3.2 is a separate view; no extra market/sector requests on live stock homepage.
    assert "v32-market-index-reference.json" not in live_requests
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    page.locator(".u-stock").first.wait_for(timeout=45000)
    page.locator(".u-header-more > summary").click()
    page.get_by_role("link", name="시장·업종 분석", exact=True).click()
    assert page.url.endswith("/market-sector.html")
    page.locator("#indexRows tr").first.wait_for(timeout=20000)
    assert page.locator("#indexRows tr").count() == 2
    assert "미확보" in page.locator("#flowValues").inner_text()
    raw_sector = context.request.get(URL + "v3-industry-observed-relative-strength.json").json()
    assert raw_sector["asof"] in page.locator("#sectorStatus").inner_text() or "미확인" in page.locator("#sectorStatus").inner_text()
    for market in ("all", "KOSPI", "KOSDAQ"):
        page.locator("#market").select_option(market)
        for horizon in ("m20", "m60", "m120"):
            page.locator("#period").select_option(horizon)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
        if market != "all":
            assert page.locator("#groups th").evaluate_all(
                "(els, market) => els.every(e => e.textContent.startsWith(market + ' · '))", market)
    page.locator("#market").select_option("all")
    for filter_name in ("recovery", "eligible", "dual", "earnings", "all"):
        page.locator("#watch").select_option(filter_name)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not errors, errors
    page.screenshot(path=str(OUT / "v32-market-sector-mobile.png"), full_page=True)
    # Continue the existing detailed research regression on the preserved research route.
    page.goto(URL + "research.html", wait_until="domcontentloaded", timeout=60000)
    assert page.url.endswith("/research.html")
    # Current PR259 interface has no coverageGateStatus/Rows elements.
    # Check the real market source snapshot and the unchanged stock-card UI.
    observed = context.request.get(URL + "v3-current-observed-all-listed-summary.json").json()
    evidence = context.request.get(URL + "v3-real-source-six-area-coverage.json").json()
    independent = context.request.get(URL + "v3-all-listed-scorecard-summary.json").json()
    # The six-area aggregate can lag because weekly technical evidence rotates
    # separately. Never use yesterday's DART census for today's annual totals;
    # a same-day, independently replayed scorecard may nonetheless contain
    # actual new DART receipts with valid provisional financial/value scores.
    market_day = date.fromisoformat(observed["asof"])
    dart_day = date.fromisoformat(evidence["market_asof"])
    dart_lag = (market_day - dart_day).days
    assert 0 <= dart_lag <= 10, "historical DART source must be a bounded prior market day"
    if dart_lag == 0:
        assert observed["listed_total"] == evidence["listed_total"], (
            "same-day DART issuer census mismatch must fail closed"
        )
    else:
        assert market_day.year == dart_day.year
    # The independently replayed legacy aggregate may also lag during the
    # new close's source publication. Do not certify it as today's data.
    independent_day = date.fromisoformat(independent["asof"])
    independent_lag = (market_day - independent_day).days
    assert 0 <= independent_lag <= 10, "independent replay must not be future or unbounded stale"
    if independent_lag == 0:
        assert independent["listed_total"] == observed["listed_total"]
        # A matching market date alone does not establish a matching source.
        # The independent price replay may correctly reject a same-day market
        # snapshot after its digest changed. In that case, keep technical and
        # momentum as different, uncomparable observations (not zero scores).
        # Volume can still be independently checked if its digest agrees.
        assert independent["source_sha256"]["catalog"] == observed["source_sha256"]["catalog"]
        assert independent["source_sha256"]["volume_observed"] == observed["source_sha256"]["volume"]
        assert independent["provisional_numeric_issuer_counts"]["volume"] == (
            observed["observed_issuer_counts"]["volume"]
        ), "shared source volume count mismatch"
        price_digest = independent["source_sha256"]["same_day_price_replay"]
        if price_digest is not None:
            assert price_digest == observed["source_sha256"]["price"], (
                "independent replay cannot treat a different price snapshot as current"
            )
            for area in ("technical", "momentum"):
                assert independent["provisional_numeric_issuer_counts"][area] == (
                    observed["observed_issuer_counts"][area]
                ), f"shared source {area} count mismatch"
        for area in ("financial", "valuation"):
            for snapshot in (independent["provisional_numeric_issuer_counts"],
                             observed["observed_issuer_counts"]):
                assert type(snapshot[area]) is int and 0 <= snapshot[area] <= independent["listed_total"]
    # Neither source can be promoted to independently certified investable scores.
    assert independent["full_six_pillar_certified_count"] == 0
    assert observed["certified_100point_count"] == 0
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "page overflows mobile"
    # The source snapshot overview is deliberately collapsed until requested.
    assert not page.locator("#marketSummary").evaluate("(el) => el.open")
    assert not page.locator("#advancedFilters").evaluate("(el) => el.open")
    assert page.locator("#stockSearch").is_visible()
    assert page.locator("#liveUpdates").is_visible()
    assert page.locator(".u-header-more > summary").is_visible()
    page.locator(".u-header-more > summary").click()
    assert page.locator('.u-header-actions a[href="patch-notes.html"]').is_visible()
    page.locator(".u-header-more > summary").click()
    # Research audit and two-stock comparison are available on demand.
    assert not page.locator("#researchPanel").evaluate("(el) => el.open")
    assert not page.locator("#stockCompare").evaluate("(el) => el.open")
    page.wait_for_function(
        "() => document.querySelector('#liveProgressCoverage')?.textContent.includes('종목')",
        timeout=20000,
    )
    public_receipts = context.request.get(
        URL + "v3-dart-historical-receipt-progress.json"
    ).json()
    comparison = context.request.get(
        URL + "v3-operational-research-comparison.json"
    ).json()
    r1d = comparison.get("operational_coverage")
    if (comparison.get("version") in ("v3-stable-r1d-operational-research", "v3-stable-r1e-operational-research")
            and r1d and comparison["asof"] <= observed["asof"]
            and r1d["listed_total"] == observed["listed_total"]):
        assert r1d["budgets"] == {"volume": 25, "technical": 30,
                                    "financial": 12.5, "valuation": 12.5,
                                    "momentum": 20}
        assert r1d["investment_score_certified"] is False
        model_label = "R1e" if "r1e" in comparison["version"] else "R1d"
        assert page.locator("#liveProgressAsOf").inner_text() == (
            comparison["asof"] + " · " + model_label + " 점수"
        )
        assert page.locator("#liveProgressCoverage").inner_text() == (
            f'{r1d["available_100_count"]:,} / {r1d["listed_total"]:,}종목 ({model_label})'
        )
    else:
        assert page.locator("#liveProgressAsOf").inner_text() == observed["asof"]
        assert page.locator("#liveProgressCoverage").inner_text() == (
            f'{observed["provisional_complete_100point_observation_count"]:,} / '
            f'{observed["listed_total"]:,}종목 (기존 모델)'
        )
    assert page.locator("#liveProgressDart").inner_text() == (
        f'{public_receipts["filing_months_checkpointed"]:,} / 120개월'
    )
    page.get_by_role("button", name="전 종목", exact=True).click()
    try:
        page.locator(".u-stock").first.wait_for(timeout=45000)
    except Exception:
        print("Unified UI diagnostics (no private raw market data):", json.dumps({
            "page_errors": errors[-5:],
            "state": page.locator("#state").inner_text(timeout=5000),
            "result_count": page.locator("#resultCount").inner_text(timeout=5000),
            "stock_cards": page.locator(".u-stock").count(),
            "empty_state": page.locator("#stockList").inner_text(timeout=5000)[:200],
            "sort": page.locator("#sort").input_value(timeout=5000),
        }, ensure_ascii=False))
        raise
    assert page.locator("#resultCount").inner_text().startswith(
        f'{observed["listed_total"]:,}종목'
    ), "R1d interactive all-listed view must include unpriced issuers"
    # Before selection, use the whole desktop width for a two-column issuer list.
    page.set_viewport_size({"width": 1440, "height": 900})
    desktop_grid = page.evaluate("""() => {
        const cards = [...document.querySelectorAll('#stockList .u-stock')].slice(0, 2);
        if (cards.length < 2) return {count: cards.length};
        const a = cards[0].getBoundingClientRect();
        const b = cards[1].getBoundingClientRect();
        return {
            count: cards.length,
            detailHidden: !document.querySelector('#detail').open,
            firstTop: Math.round(a.top), secondTop: Math.round(b.top),
            firstLeft: Math.round(a.left), secondLeft: Math.round(b.left),
            firstWidth: Math.round(a.width),
            overflow: document.documentElement.scrollWidth > innerWidth,
        };
    }""")
    assert desktop_grid["count"] == 2 and desktop_grid["detailHidden"], desktop_grid
    assert abs(desktop_grid["firstTop"] - desktop_grid["secondTop"]) < 3, desktop_grid
    assert desktop_grid["secondLeft"] > desktop_grid["firstLeft"] + 300, desktop_grid
    assert desktop_grid["firstWidth"] > 450 and not desktop_grid["overflow"], desktop_grid
    page.set_viewport_size({"width": 390, "height": 844})
    collection_status = page.locator("#dataCollectionStatus").inner_text()
    assert "초기 데이터 수집 완료 (결측 제외)" in collection_status
    assert "일일 자동 갱신 계속" in collection_status
    assert "정식 검증 진행 중" in collection_status
    assert page.locator("#sort").input_value() == "ops", "default sort must use provisional R1 operational points"
    operational = context.request.get(URL + "v3-operational-research-scores.json").json()
    first_card = page.locator(".u-stock").first
    first_code = first_card.get_attribute("data-stock")
    first_score = re.search(r"[0-9]+(?:\.[0-9]+)?", first_card.locator(".u-card-score strong").inner_text())
    assert first_score and float(first_score.group()) == operational["rows"][first_code]["score"], "visible operational score must equal server/CSV model"
    first_card.scroll_into_view_if_needed()
    list_scroll = page.evaluate("window.scrollY")
    second_code = page.locator(".u-stock").nth(1).get_attribute("data-stock")
    first_card.click()
    dialog = page.locator("dialog#detail")
    assert dialog.is_visible() and page.evaluate("window.scrollY") == list_scroll
    assert page.locator("#detailIdentity").inner_text().startswith(first_code)
    assert page.locator("#detailPrevious").is_disabled()
    assert page.locator(".u-detail-kpis strong").nth(1).inner_text() == f'{float(first_score.group()):.1f} / 100'
    page.locator("#detailNext").click()
    assert page.locator("#detailIdentity").inner_text().startswith(second_code)
    assert page.locator("#detailBody").evaluate("(el) => el.scrollTop") == 0
    page.locator("#detailPrevious").click()
    assert page.locator("#detailIdentity").inner_text().startswith(first_code)
    page.keyboard.press("Escape")
    dialog.wait_for(state="hidden")
    assert page.evaluate("window.scrollY") == list_scroll
    assert first_card.evaluate("(el) => el === document.activeElement")
    first_card.click()
    page.locator(".u-current-model > summary").click()
    assert page.locator(".u-operational-detail").is_visible()
    if operational["rows"][first_code]["available"] < 100:
        assert page.locator(".u-operational-missing summary").count() == 1
        assert "미관측 항목" in page.locator(".u-operational-missing summary").inner_text()
    else:
        assert "평가항목 100점 배점의 근거가 모두 관측" in page.locator(".u-operational-detail").inner_text()
    page.locator(".u-operational-detail details summary").filter(has_text="신규 점수 세부 근거").click()
    assert "거래 구조 12점은 완성된 장기 거래대금" in page.locator(".u-operational-detail").inner_text()
    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth"), "operational detail must fit mobile viewport"
    page.locator("#detailClose").click()
    historical = context.request.get(URL + "v3-historical-price-paths-20251113.json").json()
    assert historical["performance_validated"] is False
    search = page.locator("#stockSearch")
    search.fill("005930")
    page.locator('[data-stock="005930"]').click()
    price_path = page.locator("#detailHistoricalPrice")
    price_path.locator("summary").click()
    price_path.locator("tbody tr").last.wait_for()
    assert price_path.locator("tbody tr").count() == 5
    samsung = historical["rows"]["005930"]["paths"]["12"]
    assert price_path.locator(".u-history-value").inner_text() == f"{samsung[0]:+.1f}%"
    last = price_path.locator("tbody tr").last
    assert historical["valuations"]["12"] in last.inner_text()
    assert last.locator("td").last.inner_text() == f"{-samsung[1]:+.1f}%"
    assert "현금배당·거래비용을 제외한 과거 연구값" in price_path.inner_text()
    page.set_viewport_size({"width": 320, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "price history must fit narrow mobile"
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#detailClose").click()
    missing = next(code for code, row in historical["rows"].items()
                   if row["entry_observed"] and (row["paths"].get("12") or [None])[0] is None
                   and (operational["rows"].get(code, {}).get("name"),
                        operational["rows"].get(code, {}).get("market")) == (row["name"], row["market"]))
    search.fill(missing)
    page.locator(f'[data-stock="{missing}"]').click()
    price_path.locator("summary").click()
    price_path.locator("tbody tr").last.wait_for()
    assert price_path.locator(".u-history-value").inner_text() == "12개월 미산출"
    assert price_path.locator("tbody tr").last.locator("td").first.inner_text() == "미산출"
    page.locator("#detailClose").click()
    search.fill("")
    page.locator("#researchPanel > summary").click()
    coverage = page.locator("#historicalPriceCoverage")
    coverage.locator("summary").click()
    coverage.locator("tbody tr").last.wait_for()
    paths = historical["rows"].values()
    priced = sum(row["entry_observed"] and "12" in row["paths"]
                 and row["paths"]["12"][0] is not None for row in paths)
    assert coverage.locator(".u-history-value").inner_text() == (
        f'12개월 {priced:,} / {len(paths):,}종목'
    )
    assert coverage.locator("tbody tr").last.locator("td").all_inner_texts() == [
        f'{priced:,} / {len(paths):,}',
        f'{historical["priced"]["12"]:,} / {historical["cohort_size"]:,}',
    ]
    page.locator("#researchPanel > summary").click()
    # The existing comparison paths remain available and independently tested.
    page.locator("#advancedFilters > summary").click()
    page.locator("#sort").select_option("stable")
    page.locator("#advancedFilters > summary").click()
    assert page.locator("#sort").input_value() == "stable", "legacy stability comparison remains available"
    assert "안정형 보정" in page.locator(".u-card-score").first.inner_text()
    assert "시총" in page.locator(".u-card-meta").first.inner_text()
    assert "당일 거래대금" in page.locator(".u-card-meta").first.inner_text()
    assert page.locator("#top100Only").get_attribute("aria-pressed") == "false"
    # The actual stock list must show original factor dates, including carried
    # observations, rather than displaying an undated score-only ranking.
    card_dates = page.locator(".u-stock .u-card-meta")
    assert card_dates.count() > 0, "issuer score as-of dates must render on cards"
    assert re.search(r"\d{4}-\d{2}-\d{2}", card_dates.first.inner_text())
    dated_factors = page.locator(".u-stock .u-compact-pillars span[title]")
    assert dated_factors.count() >= 5
    assert "기준일" in dated_factors.first.get_attribute("title")
    assert "미검증" in dated_factors.first.get_attribute("title")
    # The requested research quick filter expands to all stocks, not just TOP100.
    assert page.locator("#obvLagOnly").is_visible()
    page.locator("#obvLagOnly").click()
    assert page.locator("#obvLagOnly").get_attribute("aria-pressed") == "true"
    assert page.locator('[data-tab="all"]').get_attribute("aria-pressed") == "true"
    assert "OBV 상승·주가 미반영" in page.locator("#resultCount").inner_text()
    assert "매수 신호는 아닙니다" in page.locator("#filterNotice").inner_text()
    page.locator("#obvLagOnly").click()
    assert page.locator("#obvLagOnly").get_attribute("aria-pressed") == "false"
    # Personal beta point scale is a provisional observed-budget normalization, not certification.
    assert page.locator("#personalRank").is_visible()
    page.locator("#personalRank").click()
    assert page.locator("#personalRank").get_attribute("aria-pressed") == "true"
    assert page.locator("#sort").input_value() == "personal"
    assert page.locator('[data-tab="all"]').get_attribute("aria-pressed") == "true"
    assert page.locator(".u-stock .u-card-score").first.is_visible()
    # Carried prior observations legitimately remain visible for a stock
    # without a same-day quote and may occupy the first full-market page.
    # Verify that restricted panel does not pretend to have a current chart.
    first_personal_card = page.locator(".u-stock").first
    if "가격 미관측" in first_personal_card.locator(".u-card-price small").inner_text():
        first_personal_card.click()
        assert "현재 가격 관측 목록에서 제외된 종목" in page.locator("#detail").inner_text()
        assert "가격·손절선·차트·기존 점수를 임의로 채우지 않습니다" in page.locator("#detail").inner_text()
        page.locator("#detailClose").click()
    # For price/stop visual contract, search a known current-priced issuer.
    # Search is global and independent of the visible top-20 sort window.
    price_market = context.request.get(URL + "data.json").json()
    priced_stock = price_market["stocks"][0]
    priced_code = priced_stock["code"]
    page.locator("#stockSearch").fill(priced_code)
    personal_card = page.locator(f'.u-stock[data-stock="{priced_code}"]')
    personal_card.wait_for(timeout=10000)
    assert any(label in personal_card.locator(".u-card-price small").inner_text()
               for label in ("FChart 기준가 ·", "KRX 대조 종가 ·")), (
        "known current-priced stock must not be relabeled unpriced"
    )
    quote_response = context.request.get(URL + "v3-regular-close-prices.json")
    if quote_response.ok:
        quote_report = quote_response.json()
        quote = quote_report.get("rows", {}).get(priced_code)
        if (quote_report.get("asof") == price_market["date"] and quote
                and quote.get("analysis_close") == priced_stock["price"]
                and quote.get("name") == priced_stock["name"]
                and quote.get("market") == priced_stock["market"]):
            assert "KRX 대조 종가 ·" in personal_card.locator(".u-card-price small").inner_text()
            assert personal_card.locator(".u-card-price b").inner_text() == f'{quote["close"]:,.0f}원'
            # The summary now reports date and linked/total counts, rather
            # than the old generic "KRX 대조 완료" phrase. Validate the actual
            # same-snapshot links and preserve the unmatched-source warning.
            expected_linked = 0
            for stock in price_market["stocks"]:
                candidate = quote_report.get("rows", {}).get(stock["code"])
                if (candidate and stock.get("price_date") == quote_report["asof"]
                        and candidate.get("name") == stock["name"]
                        and candidate.get("market") == stock["market"]
                        and candidate.get("analysis_close") == stock["price"]
                        and type(candidate.get("close")) in (int, float)
                        and candidate["close"] > 0):
                    expected_linked += 1
            priced_total = len(price_market["stocks"])
            expected_note = (f'{price_market["date"]} 정규장 종가 대조 '
                             f'{expected_linked:,} / {priced_total:,}종목')
            if expected_linked < priced_total:
                expected_note += " · 나머지는 FChart 잠정 기준가"
            assert expected_linked > 0
            assert page.locator("#regularCloseNote").inner_text() == expected_note
    personal_label = personal_card.locator(".u-card-score > small").last.inner_text()
    assert "개인환산" in personal_label
    first_normalized = personal_label.split("개인환산 ", 1)[1].removesuffix("점")
    # Complete 100/100 observations and eligible *partial* personal ratios
    # are distinct: the latter needs all five pillars and at least 75 points
    # of observed budget, even when the issuer census has 0 complete rows.
    personal_card.click()
    page.locator(".u-legacy-model > summary").click()
    assert "개인 연구용 100점 환산 · 미인증" in page.locator("#detail").inner_text()
    # Sketch-inspired detail scorecard: visible five bars plus a vertical 100-point
    # total. Show earned, observed-but-unearned, and missing budgets separately.
    scorecard = page.locator("#detail .u-score-visual")
    assert scorecard.is_visible()
    assert "총 100점 배점 · 미인증" in scorecard.inner_text()
    assert scorecard.locator(".u-score-total-track").is_visible()
    assert scorecard.locator(".u-score-row").count() == 5
    statuses = scorecard.locator(".u-score-row-status").all_inner_texts()
    available_by_pillar = [
        int(match.group(1)) if (match := re.search(r"확보 (\d+)/", status)) else 0
        for status in statuses
    ]
    ratio_eligible = all(points > 0 for points in available_by_pillar) and (
        sum(available_by_pillar) >= 75
    )
    assert (first_normalized != "—") == ratio_eligible, (
        "personal ratio must follow per-issuer five-pillar/75-point coverage,"
        " not the market-wide 100/100 issuer count"
    )
    if ratio_eligible:
        assert 0 <= float(first_normalized) <= 100
    assert scorecard.locator(".u-score-row").evaluate_all(
        "(rows) => rows.map(row => row.dataset.pillar)"
    ) == ["momentum", "valuation", "financial", "technical", "volume"]
    assert scorecard.locator(".u-score-row .u-score-track").count() == 5
    assert scorecard.locator(".u-score-row .u-score-earned").evaluate_all(
        "(nodes) => nodes.some(node => node.getBoundingClientRect().width > 5)"
    ), "CSP-safe CSSOM must actually paint nonzero horizontal score bars"
    assert scorecard.locator(".u-score-total-track > .u-score-earned").evaluate(
        "(node) => node.getBoundingClientRect().height > 5"
    ), "CSP-safe CSSOM must actually paint the vertical score bar"
    assert "미확보는 0점이 아닙니다" in scorecard.inner_text()
    # Each area opens directly from the bar. Source-limited evidence must
    # remain research-only, and expanded content must fit the narrow viewport.
    assert scorecard.locator(".u-score-row summary").count() == 5
    for pillar_index, (pillar, evidence_text) in enumerate([
        ("momentum", "시장 대비 20일"),
        ("technical", "일봉 패턴"),
        ("volume", "거래량 급증 후 매물 소화"),
        ("financial", "FCF"),
        ("valuation", "FCF"),
    ]):
        expander = scorecard.locator(f'.u-score-row[data-pillar="{pillar}"]')
        assert not expander.evaluate("(el) => el.open")
        expander.locator("summary").click()
        assert expander.evaluate("(el) => el.open")
        if expander.locator(".u-last-factor").count():
            retained_text = expander.locator(".u-last-factor").inner_text()
            if pillar == "valuation" and "이전 원천 일부 활용" in retained_text:
                assert "재계산됐지만" in retained_text
                assert "세부 근거의 관측일은 서로 다릅니다" in retained_text
            else:
                assert "관측 점수 유지" in retained_text
                assert "오늘 새로 계산된 점수가 아니며" in retained_text
            assert re.search(r"\d{4}-\d{2}-\d{2}", retained_text)
        elif available_by_pillar[pillar_index] > 0:
            assert evidence_text in expander.inner_text(), pillar
        assert "미확보는 0점으로 계산한 것이 아닙니다" in expander.inner_text()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        ), f"{pillar} evidence expansion must not overflow 390px mobile"
        expander.locator("summary").click()
        assert not expander.evaluate("(el) => el.open")
    assert page.evaluate(
        "document.documentElement.scrollWidth <= window.innerWidth"
    ), "five-area stock detail scorecard must not overflow mobile viewport"
    # A stop reference is displayed once, unscored, using the current 20/60
    # structural receipt. Never revive the old 20/45 scored-stop expander.
    stop_heading=page.locator("#detail h3").filter(has_text="20·60일 구조적 손절 참고선")
    assert stop_heading.count()==1
    assert "기존 점수용 손절선" not in page.locator("#detail").inner_text()
    assert page.locator("#detail details.u-stop-evidence").count()==0
    stop_reference=page.locator("#detail section.u-stop-reference")
    if stop_reference.count():
        stop_reference.locator(".u-stop-breakdown > summary").click()
        assert stop_reference.locator(".u-stop-evidence > div").count()==7
        assert "20일 이동평균선" in stop_reference.inner_text()
        assert "60일 이동평균선" in stop_reference.inner_text()
        assert "어떤 가점·감점도 없습니다" in stop_reference.inner_text()
        assert "하단 매물대" in stop_reference.inner_text()
        assert "패턴 무효화" in stop_reference.inner_text()
    else:
        assert "구조적 참고선 관측 대기" in page.locator("#detail").inner_text()
    for width in (320,390,430):
        page.set_viewport_size({"width":width,"height":844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
            "structural stop reference must fit mobile",width)
    page.set_viewport_size({"width":390,"height":844})
    # Every selected stock must disclose its FCF state without guessing missing accounts.
    deeper = page.locator("#detail .u-financial-evidence")
    assert not deeper.evaluate("(el) => el.open")
    deeper.locator("summary").first.click()
    fcf_status = page.locator("#detail .u-fcf-stock-status")
    assert fcf_status.is_visible()
    assert "FCF 확보 상태" in fcf_status.locator("summary").inner_text()
    fcf_status.locator("summary").click()
    fcf_detail = fcf_status.inner_text()
    if "연도별 공식 현금흐름 계정 확보 상태" in fcf_detail:
        assert all(f"{year}년" in fcf_detail for year in (2023, 2024, 2025))
        assert "기업이 실제로 공시하지 않았다고 단정할 수 없습니다" in fcf_detail
    else:
        # The tiny issuer-year derivative can lag the cashflow collection;
        # do not invent an account-specific reason during that interval.
        assert "개별 공시 원장" in fcf_detail
    assert "0점" in fcf_detail
    page.locator("#detailClose").click()
    page.locator("#personalRank").click()
    page.locator("#stockSearch").fill("")
    assert page.locator("#sort").input_value() == "stable"
    assert page.locator("#personalRank").get_attribute("aria-pressed") == "false"
    # Compare only stocks with the same available ceilings for ALL five pillars.
    page.locator("#advancedFilters > summary").click()
    assert page.locator("#coverageGroup option").count() > 1
    group = page.locator("#coverageGroup option").nth(1).get_attribute("value")
    assert group is not None and group.count("-") == 4
    page.locator("#coverageGroup").select_option(group)
    assert "5영역별 확보배점" in page.locator("#resultCount").inner_text()
    assert "세부원천·PIT" in page.locator("#filterNotice").inner_text()
    assert page.locator(".u-stock").count() > 0
    page.locator("#coverageGroup").select_option("all")
    assert "동일 그룹" not in page.locator("#resultCount").inner_text()
    page.locator("#advancedFilters > summary").click()
    # Side-by-side real tickers: compare earned/available and all five pillar evidence.
    page.locator("#stockCompare > summary").click()
    assert page.locator("#compareForm").is_visible()
    page.locator("#compareCodeA").fill("005930")
    page.locator("#compareCodeB").fill("000660")
    page.locator("#compareRun").click()
    assert page.locator("#compareResults").is_visible()
    assert "삼성전자" in page.locator("#compareResults").inner_text()
    assert "SK하이닉스" in page.locator("#compareResults").inner_text()
    assert page.locator("#compareResults .u-compare-table tbody tr").count() == 5
    assert page.locator("#compareResults .u-compare-bars-row").count() == 5
    assert page.locator("#compareResults .u-compare-meter").count() == 10
    assert "미확보" in page.locator("#compareResults .u-compare-bars").inner_text()
    # CSP-safe CSSOM widths: each bar represents the full pillar ceiling.
    assert page.locator("#compareResults .u-compare-meter").evaluate_all("""els =>
        els.every(el => Math.abs(
            [...el.children].reduce((sum,part) =>
                sum + (parseFloat(part.style.width) || 0), 0) - 100
        ) < 0.04)
    """), "comparison bars must be painted, not left at zero by CSP"
    assert page.evaluate("""() => {
        const box=document.querySelector('#compareResults .u-compare-bars').getBoundingClientRect();
        return box.left >= -2 && box.right <= innerWidth + 2;
    }"""), "two-stock bars must fit 390px without horizontal clipping"
    page.locator(".u-compare-table-details summary").click()
    assert page.locator("#compareResults .u-compare-table").is_visible()
    page.locator(".u-compare-table-details summary").click()
    assert "점수 우열" in page.locator("#compareStatus").inner_text() or (
        "관측 기준일" in page.locator("#compareStatus").inner_text()
    )
    # Users cannot compare a stock to itself or silently reuse a stale result.
    page.locator("#compareCodeB").fill("005930")
    assert page.locator("#compareResults").is_hidden()
    page.locator("#compareRun").click()
    assert "동일한 종목" in page.locator("#compareStatus").inner_text()
    page.locator("#compareReset").click()
    assert page.locator("#compareCodeA").input_value() == ""
    assert page.locator("#compareCodeB").input_value() == ""
    # Only source-dated provisional V3 points are displayed; no V2.2 rank.
    assert page.locator("#top100Only").get_attribute("aria-pressed") == "false"
    assert page.locator(".u-stock").first.locator(".u-card-score").is_visible()
    assert page.locator(".u-stock").first.locator(".u-compact-pillars").is_visible()
    assert page.locator(".u-compact-pillars [data-pillar='volume']").first.is_visible()
    volume = context.request.get(URL + "v3-volume-obv-observed.json").json()
    # New 6pt MA20/60 crossing replaces retired standalone OBV rise.
    # Legacy same-date sources remain a safe 10pt-only UI fallback; they
    # must never be mistaken for 16pt actually observed crossing evidence.
    if volume["schema"] == "v3-current-market-volume-ma-cross-provisional-research-0.2":
        assert volume["maximum_available_point_budget_per_observed_issuer"] == 16
        assert volume["base_available_point_budget_per_observed_issuer"] == 10
        assert volume["ma_cross_unavailable_is_not_zero"] is True
    else:
        assert volume["schema"] == "v3-current-market-volume-obv-provisional-research-0.1"
        assert volume["available_point_budget_per_observed_issuer"] == 16
    assert volume["observed_volume_candidate_issuers"] > 0
    volume_market_day = context.request.get(URL + "data.json").json()["date"]
    assert volume["asof"] <= volume_market_day, "future volume evidence is invalid"
    # The main scorecard must show only the source-observed 10..16/20 contribution.
    # A renamed but empty IAS card is an erroneous rollout.
    shown = page.locator('.u-compact-pillars span[data-pillar="volume"] b').first.inner_text()
    if volume["asof"] == volume_market_day:
        assert shown.strip() != "—", "real observed volume candidate not applied"
    elif shown.strip() != "—":
        # An independently source-dated issuer ledger may contain a later
        # validated volume factor even when the legacy aggregate is stale.
        # Reconcile the exact rendered issuer, observation date, points and budget;
        # do not label an old retained observation as current.
        card = page.locator(".u-stock").first
        code = card.get_attribute("data-stock")
        title = card.locator('.u-compact-pillars span[data-pillar="volume"]').get_attribute("title")
        if volume_market_day in title:
            ledger = context.request.get(URL + "v3-issuer-last-observed-factors.json").json()
            saved = ledger["rows"][code]
            factor = saved["factors"]["volume"]
            assert ledger["market_asof"] == volume_market_day
            assert saved["active"] is True and saved["code"] == code
            assert factor["source"] == "current_close_replay"
            assert factor["asof"] == volume_market_day
            assert abs(float(shown.strip()) - factor["points"]) <= 0.051
            assert f'확보 {factor["available"]}/20' in title
        else:
            assert re.search(r"기준일 \d{4}-\d{2}-\d{2}", title), "retained volume evidence must retain its date"
    assert page.locator(".u-compact-pillars span[data-pillar='technical']").first.is_visible()
    assert page.locator(".u-compact-pillars").first.locator("span[data-pillar]").count() == 5
    data = context.request.get(URL + "data.json").json()
    assert data["version"] == "2.0" and data["status"] == "success"
    # V3.0a acceptance: a matching official-source CSV must visibly restore
    # both partial financial and valuation points on the unified stock card.
    # The 5-factor UI must never silently hide a verified same-day overlay.
    if (observed["asof"] == data["date"]
            and observed["observed_issuer_counts"]["financial"] > 0
            and observed["observed_issuer_counts"]["valuation"] > 0):
        source_csv = context.request.get(URL + "v3-current-observed-all-listed.csv").text()
        source_rows = list(csv.DictReader(StringIO(source_csv.removeprefix(chr(0xfeff)))))
        personal_response = context.request.get(URL + "v3-personal-adjusted-score-summary.json")
        personal_source = personal_response.json() if personal_response.ok else {}
        listed_codes = {item["code"] for item in data["stocks"]}
        selected = next((
            item for item in source_rows
            if item["종목코드"] in listed_codes
            and item["가격자료기준일"] == observed["asof"]
            and item["재무_잠정점수"] != ""
            and item["밸류에이션_잠정점수"] != ""
            and item["재무_산출배점"] != ""
            and item["가치_산출배점"] != ""
        ), None)
        assert selected is not None, "no same-day financial/value research stock to verify"
        page.locator("#stockSearch").fill(selected["종목코드"])
        stock = page.locator(".u-stock")
        assert stock.count() == 1, "direct code search must find observed finance stock"
        for key, value_field, budget_field in (
            ("financial", "재무_잠정점수", "재무_산출배점"),
            ("valuation", "밸류에이션_잠정점수", "가치_산출배점"),
        ):
            cell = stock.locator(f'.u-compact-pillars span[data-pillar="{key}"]')
            eps_value = personal_source.get('valuation_overrides', {}).get(selected['종목코드']) if key == 'valuation' else None
            expected_points = eps_value['points'] if eps_value else float(selected[value_field])
            expected_budget = 20 if eps_value else int(selected[budget_field])
            assert cell.locator("b").inner_text().strip() == (
                f'{expected_points:.1f}'
            ), f"{key} source-observed points missing in rendered card"
            assert f'확보 {expected_budget}/20' in cell.get_attribute("title")
            assert "미검증" in cell.get_attribute("title")
        page.locator("#stockSearch").fill("")
    page.locator("#researchPanel > summary").click()
    assert page.locator("#marketSummary > summary").is_visible()
    page.locator("#marketSummary > summary").click()
    assert page.locator("#statAnalyzed").is_visible()
    displayed = int(page.locator("#statAnalyzed").inner_text().replace(",", ""))
    assert 0 < displayed <= data["candidate_count"]
    assert page.get_by_text("V3 잠정점수 산출 종목").is_visible()
    assert page.locator("#statV3").inner_text().strip().endswith("종목")
    page.locator("#marketSummary summary").click()
    assert not page.locator("#marketSummary").evaluate("(el) => el.open")
    # The V3 landing page must expose real saved-source progress without
    # claiming that current research coverage equals a verified investment rank.
    assert not page.locator("#dataReadiness").evaluate("(el) => el.open")
    page.locator("#dataReadiness > summary").click()
    page.wait_for_function(
        "() => document.getElementById('readinessStatus').textContent.includes('자료 기준일')"
        " || document.getElementById('readinessStatus').textContent.includes('출처 재검증 중')",
        timeout=15000
    )
    readiness = page.locator("#readinessStatus").inner_text()
    if "DART 동기화 대기" in readiness:
        assert dart_lag >= 1
        assert page.locator("#readinessPrice").inner_text() == (
            f"{observed['observed_issuer_counts']['technical']:,} / {observed['listed_total']:,}"
        )
        for field in ("Financial", "Cashflow", "FinancialIssuers",
                      "ValuationIssuers", "Provisional100"):
            assert page.locator("#readiness" + field).inner_text() == "동기화 대기"
        assert page.locator("#readinessCertified").inner_text() == "0종목"
        assert "독립 인증 전" in page.locator("#readinessNotes").inner_text()
    elif "당일 재무 잠정근거 확보" in readiness:
        assert dart_lag >= 1
        assert page.locator("#readinessFinancial").inner_text() == "동기화 대기"
        for field, key in (("Price", "technical"), ("FinancialIssuers", "financial"),
                           ("ValuationIssuers", "valuation")):
            assert page.locator("#readiness" + field).inner_text() == (
                f"{observed['observed_issuer_counts'][key]:,} / {observed['listed_total']:,}"
            )
        assert page.locator("#readinessCashflow").inner_text() == (
            f"{independent['observed_source_depth']['three_year_receipt_matched_fcf_issuers']:,} / "
            f"{observed['listed_total']:,}"
        )
        assert page.locator("#readinessProvisional100").inner_text() == (
            f"{observed['provisional_complete_100point_observation_count']:,}종목 · 미인증"
        )
        assert page.locator("#readinessCertified").inner_text() == "0종목"
        assert "DART 4개년 연도별 집계" in page.locator("#readinessNotes").inner_text()
        assert "독립 인증 전" in page.locator("#readinessNotes").inner_text()
    elif "자료 기준일" in readiness:
        assert dart_lag == 0
        assert observed["listed_total"] == evidence["listed_total"]
        observed = context.request.get(URL + "v3-current-observed-all-listed-summary.json").json()
        historical = context.request.get(URL + "v3-real-source-six-area-coverage.json").json()
        joined = context.request.get(URL + "v3-all-listed-scorecard-summary.json").json()
        expected_financial = sum(historical["historical_dart_company_years_with_accounts_by_fiscal"].values())
        expected_attempted = sum(historical["historical_dart_company_years_attempted_by_fiscal"].values())
        assert page.locator("#readinessFinancial").inner_text() == (
            f"{expected_financial:,} / {expected_attempted:,}"
        )
        assert page.locator("#readinessPrice").inner_text() == (
            f"{observed['observed_issuer_counts']['technical']:,} / {observed['listed_total']:,}"
        )
        if joined["asof"] == observed["asof"] and joined["listed_total"] == observed["listed_total"]:
            assert page.locator("#readinessCashflow").inner_text() == (
                f"{joined['observed_source_depth']['three_year_receipt_matched_fcf_issuers']:,} / "
                f"{observed['listed_total']:,}"
            )
        else:
            assert page.locator("#readinessCashflow").inner_text() == "미확인"
            assert "3개년 FCF 갱신 대기" in page.locator("#readinessNotes").inner_text()
        assert page.locator("#readinessFinancialIssuers").inner_text() == (
            f"{observed['observed_issuer_counts']['financial']:,} / {observed['listed_total']:,}"
        )
        assert page.locator("#readinessValuationIssuers").inner_text() == (
            f"{observed['observed_issuer_counts']['valuation']:,} / {observed['listed_total']:,}"
        )
        assert page.locator("#readinessProvisional100").inner_text() == (
            f"{observed['provisional_complete_100point_observation_count']:,}종목 · 미인증"
        )
        assert page.locator("#readinessCertified").inner_text() == "0종목"
        # The market-price snapshot can advance before the independently
        # replayed issuer coverage snapshot (including on the PR merge ref).
        # In that transition the UI must fail closed, not show yesterday's
        # nine-factor audit as today's observations.
        current_observed = (
            observed["asof"] == data["date"]
            and observed["listed_total"] == data["eligible_count"]
        )
        if current_observed and observed.get("financial_valuation_component_observed_issuers"):
            subfactors = page.locator("#fiveAreaCoverage details.u-subfactor-breakdown")
            subfactors.first.wait_for(state="attached", timeout=20000)
            assert subfactors.count() == 1
            subfactors.locator("summary").click()
            assert subfactors.locator("tbody tr").count() == 9
            assert "미확보 기업" in subfactors.inner_text()
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth"
            ), "nested factor audit mobile horizontal overflow"
            subfactors.locator("summary").click()
        elif not current_observed:
            assert page.locator("#fiveAreaCoverage details.u-subfactor-breakdown").count() == 0
            assert "자료 검증 후 표시" in page.locator("#fiveAreaCoverage").inner_text()
    else:
        # Market-close transition may leave legitimately mismatched snapshot
        # dates; the UI must show unknown rather than silently merge dates.
        for field in ("Financial", "Price", "Cashflow", "FinancialIssuers", "ValuationIssuers", "Provisional100", "Certified"):
            assert page.locator("#readiness" + field).inner_text() == "미확인"
    assert page.get_by_text("과거 파생자료 수집 실행 기록 확인 ↗").is_visible()
    page.locator("#dataReadiness > summary").click()
    assert not page.locator("#dataReadiness").evaluate("(el) => el.open")
    # Historical OpenDART receipts have their own private-source checkpoint
    # timeline, never mixed with the current market-day score readiness.
    assert not page.locator("#dartHistoryProgress").evaluate("(el) => el.open")
    page.locator("#dartHistoryProgress > summary").click()
    page.wait_for_function(
        "() => document.getElementById('dartHistoryStatus').textContent.includes('수집 기간')"
        " || document.getElementById('dartHistoryStatus').textContent.includes('목록 수집')"
        " || document.getElementById('dartHistoryStatus').textContent.includes('재검증 중')",
        timeout=15000
    )
    history_status = page.locator("#dartHistoryStatus").inner_text()
    if "수집 기간" in history_status or "목록 수집" in history_status:
        assert page.locator("#dartHistoryMonths").inner_text().endswith("개월")
        assert page.locator("#dartHistoryPages").inner_text().endswith("페이지")
        assert "접수 메타데이터" in page.locator("#dartHistoryReceipts").inner_text()
        if "목록 수집" in history_status:
            assert page.locator("#dartHistoryMonths").inner_text() == "120 / 120개월"
            assert "별도 검증 대상" in page.locator("#dartHistoryNotes").inner_text()
            assert "전수검증 완료" in history_status or "전수검증 미확인" in history_status
        else:
            assert "연구용" in history_status
            assert "인증 전" in page.locator("#dartHistoryNotes").inner_text()
    else:
        for field in ("Months", "Pages", "Receipts"):
            assert page.locator("#dartHistory" + field).inner_text() == "미확인"
    assert page.evaluate(
        "document.documentElement.scrollWidth <= window.innerWidth"
    ), "historical DART progress panel mobile overflow"
    page.locator("#dartHistoryProgress > summary").click()
    assert not page.locator("#dartHistoryProgress").evaluate("(el) => el.open")
    assert page.evaluate(
        "document.documentElement.scrollWidth <= window.innerWidth"
    ), "unified mobile horizontal overflow"
    code = page.locator(".u-stock").first.locator(".u-stock-name small").inner_text().split(" · ")[0]
    search = page.locator("#stockSearch")
    search.fill(code)
    assert page.locator(".u-stock").count() == 1
    # Search must not be trapped inside TOP100 nor whichever RSI/quant
    # secondary tab was selected; never silently omit a lower-ranked ticker.
    page.locator('[data-tab="rsi"]').click()
    other = data["stocks"][-1]["code"]
    assert other != code
    search.fill(other)
    assert page.locator(".u-stock").count() == 1
    assert other in page.locator(".u-stock").first.inner_text()
    assert "전체 시장 검색" in page.locator("#resultCount").inner_text()
    assert page.locator("#top100Only").get_attribute("aria-pressed") == "false"
    page.get_by_role("button", name="전 종목", exact=True).click()
    search.fill("__unknown_stock__")
    assert page.locator(".u-stock").count() == 0
    assert page.get_by_text("해당 조건을 만족하는 종목이 없습니다.", exact=False).is_visible()
    search.fill("")
    page.locator("#top100Only").click()
    assert page.locator("#top100Only").get_attribute("aria-pressed") == "true"
    # Zero source-scored candidates is allowed, and is NOT filled with V2.2.
    page.locator("#top100Only").click()
    assert page.locator("#top100Only").get_attribute("aria-pressed") == "false"
    assert page.locator(".u-stock").count() > 0
    page.locator("#advancedFilters summary").click()
    assert page.locator("#sort").is_visible()
    page.locator("#sort").select_option("score")
    page.locator("#advancedFilters summary").click()
    # Card order is provisional evidence-first, not the old 2.2 ranking.
    assert page.locator(".u-card-score").first.is_visible()
    assert "산출 배점" in page.locator(".u-card-coverage").first.inner_text()
    page.locator("#stockSearch").fill(priced_code)
    page.locator(f'.u-stock[data-stock="{priced_code}"]').click()
    assert page.locator("#detail").is_visible()
    details = page.locator("#detail").inner_text()
    assert "일봉 · 스윙 관찰" in details and "주봉 · 중기/장기 관찰" in details
    assert "5영역 잠정 점수" in details and "미인증" in details
    assert "손실 위험" in details
    page.locator("#detailClose").click()
    page.locator("#stockSearch").fill("")
    personal_value = page.evaluate("""async () => {
        const r=await fetch('v3-personal-adjusted-score-summary.json',{cache:'no-store'});
        return r.ok?await r.json():null;
    }""")
    price_codes = {row['code'] for row in data['stocks']}
    eps_candidates = [code for code in (personal_value or {}).get('valuation_overrides', {})
                      if code in price_codes]
    if eps_candidates:
        page.locator('#stockSearch').fill(eps_candidates[0])
        page.locator('.u-stock').first.click()
        page.locator(".u-legacy-model > summary").click()
        value_detail = page.locator('#detail .u-score-row[data-pillar="valuation"]')
        if not value_detail.evaluate('(el) => el.open'):
            value_detail.locator('summary').click()
        assert '가치20 개편' in value_detail.inner_text()
        assert 'EPS 성장' in value_detail.inner_text() and 'EPS 안정' in value_detail.inner_text()
        assert '2023~2025 기본 EPS' in value_detail.inner_text()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.locator('#detailClose').click()
        page.locator('#stockSearch').fill('')
    for scope in ("patterns","rsi","quant","discover"):
        page.locator(f'[data-tab="{scope}"]').click()
        assert page.locator(f'[data-tab="{scope}"]').get_attribute("aria-pressed") == "true"
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        ), f"horizontal overflow in {scope}"
    # Real narrow-screen geometry, not merely a 390px root scrollWidth:
    # an overflowing toolbar or 5 tiny columns can push visible controls
    # beyond the right edge even when the document itself clips overflow.
    for viewport_width in (320, 360, 390, 430, 600, 768):
        page.set_viewport_size({"width": viewport_width, "height": 844})
        mobile_geometry = page.evaluate("""() => {
            const w = window.innerWidth;
            const visible = el => {
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                return style.display !== 'none' && style.visibility !== 'hidden'
                    && rect.width > 0 && rect.height > 0;
            };
            const selectors = [
                '.u-wrap', '.u-header-inner', '.u-header-actions',
                '.u-header-actions > *', '.u-live-updates',
                '.u-live-updates-grid', '.u-live-updates-grid > div',
                '.u-intro', '.u-intro > summary',
                '.u-controls', '.u-quick-search', '#stockSearch', '.u-tabs',
                '.u-results', '.u-list-area', '.u-stock',
                '.u-stock .u-compact-pillars', '.u-stock .u-compact-pillars span'
            ];
            const over = [];
            for (const selector of selectors) {
                for (const el of document.querySelectorAll(selector)) {
                    if (!visible(el)) continue;
                    const rect = el.getBoundingClientRect();
                    if (rect.left < -2 || rect.right > w + 2) {
                        over.push({selector, left: Math.round(rect.left),
                            right: Math.round(rect.right)});
                    }
                }
            }
            const actions = [...document.querySelectorAll(
                '.u-header-actions > *')].filter(visible);
            return {
                width: w,
                docWidth: document.documentElement.scrollWidth,
                bodyWidth: document.body.scrollWidth,
                overflow: over,
                actionCount: actions.length,
                factorCount: document.querySelectorAll(
                    '.u-stock:first-child .u-compact-pillars span').length,
            };
        }""")
        assert mobile_geometry["width"] == viewport_width, mobile_geometry
        assert mobile_geometry["docWidth"] <= viewport_width + 1, mobile_geometry
        assert mobile_geometry["bodyWidth"] <= viewport_width + 1, mobile_geometry
        assert not mobile_geometry["overflow"], mobile_geometry
        assert mobile_geometry["actionCount"] == 2, mobile_geometry
        assert mobile_geometry["factorCount"] == 5, mobile_geometry
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator("#industryResearch > summary").click()
    industry_geometry = page.evaluate("""() => {
        const card = document.querySelector('#industryResearch');
        const items = [...card.querySelectorAll('.u-scroller')];
        return {
            cardRight: card.getBoundingClientRect().right,
            wrappers: items.map(el => ({
                left: el.getBoundingClientRect().left,
                right: el.getBoundingClientRect().right,
                scrollable: el.scrollWidth >= el.clientWidth,
            })),
            viewport: window.innerWidth,
        };
    }""")
    assert industry_geometry["cardRight"] <= industry_geometry["viewport"] + 2
    assert all(row["left"] >= -2 and row["right"] <= industry_geometry["viewport"] + 2
               for row in industry_geometry["wrappers"]), industry_geometry
    page.locator("#industryResearch summary").click()
    # Existing exporter remains downloadable without moving to legacy UI.
    with page.expect_download(timeout=30000) as dl:
        page.locator(".u-header-more > summary").click()
        page.get_by_role("link", name="전체 엑셀", exact=True).click()
    downloaded = dl.value
    downloaded.save_as(str(OUT / "unified-mobile-export.xlsx"))
    with ZipFile(OUT / "unified-mobile-export.xlsx") as z:
        assert z.testzip() is None and "xl/workbook.xml" in z.namelist()
    page.screenshot(path=str(OUT / "unified-mobile.png"), full_page=True)
    assert not errors, errors
    (OUT / "unified-mobile-result.json").write_text(
        json.dumps({
            "ui": "unified V3 primary workspace", "page": page.url,
            "viewport": "390x844", "analysed_stocks": displayed,
            "certified_v3_investable_score": False,
            "checks": ["primary page redirect", "one-screen search",
                       "daily+weekly research", "source status", "five scopes",
                       "V3 provisional coverage sum", "downside first",
                       "same-screen details", "Excel export", "horizontal overflow",
                       "no JavaScript errors"]
        }, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    browser.close()
