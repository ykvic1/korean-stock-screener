"""Read-only V3.0b release audit for the *five scored area* contract.

Public summaries measure availability, not independently authenticated market
facts. This module never turns a self-reported flag, a full observed weight, a
completed historical extraction window, or a caller's proof into a trade score.
It crosschecks already-published aggregate JSON and issuer CSV; no provider calls or writes.
The older six-pillar v3_release_gate remains unchanged for compatibility.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from decimal import Decimal, InvalidOperation
from io import StringIO
import re
from datetime import date
import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
MAX_INPUT_BYTES = 2_000_000
MAX_CSV_BYTES = 4_000_000
MAX_OPERATIONAL_BYTES = 7_000_000
AREA_WEIGHTS = {
    "volume": 20, "technical": 25, "financial": 20,
    "valuation": 20, "momentum": 15,
}
EXPECTED_SCORE_STATE = "provisional_observed_only_not_investment_grade"
R1D_VERSION = "v3-stable-r1d-operational-research"
R1E_VERSION = "v3-stable-r1e-operational-research"
# Independent published-contract limits, not a replacement scoring formula.
R1D_PART_LIMITS = {
    "volume": {"long_horizon_growth": 6, "persistence": 5,
               "concentration_quality": 2, "up_down_asymmetry": 2,
               "post_spike_absorption": 3, "correction_contraction": 1,
               "weekly_structure_increment": 2, "obv_price_divergence": 4},
    "technical": {"daily_pattern": 8.4, "weekly_pattern": 9.6,
                  "ma20_ma60_cross_near_ma240": 6, "daily_rsi": 1.2,
                  "weekly_rsi": 1.8, "long_ma_position": 1.8,
                  "independent_breakout_confirmation": 1.2},
    "financial": {"revenue_growth": 3.5, "operating_growth_margin": 3,
                  "cashflow_fcf_persistence": 3, "balance_sheet_strength": 3},
    "valuation": {"per_eps_quality_growth": 5, "pbr_equity_quality": 2.5,
                  "fcf_yield": 2.5, "sales_to_cap": 2.5},
    "momentum": {"existing_momentum": 15, "daily_ma_slope_turn": 2,
                 "weekly_ma_slope_turn": 3},
}
R1D_WEIGHTS = {a: sum(parts.values()) for a, parts in R1D_PART_LIMITS.items()}
assert R1D_WEIGHTS == {"volume": 25, "technical": 30, "financial": 12.5,
                       "valuation": 12.5, "momentum": 20}


class V30bInputError(ValueError):
    """Only fixed codes are emitted; never include file contents or issuer IDs."""


def _is_count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _check(ok: bool, issues: list[str], code: str) -> None:
    if not ok:
        issues.append(code)


def _histogram(value: Any, maximum: int, total: int,
               issues: list[str], code: str) -> dict[int, int] | None:
    if not isinstance(value, dict) or not value:
        issues.append(code)
        return None
    bins: dict[int, int] = {}
    for raw_weight, count in value.items():
        if (not isinstance(raw_weight, str) or not raw_weight.isdecimal()
                or str(int(raw_weight)) != raw_weight or not _is_count(count)):
            issues.append(code)
            return None
        weight = int(raw_weight)
        if weight > maximum:
            issues.append(code)
            return None
        bins[weight] = count
    _check(sum(bins.values()) == total, issues, code)
    return bins


def _valid_iso_day(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def r1d_public_reconciles(report: Any, comparison: Any,
                          catalog: Any = None) -> dict | None:
    """Replay *all* operational parts and coverage, without authorizing scores.

    The old five-area source audit uses different weights (20/25/20/20/15).
    Never use its full-100 issuer count as the operational R1d readiness count.
    """
    if not isinstance(report, dict) or not isinstance(comparison, dict):
        return None
    day = report.get("asof")
    digest = report.get("source_digest")
    rows = report.get("rows")
    total = report.get("listed_total")
    coverage = comparison.get("operational_coverage")
    if (report.get("version") not in (R1D_VERSION, R1E_VERSION) or
        report.get("format") != "compact-parts-v1" or
        report.get("status") != "provisional_operational" or
        report.get("investment_score_certified") is not False or
        report.get("performance_validated") is not False or
        report.get("missing_is_not_zero") is not True or
        report.get("unobserved_weight_not_normalized") is not True or
        report.get("provider_calls") != 0 or
        report.get("budgets") != R1D_WEIGHTS or
        not _valid_iso_day(day) or
        type(digest) is not str or not re.fullmatch("[0-9a-f]{64}", digest) or
        not _is_count(total) or not 100 <= total <= 6000 or
        type(rows) is not dict or len(rows) != total or
        comparison.get("asof") != day or
        comparison.get("version") != report.get("version") or
        comparison.get("performance_validated") is not False or
        not isinstance(coverage, dict) or
        coverage.get("status") != "provisional_operational" or
        coverage.get("source_digest") != digest or
        coverage.get("budgets") != R1D_WEIGHTS or
        coverage.get("listed_total") != total or
        coverage.get("provider_calls") != 0 or
        coverage.get("investment_score_certified") is not False or
        coverage.get("performance_validated") is not False or
        coverage.get("missing_is_not_zero") is not True):
        return None
    if catalog is not None:
        if not isinstance(catalog, dict) or not _valid_iso_day(catalog.get("date")):
            return None
        if catalog["date"] == day:
            members = catalog.get("rows")
            if (catalog.get("listed_total") != total or type(members) is not list or
                len(members) != total or any(type(m) is not dict for m in members)):
                return None
            identities = {m.get("code"): (m.get("name"), m.get("market"))
                          for m in members}
            if (len(identities) != total or
                any(identities.get(code) != (r.get("name"), r.get("market"))
                    for code, r in rows.items())):
                return None
    counts = {"ranked_count": 0, "available_100_count": 0,
              "available_95_count": 0, "available_90_count": 0}
    liquidity=report.get('liquidity_adjustment')
    applied=False
    observed=0
    if liquidity is not None:
        if (not isinstance(liquidity,dict) or liquidity.get('asof')!=day
                or liquidity.get('listed_count')!=total or liquidity.get('venue_scope_verified') is not False
                or liquidity.get('status') not in ('applied','pending')):
            return None
        applied=liquidity['status']=='applied'
        if applied:
            sessions=liquidity.get('sessions')
            if (report['version']!=R1E_VERSION or not isinstance(sessions,list) or len(sessions)!=5
                    or any(not _valid_iso_day(d) for d in sessions) or sessions!=sorted(set(sessions)) or sessions[-1]!=day
                    or liquidity.get('source') not in ('saved_operating_catalog','saved_catalog_plus_dec03_KRX_reference')):
                return None
        elif liquidity.get('source') is not None or liquidity.get('sessions')!=[]:
            return None
    ranked = []
    def number(value):
        return type(value) in (int, float) and math.isfinite(value)
    def near(a, b):
        return number(a) and number(b) and abs(a - b) < 0.00002
    for code, item in rows.items():
        if (type(code) is not str or not re.fullmatch("[0-9A-Z]{6}", code)
            or type(item) is not dict or not isinstance(item.get("name"), str)
            or not item["name"].strip() or item.get("market") not in ("KOSPI", "KOSDAQ")
            or not _valid_iso_day(item.get("asof")) or item["asof"] > day
            or not number(item.get("available"))
            or not 0 <= item["available"] <= 100
            or type(item.get("parts")) is not dict
            or set(item["parts"]) != set(R1D_WEIGHTS)
            or type(item.get("areas")) is not dict
            or set(item["areas"]) != set(R1D_WEIGHTS)
            or not number(item.get("capital_deduction"))
            or not 0 <= item["capital_deduction"] <= 5
            or not number(item.get("stop_adjustment"))
            or not -3 <= item["stop_adjustment"] <= 2
            or (report["version"] == R1E_VERSION and item["stop_adjustment"] != 0)
            or not number(item.get("risk_deduction"))
            or not 0 <= item["risk_deduction"] <= 5
            or item.get("risk_status") not in ("unknown", "partial")
            or type(item.get("risk_warnings")) is not list
            or any(type(w) is not str for w in item["risk_warnings"])):
            return None
        points = available = 0
        all_dates = []
        for area, limits in R1D_PART_LIMITS.items():
            ps = item["parts"][area]
            if type(ps) is not dict or not set(ps).issubset(limits):
                return None
            subtotal = ceiling = 0
            for key, p in ps.items():
                if (type(p) is not list or len(p) != 3 or
                    not number(p[0]) or not number(p[1]) or
                    not 0 <= p[0] <= p[1] <= limits[key] or
                    p[1] <= 0 or not _valid_iso_day(p[2]) or p[2] > day):
                    return None
                subtotal += p[0]
                ceiling += p[1]
                all_dates.append(p[2])
            saved = item["areas"][area]
            if (type(saved) is not dict or
                not near(saved.get("points"), subtotal) or
                not near(saved.get("available"), ceiling) or
                ceiling > R1D_WEIGHTS[area] + .000001):
                return None
            points += subtotal
            available += ceiling
        if not near(available, item["available"]):
            return None
        if (item.get("oldest_asof") != (min(all_dates) if all_dates else None)
            or item["asof"] != (max(all_dates) if all_dates else day)):
            return None
        lp=item.get('liquidity_points')
        if lp is not None:
            if not applied or type(lp) is not int or lp not in (-5,-3,-1,1,3,5) or item.get('liquidity_status')!='reference_observed':
                return None
            observed+=1
        elif liquidity is not None and item.get('liquidity_status') not in ('missing','all_rounded_zero'):
            return None
        if not available:
            if item.get("score") is not None or item.get("base") is not None or item.get("rank") is not None:
                return None
        else:
            if not near(points, item.get("base")) or not number(item.get("score")):
                return None
            old_stop = item["stop_adjustment"] if report["version"] == R1D_VERSION else 0
            expected = max(0, min(100, points - item["capital_deduction"] +
                                  old_stop - item["risk_deduction"] + (lp or 0)))
            rounded = math.floor((expected + 2.220446049250313e-16) * 10 + .5) / 10
            if not near(item["score"], rounded):
                return None
            if type(item.get("rank")) is not int or not 1 <= item["rank"] <= total:
                return None
            ranked.append((code, item["score"], item["available"], item.get("rank")))
        for threshold, name in ((100, "available_100_count"),
                                (95, "available_95_count"),
                                (90, "available_90_count")):
            counts[name] += item["available"] >= threshold
    for rank, (_, _, _, supplied) in enumerate(sorted(
            ranked, key=lambda x: (-x[1], -x[2], x[0])), 1):
        if supplied != rank:
            return None
    if liquidity is not None and (liquidity.get('observed_count')!=observed or (applied and observed==0)):
        return None
    counts["ranked_count"] = len(ranked)
    if any(coverage.get(k) != v for k, v in counts.items()):
        return None
    return {"asof": day, "listed_total": total, **counts}



# Independent replay of the already-public issuer CSV against aggregate JSON.
# This is publication coherence, NEVER KRX price, DART scope or PIT proof.
CSV_COLUMNS = (
    "종목코드", "종목명", "시장", "가격자료기준일",
    "거래량_OBV_잠정점수", "거래량_OBV_산출배점",
    "기술_잠정점수", "기술_산출배점",
    "재무_잠정점수", "밸류에이션_잠정점수",
    "모멘텀_잠정점수", "모멘텀_산출배점",
    "관측잠정합계_100점중", "산출가능배점_100점중",
    "미확보배점_100점중", "정식투자점수", "투자등급",
    "재무_산출배점", "가치_산출배점",
    "FCF자산3년_잠정점수", "FCF수익률_잠정점수",
    "손절거리_참고_퍼센트", "손절심각도_연구가감점_총점미반영",
    "손절심각도_연구상태",
)
MONEY_DATE_COLUMNS = ("거래대금_일봉자료기준일", "거래대금_주봉자료기준일")


def _csv_columns_valid(fields):
    return fields in (list(CSV_COLUMNS),list(CSV_COLUMNS+MONEY_DATE_COLUMNS))


def _money_dates_valid(row):
    if MONEY_DATE_COLUMNS[0] not in row:
        return True
    daily,weekly=(row.get(key) for key in MONEY_DATE_COLUMNS)
    if daily==weekly=="":
        return True
    return (_valid_iso_day(daily) and _valid_iso_day(weekly)
            and max(weekly,daily)<=row.get("가격자료기준일",""))


CSV_AREA_FIELDS = {
    "volume": ("거래량_OBV_산출배점", "거래량_OBV_잠정점수"),
    "technical": ("기술_산출배점", "기술_잠정점수"),
    "financial": ("재무_산출배점", "재무_잠정점수"),
    "valuation": ("가치_산출배점", "밸류에이션_잠정점수"),
    "momentum": ("모멘텀_산출배점", "모멘텀_잠정점수"),
}


def _csv_integer(raw: Any, maximum: int) -> int:
    if raw == "":
        return 0
    if (not isinstance(raw, str) or not re.fullmatch(r"0|[1-9][0-9]{0,2}", raw)
            or int(raw) > maximum):
        raise ValueError("invalid_weight")
    return int(raw)


def _csv_points(raw: Any, maximum: int) -> Decimal | None:
    if raw == "":
        return None
    if not isinstance(raw, str) or len(raw) > 60:
        raise ValueError("invalid_points")
    try:
        number = Decimal(raw)
    except InvalidOperation:
        raise ValueError("invalid_points") from None
    if not number.is_finite() or number < 0 or number > maximum:
        raise ValueError("invalid_points")
    return number


STOP_RESEARCH_STATES = {
    "reference_only",
    "source_unavailable", "too_close_to_market_noise",
    "low_distance_but_unconfirmed_setup",
    "bounded_downside_and_reference_room",
    "medium_loss_distance", "elevated_loss_distance",
    "wide_structural_loss_distance",
}


def _research_decimal(raw: Any, *, signed=False) -> Decimal | None:
    if raw == "":
        return None
    if type(raw) is not str or len(raw) > 60:
        raise ValueError("invalid_research_number")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValueError("invalid_research_number") from None
    maximum, minimum = (5, -5) if signed else (100, 0)
    if not value.is_finite() or not minimum <= value <= maximum:
        raise ValueError("invalid_research_number")
    return value


def _stop_research_csv(row: dict[str, str]) -> str:
    """Validate a separate reference; legacy published research remains readable."""
    distance = _research_decimal(row["손절거리_참고_퍼센트"])
    adjustment = _research_decimal(
        row["손절심각도_연구가감점_총점미반영"], signed=True)
    status = row["손절심각도_연구상태"]
    if status not in STOP_RESEARCH_STATES:
        raise ValueError("unknown_stop_research_status")
    if status == "source_unavailable":
        if adjustment is not None:
            raise ValueError("unverified_stop_adjustment")
        return "unavailable"
    if status == "reference_only":
        if distance is None or not 0 < distance < 100 or adjustment is not None:
            raise ValueError("invalid_stop_reference_only")
        return "neutral_research_only"
    if distance is None or not 0 < distance < 100 or adjustment is None:
        raise ValueError("invalid_stop_research_reference")
    if status == "too_close_to_market_noise":
        ok = distance < 3 and adjustment == -3
    elif status == "bounded_downside_and_reference_room":
        ok = 3 <= distance <= 8 and 0 <= adjustment <= 3
    elif status == "low_distance_but_unconfirmed_setup":
        ok = 3 <= distance <= 8 and adjustment == 0
    elif status == "medium_loss_distance":
        ok = 8 < distance <= 12 and -1 <= adjustment < 0
    elif status == "elevated_loss_distance":
        ok = 12 < distance <= 15 and -3 <= adjustment < -1
    else:
        ok = 15 < distance < 100 and -5 <= adjustment <= -3
    if not ok:
        raise ValueError("risk_band_score_mismatch")
    return ("bonus_research_only" if adjustment > 0 else
            "penalty_research_only" if adjustment < 0 else
            "neutral_research_only")


def _secondary_scorecard_counts_bounded_by_matched_fcf(
        observed: Any, base_counts: Any) -> bool:
    """Allow only source-attributed FCF enlargement over the older scorecard.

    The independently source-replayed current CSV is authoritative for current
    coverage. The slower auxiliary research scorecard may omit a few FCF-only
    companies even for the same market date. Technical/volume/momentum must
    still agree exactly; no arbitrary missing data can be promoted.
    """
    if (not isinstance(observed, dict) or not isinstance(base_counts, dict)
            or set(base_counts) != set(AREA_WEIGHTS)):
        return False
    live = observed.get("observed_issuer_counts")
    if not isinstance(live, dict) or set(live) != set(AREA_WEIGHTS):
        return False
    listed = observed.get("listed_total")
    if not _is_count(listed) or listed == 0:
        return False
    fcf = observed.get("fcf_observed_issuer_counts")
    for area in AREA_WEIGHTS:
        current = live.get(area)
        baseline = base_counts.get(area)
        if (not _is_count(current) or current > listed
                or not _is_count(baseline) or baseline > current):
            return False
        if area in ("volume", "technical", "momentum"):
            if baseline != current:
                return False
            continue
        if baseline < current:
            key = "financial4" if area == "financial" else "valuation5"
            if (observed.get("fcf_reference_join_status") !=
                    "same_fiscal_year_scope_receipt_replayed"
                    or not isinstance(fcf, dict)
                    or not _is_count(fcf.get(key))
                    or fcf[key] > listed
                    or current - baseline > fcf[key]):
                return False
    return True


def issuer_csv_reconciles(observed: Any, scorecard: Any,
                          csv_text: Any) -> bool:
    """Recompute all 2,497 issuer weights/histograms; return only a boolean.

    Names, tickers and amounts are intentionally never returned to the report.
    A matching CSV cannot independently certify source data or trading scores.
    """
    if (not isinstance(observed, dict) or not isinstance(scorecard, dict)
            or type(csv_text) is not str
            or len(csv_text.encode("utf-8")) > MAX_CSV_BYTES):
        return False
    try:
        reader = csv.DictReader(StringIO(csv_text.lstrip("\ufeff"), newline=""),
                                strict=True)
        if not _csv_columns_valid(reader.fieldnames):
            return False
        area_hist = {key: Counter() for key in AREA_WEIGHTS}
        fcf_subfactor_counts = {"financial4": 0, "valuation5": 0}
        stop_research_counts = Counter()
        total_hist, market_hist = Counter(), {"KOSPI": Counter(), "KOSDAQ": Counter()}
        complete, partial, missing = {}, {}, {}
        seen = set()
        overlaps = 0
        for row in reader:
            if (not _money_dates_valid(row) or None in row or any(v is None for v in row.values())
                    or not re.fullmatch(r"[0-9A-Z]{6}", row["종목코드"])):
                return False
            code = row["종목코드"]
            market = row["시장"]
            if (code in seen or market not in market_hist
                    or row["가격자료기준일"] != observed.get("asof")
                    or not row["종목명"] or len(row["종목명"]) > 120
                    or row["정식투자점수"] != ""
                    or row["투자등급"] != "미검증 연구용"):
                return False
            seen.add(code)
            weights = {}
            points_by_area = {}
            earned = Decimal(0)
            for area, (weight_key, points_key) in CSV_AREA_FIELDS.items():
                weight = _csv_integer(row[weight_key], AREA_WEIGHTS[area])
                points = _csv_points(row[points_key], weight)
                if (weight == 0) != (points is None):
                    return False
                weights[area] = weight
                points_by_area[area] = points
                area_hist[area][weight] += 1
                if points is not None:
                    earned += points
            # The two separately sourced FCF subfactors are displayed in the
            # public CSV. Validate them too: an unverified or forged subscore
            # must never pass merely because the five-pillar totals match.
            for label, area, maximum, key in (
                    ("FCF자산3년_잠정점수", "financial", 4, "financial4"),
                    ("FCF수익률_잠정점수", "valuation", 5, "valuation5")):
                subpoints = _csv_points(row[label], maximum)
                if subpoints is not None:
                    if (weights[area] < maximum
                            or points_by_area[area] is None
                            or subpoints > points_by_area[area]):
                        return False
                    fcf_subfactor_counts[key] += 1
            stop_research_counts[_stop_research_csv(row)] += 1
            available = sum(weights.values())
            if (_csv_integer(row["산출가능배점_100점중"], 100) != available
                    or _csv_integer(row["미확보배점_100점중"], 100)
                    != 100 - available):
                return False
            reported = _csv_points(row["관측잠정합계_100점중"], 100)
            if available == 0:
                if reported is not None:
                    return False
            elif reported is None or abs(reported - earned) > Decimal("0.001"):
                return False
            total_hist[available] += 1
            market_hist[market][available] += 1
            overlaps += all(weight > 0 for weight in weights.values())
            if len(seen) > observed.get("listed_total", 0):
                return False
        if len(seen) != observed.get("listed_total"):
            return False
        for area, bins in area_hist.items():
            maximum = AREA_WEIGHTS[area]
            complete[area] = bins[maximum]
            missing[area] = bins[0]
            partial[area] = sum(count for w, count in bins.items()
                                if 0 < w < maximum)
        return (
            dict(total_hist) == {
                int(k): v for k, v in observed["available_weight_distribution"].items()}
            and {market: dict(bins) for market, bins in market_hist.items()} == {
                market: {int(k): v for k, v in hist.items()}
                for market, hist in observed["available_weight_distribution_by_market"].items()}
            and {area: {str(k): v for k, v in hist.items()}
                 for area, hist in area_hist.items()} ==
                observed["area_available_weight_distribution"]
            and complete == observed["complete_area_issuer_counts"]
            and partial == observed["partial_area_issuer_counts"]
            and missing == observed["unacquired_area_issuer_counts"]
            and {area: complete[area] + partial[area] for area in AREA_WEIGHTS}
                == observed["observed_issuer_counts"]
            and observed["five_area_observed_overlap_issuers"] == overlaps
            and observed["observed_any_factor_issuers"]
                == len(seen) - total_hist[0]
            and observed["provisional_complete_100point_observation_count"]
                == total_hist[100]
            and observed.get("fcf_observed_issuer_counts") == fcf_subfactor_counts
            and observed.get("stop_loss_severity_research_counts") ==
                {status: stop_research_counts[status] for status in (
                    "bonus_research_only", "penalty_research_only",
                    "neutral_research_only", "unavailable")}
            and observed.get("stop_risk_adjustment_is_not_part_of_100point_total")
                is True
            and observed.get("stop_risk_historical_probability_unverified")
                is True
            and _secondary_scorecard_counts_bounded_by_matched_fcf(
                observed, scorecard.get("provisional_numeric_issuer_counts"))
        )
    except (ValueError, KeyError, TypeError, AttributeError, csv.Error):
        return False



def issuer_fcf_preview_reconciles(
        observed: Any, csv_text: Any, preview: Any) -> bool:
    """Exact issuer-by-issuer FCF subscore replay from the public DART preview.

    This closes a cross-issuer substitution gap that simple subfactor counts
    cannot detect. It verifies only published research consistency, never
    validates original DART filings, historical PIT, or investment approval.
    """
    if (not isinstance(observed, dict) or not isinstance(preview, dict)
            or type(csv_text) is not str
            or len(csv_text.encode("utf-8")) > MAX_CSV_BYTES
            or preview.get("schema") !=
            "v3-actual-dart-fcf-raw-feature-and-peer-preview-0.1"
            or preview.get("asof") != observed.get("asof")
            or preview.get("listed_total") != observed.get("listed_total")
            or preview.get("source_same_filing_scope_receipt_checked") is not True
            or preview.get("hist_PIT_verified") is not False
            or preview.get("joined_to_main_v3_ranking") is not False
            or preview.get("buy_recommendations_authorized") is not False):
        return False
    try:
        rows = preview["rows"]
        if (type(rows) is not list
                or len(rows) > observed["listed_total"]):
            return False
        expected = {}
        for item in rows:
            if type(item) is not dict:
                return False
            code = item.get("code")
            if (type(code) is not str
                    or not re.fullmatch(r"[0-9A-Z]{6}", code)
                    or code in expected
                    or item.get("asof") != observed["asof"]
                    or item.get("market") not in ("KOSPI", "KOSDAQ")
                    or item.get("strict_receipt_scope_matched") is not True
                    or item.get("scoring_certified") is not False
                    or item.get("historical_PIT_certified") is not False):
                return False
            points = {}
            for label, cap, weight_key, value_key in (
                    ("FCF자산3년_잠정점수", 4,
                     "financial_fcf_assets_available_max",
                     "financial_fcf_assets_candidate_points"),
                    ("FCF수익률_잠정점수", 5,
                     "valuation_fcf_yield_available_max",
                     "valuation_fcf_yield_candidate_points")):
                weight = item.get(weight_key)
                value = item.get(value_key)
                if type(weight) is not int or weight not in (0, cap):
                    return False
                if weight == 0:
                    if value is not None:
                        return False
                    points[label] = None
                else:
                    if (type(value) not in (int, float)
                            or not 0 <= value <= cap):
                        return False
                    numeric = Decimal(str(value))
                    if not numeric.is_finite():
                        return False
                    points[label] = numeric
            expected[code] = (item["market"], points)
        from v3_v30b_fcf_source_audit import reviewed_fcf_rows
        for code,entry in reviewed_fcf_rows(observed,preview).items():
            market,points=expected.get(code,(entry["market"],{
                "FCF자산3년_잠정점수":None,"FCF수익률_잠정점수":None}))
            if market!=entry["market"] or points["FCF자산3년_잠정점수"] is not None:
                return False
            points["FCF자산3년_잠정점수"]=Decimal(str(entry["points"]))
            expected[code]=(market,points)

        reader = csv.DictReader(
            StringIO(csv_text.lstrip("\ufeff"), newline=""), strict=True)
        if not _csv_columns_valid(reader.fieldnames):
            return False
        seen = set()
        counts = {"financial4": 0, "valuation5": 0}
        for row in reader:
            if not _money_dates_valid(row) or None in row or any(v is None for v in row.values()):
                return False
            code = row["종목코드"]
            if (code in seen or not re.fullmatch(r"[0-9A-Z]{6}", code)
                    or row["가격자료기준일"] != observed["asof"]):
                return False
            seen.add(code)
            source = expected.get(code)
            for field, cap, count_key in (
                    ("FCF자산3년_잠정점수", 4, "financial4"),
                    ("FCF수익률_잠정점수", 5, "valuation5")):
                shown = _csv_points(row[field], cap)
                correct = source[1][field] if source is not None else None
                if shown != correct:
                    return False
                if shown is not None:
                    counts[count_key] += 1
            if source is not None and row["시장"] != source[0]:
                return False
        return (len(seen) == observed["listed_total"]
                and set(expected).issubset(seen)
                and counts == observed.get("fcf_observed_issuer_counts"))
    except (ValueError, KeyError, TypeError, AttributeError, csv.Error,
            InvalidOperation):
        return False


def issuer_catalog_reconciles(observed: Any, catalog: Any, csv_text: Any) -> bool:
    """Independently match every published issuer to the saved market census.

    Histogram equality alone cannot detect a substituted stock. This check
    compares the exact six-digit code, Korean name, market and source date;
    it returns only a boolean and does not certify the KRX feed as official.
    """
    if (not isinstance(observed, dict) or not isinstance(catalog, dict)
            or type(csv_text) is not str
            or len(csv_text.encode("utf-8")) > MAX_CSV_BYTES):
        return False
    try:
        count = observed["listed_total"]
        rows = catalog["rows"]
        if (catalog.get("schema") != "v22-current-listed-catalog-0.1"
                or catalog.get("date") != observed.get("asof")
                or catalog.get("scope")
                != "currently_listed_KOSPI_KOSDAQ_ordinary_shares_only"
                or type(count) is not int or count <= 0
                or catalog.get("listed_total") != count
                or type(rows) is not list or len(rows) != count):
            return False
        census = {}
        for item in rows:
            if type(item) is not dict:
                return False
            code, name, market = (item.get("code"), item.get("name"),
                                  item.get("market"))
            if (type(code) is not str
                    or not re.fullmatch(r"[0-9A-Z]{6}", code)
                    or type(name) is not str or not name or len(name) > 120
                    or market not in ("KOSPI", "KOSDAQ") or code in census):
                return False
            census[code] = (name, market)
        reader = csv.DictReader(StringIO(csv_text.lstrip("\ufeff"), newline=""),
                                strict=True)
        if not _csv_columns_valid(reader.fieldnames):
            return False
        seen = set()
        for row in reader:
            if not _money_dates_valid(row) or None in row or any(value is None for value in row.values()):
                return False
            code = row["종목코드"]
            if (code in seen or code not in census
                    or (row["종목명"], row["시장"]) != census[code]
                    or row["가격자료기준일"] != observed["asof"]):
                return False
            seen.add(code)
        return len(seen) == len(census)
    except (ValueError, KeyError, TypeError, AttributeError, csv.Error):
        return False


def _dart_receipt_counts(progress: Any) -> tuple[int, int] | None:
    """Validate anonymous receipt checkpoint arithmetic, never source authenticity.

    The source is only a public aggregate of privately archived filing metadata.
    Even 120/120 months says nothing about adjusted prices, PIT or delisted names.
    """
    if not isinstance(progress, dict) or progress.get("schema") != (
            "v3-public-dart-historical-receipt-progress-v1"):
        return None
    completed = progress.get("filing_months_checkpointed")
    remaining = progress.get("filing_months_remaining")
    total = progress.get("filing_months_total")
    ratio = progress.get("filing_months_checkpointed_ratio")
    pages = progress.get("private_receipt_pages_checkpointed")
    receipts = progress.get("private_filing_receipts_checkpointed")
    if not (all(_is_count(x) for x in (completed, remaining, total,
                                       pages, receipts))
            and total == 120 and completed <= total
            and remaining == total - completed
            and type(ratio) in (int, float)
            and 0 <= ratio <= 1
            and abs(ratio - completed / total) <= 0.000001
            and (completed == 0 or 0 < pages <= receipts)
            and progress.get("filing_category_scope") == ["B", "C", "E", "I"]):
        return None

    def month_at(offset: int) -> str:
        # First month 2016-10; the archive covers 120 contiguous months.
        m = 9 + offset
        return f"{2016 + m // 12:04d}-{m % 12 + 1:02d}"

    if (progress.get("last_checkpointed_filing_month") != (
            month_at(completed - 1) if completed else None)
            or progress.get("current_collection_filing_month") != (
                month_at(completed) if completed < total else None)):
        return None
    if (progress.get("private_checkpoint_stable_during_read") is not True
            or progress.get("private_tail_digest_and_schema_verified") is not True
            or not _is_count(progress.get("provider_api_calls"))
            or progress.get("provider_api_calls") != 0
            or progress.get("public_issuer_receipts_or_source_raw_published") is not False
            or any(progress.get(k) is not False for k in (
                "corporate_actions_or_effective_dates_certified",
                "historical_adjusted_prices_certified",
                "historical_issuer_universe_pit_certified",
                "full_historical_archive_independently_audited",
                "v3_trade_scores_promoted"))):
        return None
    return completed, remaining


def assess_v30b(observed: Any, scorecard: Any, history: Any,
                 *, proof: Any = None,
                 observed_csv_text: Any = None,
                 catalog: Any = None,
                 dart_receipt_progress: Any = None,
                 fcf_preview: Any = None,
                 fcf_cashflow_gap: Any = None,
                 operational_r1d: Any = None,
                 operational_comparison: Any = None,
                 collection_closeout: Any = None) -> dict:
    """Measure validated coverage and fail closed on independent certification.

    The optional proof argument is intentionally ignored: unverified assertions
    can NEVER enable an independently verified V3.0b score.
    """
    _ = proof
    o = observed if isinstance(observed, dict) else {}
    s = scorecard if isinstance(scorecard, dict) else {}
    h = history if isinstance(history, dict) else {}
    issues: list[str] = []
    dart_counts = (_dart_receipt_counts(dart_receipt_progress)
                   if dart_receipt_progress is not None else None)
    if dart_receipt_progress is not None and dart_counts is None:
        issues.append("invalid_dart_historical_receipt_checkpoint")
    _check(all(isinstance(x, dict) for x in (observed, scorecard, history)),
           issues, "missing_or_invalid_public_summary")
    total = o.get("listed_total")
    _check(_is_count(total) and total > 0 and total == s.get("listed_total"),
           issues, "listed_universe_mismatch")
    safe_total = total if _is_count(total) and total > 0 else 0
    asof = o.get("asof")
    _check(_valid_iso_day(asof) and asof == s.get("asof"),
           issues, "public_snapshot_asof_mismatch")

    # V3.0b approved model: five scored areas, industry informational only.
    _check(o.get("area_budgets") == AREA_WEIGHTS and s.get("weights") == AREA_WEIGHTS
           and sum(AREA_WEIGHTS.values()) == 100
           and s.get("industry_excluded_from_score_budget") is True
           and s.get("sector_label_is_information_only") is True
           and s.get("volume20_replaces_unavailable_investor_IAS20") is True,
           issues, "five_area_model_mismatch")
    _check(s.get("score_state") == EXPECTED_SCORE_STATE
           and s.get("missing_data_never_zero_filled") is True
           and o.get("missing_weight_is_not_zero") is True
           and o.get("unacquired_weight_is_not_a_zero_score") is True
           and o.get("not_an_investment_ranking") is True,
           issues, "observed_only_semantics_mismatch")

    dist = _histogram(o.get("available_weight_distribution"), 100,
                      safe_total, issues, "invalid_total_weight_distribution")
    areas = o.get("area_available_weight_distribution")
    complete = o.get("complete_area_issuer_counts")
    partial = o.get("partial_area_issuer_counts")
    missing = o.get("unacquired_area_issuer_counts")
    observed_counts = o.get("observed_issuer_counts")
    score_counts = s.get("provisional_numeric_issuer_counts")
    _check(all(isinstance(v, dict) and set(v) == set(AREA_WEIGHTS)
               for v in (areas, complete, partial, missing,
                         observed_counts, score_counts)),
           issues, "invalid_area_observation_schema")

    validated_area_counts: dict[str, int] = {}
    if isinstance(areas, dict):
        for area, maximum in AREA_WEIGHTS.items():
            bins = _histogram(areas.get(area), maximum, safe_total, issues,
                              "invalid_area_histogram")
            if bins is None:
                continue
            fully_observed = bins.get(maximum, 0)
            partly_observed = sum(count for weight, count in bins.items()
                                  if 0 < weight < maximum)
            never_observed = bins.get(0, 0)
            if not all(isinstance(x, dict) for x in
                       (complete, partial, missing, observed_counts, score_counts)):
                continue
            _check(fully_observed == complete.get(area)
                   and partly_observed == partial.get(area)
                   and never_observed == missing.get(area)
                   and fully_observed + partly_observed == observed_counts.get(area)
                   and _secondary_scorecard_counts_bounded_by_matched_fcf(
                       o, score_counts),
                   issues, "area_count_or_source_mismatch")
            validated_area_counts[area] = fully_observed
    if dist is not None:
        fully_observed = dist.get(100, 0)
        _check(fully_observed == o.get("provisional_complete_100point_observation_count"),
               issues, "observed_100point_overlap_mismatch")
        _check(dist.get(0, 0) == s.get("no_numeric_factor_issuer_count"),
               issues, "unobserved_issuer_count_mismatch")
        _check(safe_total - dist.get(0, 0) == o.get("observed_any_factor_issuers")
               and o.get("observed_any_factor_issuers") ==
               s.get("at_least_one_numeric_factor_count"),
               issues, "any_factor_issuer_count_mismatch")
        market = o.get("available_weight_distribution_by_market")
        if not isinstance(market, dict) or not market:
            issues.append("invalid_market_coverage_distribution")
        else:
            combined: Counter[int] = Counter()
            for subhist in market.values():
                # A market may contain fewer issuers; validate its own bins.
                if not isinstance(subhist, dict):
                    issues.append("invalid_market_coverage_distribution")
                    continue
                market_size = sum(v for v in subhist.values() if _is_count(v))
                part = _histogram(subhist, 100, market_size, issues,
                                  "invalid_market_coverage_distribution")
                if part is not None:
                    combined.update(part)
            _check(dict(combined) == {k: v for k, v in dist.items() if v != 0}
                   or dict(combined) == dist,
                   issues, "market_total_coverage_mismatch")

    csv_reconciled = (issuer_csv_reconciles(o, s, observed_csv_text)
                      if observed_csv_text is not None else None)
    if csv_reconciled is False:
        issues.append("public_issuer_csv_aggregate_mismatch")

    catalog_reconciled = (issuer_catalog_reconciles(o, catalog, observed_csv_text)
                          if catalog is not None and observed_csv_text is not None
                          else None)
    if catalog_reconciled is False:
        issues.append("public_issuer_catalog_membership_mismatch")

    fcf_source_reconciled = None
    fcf_issuer_reconciled = None
    if fcf_preview is not None or fcf_cashflow_gap is not None:
        fcf_issuer_reconciled = issuer_fcf_preview_reconciles(
            o, observed_csv_text, fcf_preview)
        try:
            from v3_v30b_fcf_source_audit import (
                audit_fcf_sources, FCFReconciliationError)
            audit_fcf_sources(o, fcf_cashflow_gap, fcf_preview)
            fcf_source_reconciled = True
        except (FCFReconciliationError, KeyError, TypeError, ValueError):
            fcf_source_reconciled = False
        if not fcf_source_reconciled:
            issues.append("public_fcf_receipt_source_aggregate_mismatch")
        if not fcf_issuer_reconciled:
            issues.append("public_fcf_issuer_subscore_source_mismatch")

    r1d_status = None
    if operational_r1d is not None or operational_comparison is not None:
        r1d_status = r1d_public_reconciles(operational_r1d, operational_comparison,
                                            catalog=catalog)
        if r1d_status is None:
            issues.append("r1d_operational_publication_mismatch")
    # A valid previous-day R1d source is useful, not a malformed publication.
    # A delayed score refresh or changed listing count cannot certify today's
    # coverage, but must not block independent data-collection CI either.
    r1d_current = (r1d_status is not None and _valid_iso_day(asof) and
                   r1d_status["asof"] == asof and
                   r1d_status["listed_total"] == safe_total)

    # The old backfill's 490/490 extraction window is *not* adjusted-price or
    # delisted-universe verification, and must never be presented as such.
    cohorts = h.get("five_session_cohorts_completed")
    target = h.get("five_session_cohorts_target")
    bridges = h.get("cross_cohort_bridges_completed")
    required_bridges = h.get("cross_cohort_bridges_required_for_completed_source")
    window_complete = (
        _is_count(cohorts) and _is_count(target) and target > 0
        and cohorts == target and _is_count(bridges)
        and _is_count(required_bridges) and bridges == required_bridges
        and h.get("source_history_coverage_ratio") == 1
    )
    _check(window_complete, issues, "historical_source_window_incomplete")
    _check(o.get("certified_100point_count") == 0
           and s.get("full_six_pillar_certified_count") == 0,
           issues, "unsupported_public_certification_claim")

    from v3_data_collection_closeout import valid as valid_collection_closeout
    collection_closed = valid_collection_closeout(collection_closeout, asof) if _valid_iso_day(asof) else False

    snapshot_valid = not issues
    full = dist.get(100, 0) if snapshot_valid and dist is not None else None
    counts = validated_area_counts if snapshot_valid else None
    missing_count = safe_total - full if snapshot_valid and full is not None else None
    gates = {
        "public_summary_internal_consistency": snapshot_valid,
        "published_issuer_csv_coherence": snapshot_valid and csv_reconciled is True,
        "published_issuer_catalog_membership": (
            snapshot_valid and catalog_reconciled is True),
        "published_fcf_issuer_subscore_source": (
            snapshot_valid and fcf_issuer_reconciled is True
            and fcf_source_reconciled is True),
        # Coverage is reported for both models. Unavailable evidence may stay
        # missing when the published operational snapshot reconciles.
        "five_area_observation_all_listed": snapshot_valid and full == safe_total,
        "r1d_operational_publication_reconciled": (
            snapshot_valid and r1d_status is not None),
        "r1d_observation_all_listed": (
            snapshot_valid and r1d_current and
            r1d_status["available_100_count"] == safe_total),
        "fixed_window_krx_extraction": snapshot_valid and window_complete,
        "dart_receipt_checkpoint_coherence": snapshot_valid and dart_counts is not None,
        "dart_120month_receipt_collection_complete": (
            snapshot_valid and dart_counts is not None and dart_counts[1] == 0),
        # No existing public aggregate JSON can independently establish these.
        "independent_adjusted_price_and_corporate_actions": False,
        "historical_delisted_pit_universe": False,
        "authenticated_point_in_time_source_chain": False,
        "investment_grade_scoring": False,
        # Historical downside validation requires a certified delisted universe.
        "validated_loss_first_stop_target_mfe_mae": False,
    }
    blockers = set(issues)
    if snapshot_valid and r1d_status is not None and not r1d_current:
        blockers.add("r1d_operational_snapshot_lag")
    if dart_counts is None:
        blockers.add("dart_historical_receipt_checkpoint_unavailable")
    elif dart_counts[1]:
        blockers.add("dart_historical_receipts_incomplete")
    blockers.update({
        "independent_adjusted_price_and_corporate_actions_unverified",
        "historical_delisted_pit_universe_unverified",
        "authenticated_source_chain_unverified",
        "investment_grade_scoring_not_authorized",
        "loss_first_stop_target_mfe_mae_unverified",
    })
    return {
        "schema": "v3-v30b-five-area-readiness-audit-0.1",
        "asof": asof if snapshot_valid else None,
        "public_summary_valid": snapshot_valid,
        "public_issuer_csv_reconciled": csv_reconciled,
        "public_issuer_catalog_reconciled": catalog_reconciled,
        "public_fcf_issuer_subscores_reconciled": fcf_issuer_reconciled,
        "public_fcf_receipt_source_reconciled": fcf_source_reconciled,
        "listed_total": safe_total if snapshot_valid else None,
        "observed_all_five_areas_100weight_count": full,
        "five_area_weight_contract_is_legacy_not_r1d": True,
        "r1d_operational_publication_reconciled": r1d_status is not None,
        "r1d_same_market_day_and_roster": r1d_current,
        "all_listed_full_coverage_required": False,
        "initial_data_collection_complete": collection_closed,
        "data_collection_closeout_asof": collection_closeout.get("asof") if collection_closed else None,
        "missing_data_excluded_from_collection_completion": True,
        "daily_data_refresh_continues": True,
        "r1d_source_asof": r1d_status["asof"] if r1d_status else None,
        "r1d_100weight_observed_count": (
            r1d_status["available_100_count"] if r1d_status else None),
        "r1d_95weight_observed_count": (
            r1d_status["available_95_count"] if r1d_status else None),
        "r1d_90weight_observed_count": (
            r1d_status["available_90_count"] if r1d_status else None),
        "r1d_ranked_count": r1d_status["ranked_count"] if r1d_status else None,
        "missing_all_five_area_observation_count": missing_count,
        "complete_area_issuer_counts": counts,
        "area_completion_gaps": (
            {k: safe_total - v for k, v in counts.items()} if counts else None),
        "historical_fixed_window_extracted": snapshot_valid and window_complete,
        "dart_historical_receipt_checkpoint_valid": (
            dart_counts is not None if dart_receipt_progress is not None else None),
        "dart_historical_receipts_completed_months": (
            dart_counts[0] if snapshot_valid and dart_counts else None),
        "dart_historical_receipts_remaining_months": (
            dart_counts[1] if snapshot_valid and dart_counts else None),
        "dart_receipt_collection_is_pit_or_adjusted_certified": False,
        "historical_window_is_pit_or_adjusted_certified": False,
        "forward_1_2_3_6_12month_returns_certified": False,
        "forward_performance_required_for_release": False,
        "krx_regular_session_reference_comparison_required_for_release": False,
        "loss_first_risk_backtest_certified": False,
        "industry_in_100point_score": False,
        "missing_factor_as_zero": False,
        "gates": gates,
        "blocker_codes": sorted(blockers),
        "v30b_release_ready": False,
        "confirmed_scoring_authorized": False,
        "investment_grade_certified_count": 0,
        "certified_score": None,
        "certified_rank": None,
        "external_provider_calls": 0,
        "read_only": True,
    }


def _read_public_json(path: Path) -> dict:
    try:
        if path.stat().st_size > MAX_INPUT_BYTES:
            raise V30bInputError("public_summary_too_large")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise V30bInputError("invalid_public_summary")
        return data
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise V30bInputError("public_summary_unreadable") from None


def _read_public_csv(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_CSV_BYTES:
            raise V30bInputError("public_issuer_csv_too_large")
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        raise V30bInputError("public_issuer_csv_unreadable") from None


def _read_operational_json(path: Path) -> dict:
    try:
        if path.stat().st_size > MAX_OPERATIONAL_BYTES:
            raise V30bInputError("r1d_operational_source_too_large")
        return _read_public_json(path) if path.stat().st_size <= MAX_INPUT_BYTES else json.loads(
            path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise V30bInputError("r1d_operational_source_unreadable") from None


def fixed_market_roster_reconciled(scope, archive):
    """Verify the frozen raw roster claim against the archived official daily comparison."""
    saved = scope.get("fixed_snapshot_evidence", {}).get("historical_raw_market_roster", {})
    market = archive.get("totals", {}).get("market", {})
    rows = market.get("rows")
    sessions = archive.get("official_sessions_compared")
    return (
        archive.get("schema") == "v3-historical-close-archive-audit-v1"
        and archive.get("from") == saved.get("from") == "2025-11-13"
        and archive.get("through") == saved.get("through") == "2026-11-13"
        and archive.get("run_url") == saved.get("audit_run")
        and type(sessions) is int and sessions > 0
        and sessions == archive.get("market_sessions_expected") == saved.get("official_sessions_compared")
        and archive.get("official_sessions_missing") == []
        and type(rows) is int and rows > 0 and rows == saved.get("security_session_rows_reconciled")
        and all(market.get(field) == rows for field in ("exact_close", "exact_listed_shares", "same_trade_status"))
        and all(market.get(field) == 0 for field in (
            "both_rows_missing", "close_mismatch", "identity_mismatch", "mismatch_listed_shares",
            "official_row_missing", "public_close_unavailable", "public_row_missing",
            "public_shares_unavailable", "trade_status_mismatch", "trade_status_unavailable"))
        and saved.get("identity_mismatches") == saved.get("official_or_public_missing_rows") == 0
    )


def fixed_operating_membership_reconciled(evidence, reference):
    """Compare the independent daily-market selection with the frozen operating ledger."""
    counts = reference.get("scope_counts", {})
    all_rows = counts.get("all_observed_securities", {})
    operating = counts.get("reproduced_operating_scope", {})
    if not evidence or not operating or not all_rows:
        return False
    hashes = evidence.get("source_sha256", {})
    return (
        evidence.get("date") == reference.get("signal_session") == "2025-11-13"
        and set(hashes) == {"KOSPI", "KOSDAQ"}
        and all(isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes.values())
        and evidence.get("operating_roster_reconciled") is True
        and evidence.get("official_market_rows") == all_rows["listed"]
        and evidence.get("raw_later_delisted_present") == all_rows["later_delisted"]
        and evidence.get("matching_later_delisted_in_scope") == operating["later_delisted"]
        and evidence.get("matching_identities") == evidence.get("official_selected")
        == evidence.get("frozen_selected") == operating["listed"]
        and all(evidence.get(k) == 0 for k in ("official_only", "frozen_only", "different_market_or_name"))
    )


def fixed_exchange_ratios_reconciled(review, ledger):
    """Match each reviewed predecessor, successor and ratio to its ledger entry."""
    if not isinstance(review, dict) or not isinstance(review.get("rows"), list):
        return False
    try:
        def key(row):
            ratio = Decimal(row["shares_per_old_share"])
            if not ratio.is_finite() or ratio <= 0:
                raise ValueError("invalid exchange ratio")
            return row["code"], row["successor_code"], ratio

        rows = review["rows"]
        recorded = [key(row) for row in rows]
        expected = [key(row) for row in ledger if row["treatment"] == "stock_exchange"]
        return (len(recorded) == 11 == len({code for code, _, _ in recorded})
                and Counter(recorded) == Counter(expected)
                and all(str(row.get("notice_url", "")).startswith("https://kind.krx.co.kr/external/")
                        for row in rows))
    except (InvalidOperation, ValueError, TypeError, KeyError):
        return False


def fixed_np_consolidation_reconciled(review, share_actions, price_replay):
    """Check the proportionate share path against the independently disclosed terms."""
    try:
        code, successor = review["predecessor_code"], review["successor_code"]
        listing = review["listing_on"]
        actions = [row for row in share_actions if row["code"] == successor and row["listing_on"] == listing]
        deliveries = [row for row in price_replay if row["code"] == code and row["method"] == "stock_delivery_mark"]
        if len(actions) != 1 or not deliveries:
            return False
        action = actions[0]
        new = int(action["new_units"])
        old = int(action["old_units"])
        units = Decimal(review["preconsolidation_shares_per_old_share"]) * new / old
        rounded = Decimal(review["disclosed_rounded_units_per_old_share"])
        return (new == review["consolidation_new_units"] and old == review["consolidation_old_units"]
                and units == Decimal(review["proportional_units_per_old_share"])
                and units.quantize(Decimal("0.0000001")) == rounded
                and all(row["observed_code"] == successor
                        and row["observation_on"] >= listing
                        and Decimal(row["units_per_entry_share"]) == units for row in deliveries))
    except (InvalidOperation, ValueError, TypeError, KeyError, ZeroDivisionError):
        return False


def fixed_primary_statements_reconciled(receipts, totals):
    """Reconcile the receipt and account counts; this checks coverage accounting only."""
    statuses = totals.get("statuses")
    fields = totals.get("primary_statement_fields")
    if not isinstance(statuses, dict) or not isinstance(fields, dict):
        return False
    allowed = {"matched", "different_value", "no_matching_primary_row",
               "stored_value_missing", "ambiguous_or_unusable"}
    if (set(statuses) != {"compared", "original_document_unresolved", "historical_and_saved_receipt_differ"}
            or set(fields) != {"assets", "liabilities", "equity", "revenue", "operating_income"}
            or any(type(n) is not int or n < 0 for n in statuses.values())):
        return False
    issuers = totals.get("issuers")
    return (
        totals.get("anchor") == receipts.get("anchor") == "2025-11-13"
        and type(issuers) is int and issuers > 0
        and issuers == receipts.get("issuers_checked") == sum(statuses.values())
        and receipts.get("original_receipt_outcomes", {}).get("prior_document_zip_verified")
        == statuses["compared"] + statuses["historical_and_saved_receipt_differ"]
        and all(isinstance(row, dict) and row.keys() <= allowed
                and all(type(n) is int and n >= 0 for n in row.values())
                and sum(row.values()) == statuses["compared"] for row in fields.values())
    )


def main(argv: list[str] | None = None) -> dict:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--observed", type=Path,
                   default=ROOT / "docs/v3-current-observed-all-listed-summary.json")
    p.add_argument("--scorecard", type=Path,
                   default=ROOT / "docs/v3-all-listed-scorecard-summary.json")
    p.add_argument("--history", type=Path,
                   default=ROOT / "docs/v3-krx-derived-backfill-progress.json")
    p.add_argument("--dart-receipts", type=Path,
                   default=ROOT / "docs/v3-dart-historical-receipt-progress.json")
    p.add_argument("--observed-csv", type=Path,
                   default=ROOT / "docs/v3-current-observed-all-listed.csv")
    p.add_argument("--catalog", type=Path,
                   default=ROOT / "docs/v22-market-catalog.json")
    p.add_argument("--fcf-preview", type=Path,
                   default=ROOT / "docs/v3-dart-fcf-research-preview.json")
    p.add_argument("--fcf-gap", type=Path,
                   default=ROOT / "docs/v3-dart-cashflow-gap-summary.json")
    p.add_argument("--r1d-report", type=Path,
                   default=ROOT / "docs/v3-operational-research-scores.json")
    p.add_argument("--r1d-comparison", type=Path,
                   default=ROOT / "docs/v3-operational-research-comparison.json")
    p.add_argument("--collection-closeout", type=Path,
                   default=ROOT / "docs/v3-data-collection-closeout.json")
    p.add_argument("--development-scope", type=Path,
                   default=ROOT / "ops/v30b-development-scope.json")
    p.add_argument("--assert-blocked", action="store_true",
                   help="also fail if release/scoring unexpectedly becomes authorized")
    a = p.parse_args(argv)
    observed=_read_public_json(a.observed)
    report = assess_v30b(observed,
                          _read_public_json(a.scorecard),
                          _read_public_json(a.history),
                          observed_csv_text=_read_public_csv(a.observed_csv),
                          catalog=_read_public_json(a.catalog),
                          dart_receipt_progress=_read_public_json(a.dart_receipts),
                          fcf_preview=_read_public_json(a.fcf_preview),
                          fcf_cashflow_gap=_read_public_json(a.fcf_gap),
                          operational_r1d=_read_operational_json(a.r1d_report),
                          operational_comparison=_read_public_json(a.r1d_comparison),
                          collection_closeout=(_read_public_json(a.collection_closeout)
                              if a.collection_closeout.is_file() else None))
    # The public index is not an independent original-receipt proof.
    # Reproduce the comparative-only points from the saved, verified annual
    # anchors before accepting a public summary that claims those points.
    if observed.get("reviewed_comparative_fcf_rows"):
        from v3_current_observed_scorecard import cashflow_source,load_reviewed_fcf_source
        try:
            root=a.observed.parent
            read=lambda name:json.loads((root/name).read_text(encoding="utf8"))
            market=read("data.json")
            catalog=_read_public_json(a.catalog)
            history=read("v3-dart-bulk-history.json")
            saved=read("v3-dart-cashflow-reference.json")
            annual=read("v3-dart-book-reference.json")
            replay=cashflow_source(market,catalog,history,saved,_read_public_json(a.fcf_preview))
            reviewed_ok=(replay is not None and load_reviewed_fcf_source(
                root,market,catalog,history,saved,replay[0],annual)
                ==observed["reviewed_comparative_fcf_rows"])
        except (OSError,ValueError,KeyError,TypeError):
            reviewed_ok=False
        report["gates"]["reviewed_comparative_fcf_saved_source_reconciled"]=reviewed_ok
        if not reviewed_ok:
            report["public_summary_valid"]=False
            report["gates"]["published_fcf_issuer_subscore_source"]=False
            report["public_fcf_issuer_subscores_reconciled"]=False
            report["blocker_codes"]=sorted(set(report["blocker_codes"])|
                                            {"reviewed_comparative_fcf_saved_source_mismatch"})
    if a.development_scope.is_file():
        scope = _read_public_json(a.development_scope)
        if scope.get("schema") == "v30b-development-scope-v1":
            roster_archive = a.development_scope.with_name("v3-historical-close-archive-audit-20251113.json")
            raw_roster_ok = fixed_market_roster_reconciled(
                scope, _read_public_json(roster_archive) if roster_archive.is_file() else {})
            report["gates"]["fixed_historical_raw_market_roster_reconciled"] = raw_roster_ok
            if not raw_roster_ok:
                report["blocker_codes"] = sorted(set(report["blocker_codes"]) | {"fixed_raw_market_roster_unreconciled"})
            membership = scope.get("fixed_snapshot_evidence", {}).get("historical_raw_market_roster", {}).get(
                "official_daily_operating_membership", {})
            operating_path = a.development_scope.with_name("v3-performance-operating-scope-20251113.json")
            operating = _read_public_json(operating_path) if operating_path.is_file() else {}
            membership_ok = raw_roster_ok and fixed_operating_membership_reconciled(membership, operating)
            report["gates"]["fixed_historical_operating_membership_reconciled"] = membership_ok
            if membership and not membership_ok:
                report["blocker_codes"] = sorted(set(report["blocker_codes"]) | {"fixed_operating_membership_unreconciled"})
            followup = scope.get("fixed_snapshot_evidence", {}).get("expanded_verification_followup", {})
            review = followup.get("kind_exchange_ratio_review")
            if review is not None:
                ledger = a.development_scope.with_name("v3-performance-delisting-settlement-20251113.csv")
                exchange_ok = False
                if ledger.is_file():
                    with ledger.open(encoding="utf-8-sig", newline="") as stream:
                        exchange_ok = fixed_exchange_ratios_reconciled(review, csv.DictReader(stream))
                report["gates"]["fixed_exchange_ratios_reconciled"] = exchange_ok
                if not exchange_ok:
                    report["blocker_codes"] = sorted(set(report["blocker_codes"]) | {"fixed_exchange_ratios_unreconciled"})
            consolidation = followup.get("np_post_merger_consolidation")
            if consolidation is not None:
                actions_path = a.development_scope.with_name("v3-performance-share-adjustments-20251113.csv")
                replay_path = a.development_scope.with_name("v3-performance-price-replay-20251113.csv")
                consolidation_ok = False
                if actions_path.is_file() and replay_path.is_file():
                    with actions_path.open(encoding="utf-8-sig", newline="") as actions, \
                            replay_path.open(encoding="utf-8-sig", newline="") as replay:
                        consolidation_ok = fixed_np_consolidation_reconciled(
                            consolidation, csv.DictReader(actions), csv.DictReader(replay))
                report["gates"]["fixed_np_proportional_consolidation_reconciled"] = consolidation_ok
                if not consolidation_ok:
                    report["blocker_codes"] = sorted(set(report["blocker_codes"]) | {"fixed_np_consolidation_unreconciled"})
            totals_path = a.development_scope.with_name("v30b-fixed-pit-primary-statement-totals.json")
            totals = _read_public_json(totals_path) if totals_path.is_file() else {}
            reconciled = fixed_primary_statements_reconciled(followup.get("completed_original_receipt_cohort", {}), totals)
            report["gates"]["fixed_primary_statement_coverage_reconciled"] = reconciled
            if reconciled:
                report["fixed_primary_statement_comparison"] = totals
            elif "primary_statement_totals" in followup:
                report["blocker_codes"] = sorted(set(report["blocker_codes"]) | {"fixed_primary_statement_counts_unreconciled"})
            report["fixed_development_snapshot"] = {
                "asof": scope.get("development_cutoff_kst"),
                "recorded_evidence": scope.get("fixed_snapshot_evidence", {}),
                "remaining_verification": scope.get("remaining_fixed_snapshot_verification", []),
            }
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    if not report["public_summary_valid"]:
        raise SystemExit(2)
    if a.assert_blocked and (report["v30b_release_ready"]
                             or report["confirmed_scoring_authorized"]
                             or report["certified_score"] is not None):
        raise SystemExit(3)
    return report


if __name__ == "__main__":
    main()
