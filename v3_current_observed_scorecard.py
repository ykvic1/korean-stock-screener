"""Same-close all-listed provisional scorecard, never blocked by older DART.

Only independent current-close price evidence is always replayed:
volume/OBV+MA-cross <=10/20 without a 260-session receipt, or <=16/20
when a valid cross-history receipt exists; technical <=25/25, momentum <=8/15.
Where an exact-date 121-session source receipt is present, provisional-only
post-spike volume4 and momentum7 observations may supplement the unscaled
100-point research report. These source-derived 11 candidates are NOT an
officially adjusted or investment-grade certified score.
When independently verified current-close DART filing evidence EXISTS, its
derived financial <=8/15 and simple valuation <=10/15 are also displayed.
Independently saved, receipt-matched FY2023-25 DART CF/CAPEX can contribute an
additional financial <=4 and valuation <=5 when all same-day source joins pass.
Stale, conflicting or uncertified filings NEVER become new-day points. Industry
is informational ONLY and absent from all five scoring-area CSV columns; no
100-point rescaling or official investment certification.
"""
from __future__ import annotations
import argparse
import csv
from datetime import date
from copy import deepcopy
from decimal import Decimal
from io import StringIO
import json
import math
from pathlib import Path

from v3_volume_participation import build as volume_build
from v3_actual_money_contract import OUTPUT as MONEY_OUTPUT
from v3_current_price_replay import build as price_build
from v3_all_listed_scorecard import _momentum, _contribution
from v3_weekly_rotation import technical_points
from v3_pattern_composite_score import TECHNICAL_WEIGHTS, _weekly_trend, rsi_points
from v3_regular_close_contract import admitted_rows as regular_close_rows
from v3_dart_bulk_history import _stable_digest, research_parts, BulkHistoryError
from v3_real_six_pillar_coverage_audit import (
    _canonical_hash, coverage as independently_replayed_coverage,
    CoverageAuditError,
)
from v3_dart_cashflow_factor_preview import score_preview, FCFPreviewError
from v3_dart_cashflow_enrichment import (
    CashflowError, fingerprint, retained_current_market_cashflow,
)
from v3_unscored_path_coverage import summarize as summarize_path_coverage
from v3_path_provisional_factors import MOMENTUM_MAX, preview as path_preview
from v3_public_saved_close_momentum import OUTPUT as CLOSE_MOMENTUM_OUTPUT, observations as close_momentum_observations
from v3_issuer_factor_ledger import build as build_issuer_factor_ledger
from v3_stop_loss_severity import preview as stop_risk_preview
from v3_personal_score_adjustments import build as build_personal_scores, to_csv as personal_csv
from v3_eps_valuation import build as build_eps_valuation
from v3_dart_2025_owner_profit_probe import (
    verify as verify_2025_owner_profit_source, ProfitProbeError,
)
from v3_dart_parent_equity_recovery import (
    overlay as overlay_reported_parent_equity, ParentEquityRecoveryError,
)

from v3_dart_original_revenue_recovery import (
    OUTPUT as ORIGINAL_REVENUE_OUTPUT, REVIEWED as REVIEWED_REVENUE_OUTPUT,
    overlay as overlay_original_revenue,
)

from v3_dart_operating_income_comparative import (
    OUTPUT as COMPARATIVE_MARGIN_OUTPUT, REVIEWED as REVIEWED_MARGIN_OUTPUT,
    margin_observations,
)

SCHEMA="v3-current-day-all-listed-observed-plus-dart-fcf-0.3"
POINT_BUDGET={"volume":20,"technical":25,"financial":20,
              "valuation":20,"momentum":15}


def rounded_observed_total(values):
    """Sum published factor decimals, not binary float intermediate ties.

    Python runtimes must produce the same published 4-decimal provisional
    total from identical independently observed factor values. This does not
    add any missing factor or certify the result as an investment score.
    """
    return float(round(sum((Decimal(str(value)) for value in values
                            if value is not None), Decimal(0)), 4))

# Exact same-date fiscal research components; informational audit only.
# Sector is outside the five-area score and official PBR is not inferred.
FISCAL_COMPONENT_WEIGHTS={
    "revenue_cagr_3y_pct":4,
    "operating_margin_3y_pct":4,
    "liabilities_to_assets_pct":4,
    "operating_roa_3y_pct":4,
    "pbr":5,
    "earnings_yield_pct":5,
    "sales_to_market_cap":5,
}

class LivePartialScorecardError(ValueError):
    """Never include raw provider data in failures."""


def finance_source(catalog,history,parts,annual,audit,*,weekly=None,
                   owner_profit_source=None,owner_profit_priority=None,
                   parent_equity_source=None,parent_equity_cash=None,
                   original_revenue_source=None,reviewed_revenue_source=None,
                   comparative_margin_source=None,reviewed_margin_source=None):
    """Use ONLY the already-public audited DART files from this market close.

    A lagged seven-day technical rotation must not hide independently current
    DART annual evidence. In that case recreate the complete coverage audit
    in memory with old weekly observations EXCLUDED, then independently replay
    fiscal score components. Nothing is written or certified by this fallback.
    The default path remains strict unless the actual weekly source is given.
    """
    today=catalog["date"]
    docs=(history,parts,annual,audit)
    if any(type(x) is not dict for x in docs):
        return None
    days=(history.get("asof"),parts.get("asof"),annual.get("asof"))
    if any(day!=today for day in days):
        return None
    if (audit.get("investment_grade_scores_confirmed") is not False or
        audit.get("six_pillar_official_complete_100pt_issuer_count")!=0 or
        audit.get("official_pbr_verified_count")!=0):
        raise LivePartialScorecardError("forged_dart_source_or_certification")
    if audit.get("market_asof")!=today:
        if type(weekly) is not dict:
            return None
        try:
            lag=(date.fromisoformat(today)-date.fromisoformat(
                audit["market_asof"])).days
            if not 0<lag<=9:
                return None
            # Audit the new financial source directly. Never relabel the
            # previous combined report or score its old technical records.
            audit=independently_replayed_coverage(
                catalog,history,parts,weekly,allow_lagged_weekly=True)
        except (CoverageAuditError,KeyError,TypeError,ValueError):
            return None
        if audit.get("market_asof")!=today:
            return None
    if (history.get("historical_PIT_source_certified") is not False or
        history.get("raw_source_rows_published") is not False or
        parts.get("historical_PIT_certified") is not False or
        parts.get("all_scores_provisional_unverified") is not True or
        parts.get("fully_verified_six_pillar_count")!=0 or
        annual.get("official_exchange_pbr_verified") is not False or
        annual.get("historical_point_in_time_verified") is not False or
        audit.get("six_pillar_official_complete_100pt_issuer_count")!=0 or
        audit.get("investment_grade_scores_confirmed") is not False or
        audit.get("official_pbr_verified_count")!=0):
        raise LivePartialScorecardError("forged_dart_source_or_certification")
    hashrefs=audit.get("source_sha256_canonical") or {}
    if (hashrefs.get("market_catalog")!=_canonical_hash(catalog) or
        hashrefs.get("dart_four_year_archive")!=_canonical_hash(history) or
        hashrefs.get("dart_partial_score")!=_canonical_hash(parts)):
        return None   # collector changed before coverage report was re-audited
    try:
        expected=research_parts(history,catalog,annual)
    except (BulkHistoryError,ValueError,TypeError,KeyError):
        return None
    if expected!=parts:
        # An older saved four-year research report is still usable only if
        # it exactly replays one of its prior source component contracts.
        # New 4+4 financial balance factors remain UNAVAILABLE until their
        # own derived report and source hash are actually published.
        try:
            prior_sales=research_parts(history,catalog,annual,
                                       include_balance_factors=False)
            prior_legacy=research_parts(history,catalog,annual,
                                        include_balance_factors=False,
                                        include_sales_to_cap=False)
        except (BulkHistoryError,ValueError,TypeError,KeyError):
            return None
        if parts!=prior_sales and parts!=prior_legacy:
            return None   # no exact source-contract replay: fail closed
    rows={r["code"]:r for r in parts["rows"]}
    if len(rows)!=len(parts["rows"]):
        raise LivePartialScorecardError("duplicate_dart_financial_issuer")
    area=audit.get("six_pillar_numeric_provisional_issuer_counts") or {}
    actual_fin=sum(x.get("financial_available_max",0)>0 for x in rows.values())
    actual_val=sum(x.get("valuation_available_max",0)>0 for x in rows.values())
    if (area.get("financial")!=actual_fin or
        area.get("valuation")!=actual_val or
        audit.get("listed_total")!=catalog["listed_total"]):
        return None
    supplemented=deepcopy(annual) if parent_equity_source is not None else annual
    equity_changed=set()
    if parent_equity_source is not None:
        if parts!=expected or type(parent_equity_cash) is not dict:
            raise LivePartialScorecardError('not_full_source_contract_for_parent_equity')
        try:
            supplemented=overlay_reported_parent_equity(
                annual,catalog,parent_equity_source,parent_equity_cash)
        except (ParentEquityRecoveryError,KeyError,TypeError,ValueError):
            raise LivePartialScorecardError('untrusted_official_parent_equity_supplement') from None
        missing_pbr={row['code'] for row in annual['observations']
                     if row['pbr_simple_annual_reference'] is None}
        equity_changed={row['code'] for row in supplemented['observations']
                        if row['code'] in missing_pbr
                        and row['pbr_simple_annual_reference'] is not None}
    profit_changed=set()
    if owner_profit_source is not None:
        # This is an independent SAME-company, SAME-year/scope/receipt
        # check against official accounts or independently anchored original
        # filing facts. Neither zero nor a
        # missing reported owner-profit account may be synthesized.
        if parts!=expected or type(owner_profit_priority) is not dict:
            raise LivePartialScorecardError(
                "not_full_source_contract_for_owner_profit_supplement")
        try:
            verify_2025_owner_profit_source(
                owner_profit_source,catalog,annual,owner_profit_priority)
        except (ProfitProbeError,ValueError,KeyError,TypeError):
            raise LivePartialScorecardError(
                "untrusted_official_owner_profit_supplement") from None
        audited = deepcopy(supplemented)
        book_rows={r["code"]:r for r in audited["records"]}
        for code,record in owner_profit_source["records"].items():
            if record["status"]!="observed_owner_profit":
                continue
            if code not in rows:
                # Supplemented values are only consumed for a previously
                # authenticated fiscal row; never create code-only rankings.
                continue
            existing=book_rows[code]["annual"]
            if (existing["values"].get("owners_profit") is not None
                or existing.get("year")!=2025
                or existing.get("fs_div")!=record["fs_div"]
                or existing.get("receipt_id")!=record["annual_receipt_id"]):
                raise LivePartialScorecardError(
                    "duplicate_or_unmatched_profit_valuation_source")
            existing["values"]["owners_profit"]=record["owners_profit_krw"]
            profit_changed.add(code)
        supplemented=audited
    replay_history=history
    revenue_changed=set()
    if parts==expected and (original_revenue_source is not None or reviewed_revenue_source is not None):
        try:
            replay_history,revenue_changed=overlay_original_revenue(
                catalog,history,original_revenue_source,reviewed=reviewed_revenue_source)
        except (KeyError,TypeError,ValueError,AttributeError):
            raise LivePartialScorecardError('untrusted_official_original_revenue_evidence') from None
    margin_fallbacks=None
    if (parts==expected and replay_history['fiscal_years'][-3:]==[2023,2024,2025]
            and (comparative_margin_source is not None or reviewed_margin_source is not None)):
        try:
            margin_fallbacks,_=margin_observations(
                catalog,replay_history,comparative_margin_source,reviewed=reviewed_margin_source)
        except (KeyError,TypeError,ValueError,AttributeError):
            raise LivePartialScorecardError('untrusted_operating_margin_evidence') from None
    if profit_changed or equity_changed or revenue_changed or margin_fallbacks:
            # Reuse the existing market-wide percentile engine so new
            # profit peers and old peers are normalized consistently.
            # The new book lives in memory only and has a separately
            # audited official 2025 supplemental receipt provenance.
            replayed=research_parts(replay_history,catalog,supplemented,
                                    include_independent_earnings=owner_profit_source is not None,
                                    operating_margin_fallbacks=margin_fallbacks)
            refreshed={r["code"]:r for r in replayed["rows"]}
            if len(refreshed)!=len(replayed["rows"]):
                raise LivePartialScorecardError(
                    "duplicate_profit_replayed_issuer")
            for code in profit_changed:
                updated=refreshed.get(code)
                income=((updated or {}).get("unverified_components") or {}).get(
                    "earnings_yield_pct",{})
                if not isinstance(income,dict) or income.get(
                        "max_points")!=5 or income.get(
                        "candidate_points") is None:
                    raise LivePartialScorecardError(
                        "profit_source_did_not_replay_into_earnings_yield")
            for code in equity_changed:
                pbr=((refreshed.get(code) or {}).get('unverified_components') or {}).get('pbr',{})
                if not isinstance(pbr,dict) or pbr.get('max_points')!=5 or pbr.get('candidate_points') is None:
                    raise LivePartialScorecardError('parent_equity_did_not_replay_into_pbr')
            for code,row in refreshed.items():
                row["owner_profit_2025_source_replayed"]=code in profit_changed
                row["parent_equity_2025_source_replayed"]=code in equity_changed
            return refreshed
    return rows


def cashflow_source(market,catalog,history,cash,stored_preview):
    """Recompute only true same-company, same-scope, same-receipt DART FCF.

    A saved preview from before later legitimate major-account additions may
    be stale; only its SOURCE fingerprints may differ. A changed row with the
    exact same source fingerprints is an invalid claim, never accepted.
    """
    if type(cash) is not dict or type(stored_preview) is not dict:
        return None
    day=catalog["date"]
    if (stored_preview.get("asof")!=day or history.get("asof")!=day):
        return None
    if (cash.get("historical_PIT_certified") is not False or
        cash.get("raw_dart_rows_published") is not False or
        cash.get("official_six_pillar_100pt_certified") is not False or
        cash.get("three_year_fcf_financial15_certified") is not False or
        cash.get("current_year_fcf_valuation15_certified") is not False or
        cash.get("cashflow_accounting_consolidated_with_major_source") is not False or
        stored_preview.get("hist_PIT_verified") is not False or
        stored_preview.get("six_pillar_confirmed_100pt") is not None or
        stored_preview.get("raw_source_rows_stored") is not False or
        stored_preview.get("source_same_filing_scope_receipt_checked") is not True or
        stored_preview.get("buy_recommendations_authorized") is not False or
        stored_preview.get("joined_to_main_v3_ranking") is not False or
        stored_preview.get("four_year_financial15_complete") is not False or
        stored_preview.get("valuation15_complete") is not False):
        raise LivePartialScorecardError("untrusted_fcf_source_claim")
    try:
        # A dated annual CF snapshot can be reused at the next close ONLY
        # through receipt-by-receipt reconciliation against the current major
        # archive. This also rejects future/expired/tampered snapshots.
        # A verified annual revision invalidates only its exact issuer/year.
        # Reuse the collector's strict reconciliation rather than dropping
        # every unrelated company's FCF when one receipt has changed.
        reconciled=retained_current_market_cashflow(market,catalog,history,cash)
        expected=score_preview(market,catalog,history,reconciled,minimum_peers=30)
    except (CashflowError,FCFPreviewError,ValueError,KeyError,TypeError):
        return None
    if (stored_preview.get("market_catalog_sha256")==fingerprint(catalog) and
        stored_preview.get("cashflow_snapshot_sha256")==fingerprint(reconciled) and
        stored_preview.get("major_history_sha256")==fingerprint(history) and
        stored_preview!=expected):
        raise LivePartialScorecardError("matched_fcf_preview_rows_changed_without_source")
    rows={r["code"]:r for r in expected["rows"]}
    if len(rows)!=len(expected["rows"]):
        raise LivePartialScorecardError("duplicate_fcf_source_issuer")
    return rows,expected


def reviewed_fcf_source(catalog,history,cash,direct,reviewed,short_periods):
    """Current-only FY2025 comparative FCF/assets, not original FY2023 facts.

    Use the existing reviewed statement and original FY2024/25 anchors.
    Never replace a direct three-year observation or modify its score.
    """
    from v3_dart_reviewed_fcf_comparative import SCHEMA as REVIEWED_SCHEMA, verified_ratio
    from v3_dart_bulk_history import _midrank
    day=catalog["date"]
    if (history.get("asof")!=day or cash.get("asof")!=day or
            reviewed is None or direct is None):
        return {}
    if reviewed.get("schema")!=REVIEWED_SCHEMA or not isinstance(reviewed.get("records"),dict):
        raise LivePartialScorecardError("invalid_reviewed_fcf_comparative_registry")
    members={row["code"]:row["market"] for row in catalog["rows"]}
    ratios={code:row["raw_observed_financial_fcf_assets_3y_pct"]
            for code,row in direct.items()
            if code in members and row.get("raw_observed_financial_fcf_assets_3y_pct") is not None}
    recovered={}
    cutoff=date.fromisoformat(day)
    for code,entry in reviewed["records"].items():
        if code not in members or code in ratios or code in short_periods:
            continue
        ratio=verified_ratio(entry,history["records"].get(code,{}),
                             cash["records"].get(code,{}),cutoff)
        if ratio is not None:
            recovered[code]=ratio
    ratios.update(recovered)
    peers={m:sorted(v for c,v in ratios.items() if members[c]==m)
           for m in ("KOSPI","KOSDAQ")}
    return {c:{"code":c,"market":members[c],"asof":day,
               "points":round(4*_midrank(v,peers[members[c]],1),6),
               "available":4,"reviewed_comparative":True}
            for c,v in recovered.items() if len(peers[members[c]])>=30}


def load_reviewed_fcf_source(root,market,catalog,history,saved_cash,direct,annual):
    """Rebuild the public comparative-only supplement from its original inputs."""
    from v3_dart_reviewed_fcf_comparative import OUTPUT as REVIEWED_FCF_OUTPUT
    from v3_operational_research_score import reviewed_short_periods
    path=Path(root)/REVIEWED_FCF_OUTPUT
    if direct is None or not path.is_file():
        return {}
    return reviewed_fcf_source(
        catalog,history,retained_current_market_cashflow(market,catalog,history,saved_cash),
        direct,json.loads(path.read_text(encoding="utf8")),
        reviewed_short_periods(history,annual,catalog["date"]))


def missing_close_technical(parts, receipt):
    """Supplement only missing equivalents from an admitted KRX close receipt."""
    weekly=receipt.get("weekly") or {}
    candidates={
        "daily_rsi":rsi_points(receipt.get("daily_rsi"),TECHNICAL_WEIGHTS["daily_rsi"]),
        "weekly_rsi":rsi_points(weekly.get("rsi"),TECHNICAL_WEIGHTS["weekly_rsi"]),
        "weekly_ma120":_weekly_trend(weekly),
    }
    return {key:value for key,value in candidates.items()
            if parts[key] is None and value is not None}


def generate(market,catalog,volume,price,financial=None,cashflow=None,
             path_coverage_receipt=None,money_source=None,regular_close_source=None,
             reviewed_fcf=None,close_momentum_source=None):
    """Compute all current listed tickers; verify EVERY reused source row."""
    true_volume=volume_build(market,catalog,money_source=money_source)
    true_price=price_build(market,catalog)
    if volume!=true_volume or price!=true_price:
        raise LivePartialScorecardError("not_exact_same_day_source_replay")
    asof=catalog["date"]
    if asof!=market["date"] or volume["asof"]!=asof or price["asof"]!=asof:
        raise LivePartialScorecardError("different_market_date")
    observed={r["code"]:r for r in market["stocks"]}
    official_closes=regular_close_rows(regular_close_source,catalog)
    close_technical_counts=dict.fromkeys(("daily_rsi","weekly_rsi","weekly_ma120"),0)
    short_history_rsi_count=0
    official_momentum=close_momentum_observations(close_momentum_source,market,catalog)
    official_momentum_count=0
    # A DART-derived candidate that no longer belongs to the same-day
    # listed universe must fail closed, not disappear during catalog iteration.
    # Checked before any per-issuer score or availability is published.
    listed_codes={r["code"] for r in catalog["rows"]}
    if (len(listed_codes)!=len(catalog["rows"]) or
        len(listed_codes)!=catalog["listed_total"]):
        raise LivePartialScorecardError("duplicate_or_incomplete_listed_census")
    for source_name,source_rows in (("fiscal",financial),("fcf",cashflow),
                                    ("reviewed_fcf",reviewed_fcf)):
        if source_rows is not None and (
                type(source_rows) is not dict or
                not set(source_rows).issubset(listed_codes)):
            raise LivePartialScorecardError(
                "unlisted_"+source_name+"_research_issuer")
    if market.get("v3_unscored_path_source") is not None:
        # Reconcile all issuer receipts AND an independently committed daily
        # audit tied to the exact original snapshot hash. Similar aggregate
        # counts never authenticate a different market-file revision.
        expected_path=summarize_path_coverage(market)
        if (type(path_coverage_receipt) is not dict or
            path_coverage_receipt!=expected_path):
            raise LivePartialScorecardError("missing_or_stale_dated_path_audit")
    elif (path_coverage_receipt is not None or
          any(s.get("v3_unscored_path_observations") is not None
              for s in market["stocks"])):
        raise LivePartialScorecardError("orphan_path_observation_or_audit")
    output=[]
    counts={"volume":0,"technical":0,"momentum":0,
            "financial":0,"valuation":0}
    fcf_counts={"financial4":0,"valuation5":0}
    reviewed_fcf_count=0
    owner_profit_replay_issuers=0
    full100_from_owner_profit=0
    # Only publish seven per-component counts if every available DART fiscal
    # row has the complete source-component contract. Older contracts must
    # show audit unavailable, not seven misleading zeros.
    fiscal_components_ready=(financial is not None and bool(financial) and
        all(type(r.get("unverified_components")) is dict and
            set(FISCAL_COMPONENT_WEIGHTS)<=set(r["unverified_components"])
            for r in financial.values()))
    fiscal_component_counts={key:0 for key in FISCAL_COMPONENT_WEIGHTS}
    independent_financial_counts=dict.fromkeys(("revenue_cagr_3y_pct","liabilities_to_assets_pct","operating_roa_3y_pct"),0)
    path_added={"volume4":0,"momentum7":0}
    path_observed=0
    stop_risk_counts={"bonus_research_only":0,"penalty_research_only":0,
                      "neutral_research_only":0,"unavailable":0}
    nonblank=0
    five_area_overlap=0
    available_weight_distribution={}
    available_weight_by_market={}
    five_area_overlap_by_market={}
    # Count genuinely observed weight by area, not earned points.
    # An observed 0-point result still has source evidence; unobserved
    # weights remain unavailable and are never treated as zero points.
    area_available_weight_distribution={area:{} for area in POINT_BUDGET}
    unacquired_area_issuers={area:0 for area in POINT_BUDGET}
    partial_area_issuers={area:0 for area in POINT_BUDGET}
    complete_area_issuers={area:0 for area in POINT_BUDGET}
    unacquired_weight_issuer_slots={area:0 for area in POINT_BUDGET}
    for listed in sorted(catalog["rows"],key=lambda r:r["code"]):
        code=listed["code"]
        v=volume["records"].get(code)
        p=price["rows"].get(code)
        values={area:None for area in POINT_BUDGET}
        coverage={area:0 for area in POINT_BUDGET}
        if v is not None:
            values["volume"],coverage["volume"]=_contribution(
                v["observed_points"],v["observed_available_max"],20)
        if p is not None:
            if (p["market"]!=listed["market"] or p["asof"]!=asof or
                p["official_investment_score_certified"] is not False):
                raise LivePartialScorecardError("invalid_market_price_replay_identity")
            t=p["technical_research_reference"]
            if t is not None:
                if code not in observed:
                    raise LivePartialScorecardError("unpriced_technical_candidate")
                points,available,_=technical_points(observed[code],asof)
                if (not available or points is None or
                    t.get("technical_observed_maximum")!=available):
                    raise LivePartialScorecardError("inconsistent_replayed_technical")
                if code in official_closes:
                    recovered=missing_close_technical(t["technical_parts"],official_closes[code])
                    points+=sum(recovered.values())
                    available+=sum(TECHNICAL_WEIGHTS[key] for key in recovered)
                    for key in recovered:
                        close_technical_counts[key]+=1
                values["technical"],coverage["technical"]=_contribution(
                    points,available,25)
            mom=p["momentum_research_reference"]
            if mom is not None:
                wrapper={"momentum_research_reference":mom,
                         "momentum_available_weight":mom["momentum_observed_maximum"],
                         "momentum_research_points":mom["momentum_research_candidate"]}
                values["momentum"],coverage["momentum"]=_momentum(
                    wrapper,asof,listed["market"])
                if coverage["momentum"]==0:
                    raise LivePartialScorecardError("invalid_replayed_momentum")
        # A short primary history does not invalidate an independently
        # admitted, same-date regular-close RSI. Do not extend to zero
        # listing volume, unknown activity, other exclusions, or other factors.
        if (code not in observed and p is None and coverage["technical"]==0
                and listed.get("price_history_status")=="insufficient_history"
                and listed.get("listing_zero_volume_reference") is False
                and code in official_closes):
            rsi=rsi_points(official_closes[code].get("daily_rsi"),
                           TECHNICAL_WEIGHTS["daily_rsi"])
            if rsi is not None:
                values["technical"],coverage["technical"]=_contribution(
                    rsi,TECHNICAL_WEIGHTS["daily_rsi"],25)
                short_history_rsi_count+=1
                close_technical_counts["daily_rsi"]+=1
        income_replayed=False
        if financial is not None and code in financial:
            fiscal=financial[code]
            income_replayed=fiscal.get("owner_profit_2025_source_replayed") is True
            if (fiscal.get("code")!=code or
                fiscal.get("market")!=listed["market"] or
                fiscal.get("asof")!=asof or
                fiscal.get("confirmed_v3_score") is not None or
                fiscal.get("scoring_certified") is not False):
                raise LivePartialScorecardError("fiscal_price_join_identity_invalid")
            for group in ("financial","valuation"):
                points=fiscal.get(group+"_candidate_points")
                available=fiscal.get(group+"_available_max")
                values[group],coverage[group]=_contribution(
                    points,available,POINT_BUDGET[group])
            if fiscal_components_ready:
                for component,weight in FISCAL_COMPONENT_WEIGHTS.items():
                    evidence=fiscal["unverified_components"][component]
                    if type(evidence) is not dict or type(
                            evidence.get("max_points")) is not int or (
                            evidence["max_points"] not in (0,weight)):
                        raise LivePartialScorecardError(
                            "invalid_dart_subfactor_observation_contract")
                    if evidence["max_points"]==weight:
                        earned=evidence.get("candidate_points")
                        if (type(earned) not in (int,float) or
                            not math.isfinite(earned) or
                            not 0<=earned<=weight):
                            raise LivePartialScorecardError(
                                "untrusted_dart_subfactor_observation")
                        fiscal_component_counts[component]+=1
                        if component in independent_financial_counts and evidence.get("source_basis") in (
                                "four_annual_revenue_values_independent_of_profit",
                                "same_receipt_unambiguous_assets_liabilities_equity_identity"):
                            independent_financial_counts[component]+=1
        fcf_earned={"financial4":None,"valuation5":None}
        if cashflow is not None and code in cashflow:
            entry=cashflow[code]
            if (entry.get("code")!=code or entry.get("market")!=listed["market"] or
                entry.get("asof")!=asof or
                entry.get("strict_receipt_scope_matched") is not True or
                entry.get("historical_PIT_certified") is not False or
                entry.get("scoring_certified") is not False):
                raise LivePartialScorecardError("fcf_join_issuer_or_claim_mismatch")
            for group,field,maximum,key in (
                ("financial","financial_fcf_assets",4,"financial4"),
                ("valuation","valuation_fcf_yield",5,"valuation5")):
                extra=entry.get(field+"_candidate_points")
                weight=entry.get(field+"_available_max")
                if (type(weight) is not int or weight not in (0,maximum)
                    or (weight==0 and extra is not None)
                    or (weight==maximum and
                        (type(extra) not in (float,int) or
                         not 0<=extra<=maximum))):
                    raise LivePartialScorecardError("invented_or_invalid_fcf_component")
                if weight:
                    base,base_weight=values[group],coverage[group]
                    if base_weight+weight>POINT_BUDGET[group]:
                        raise LivePartialScorecardError("fcf_double_count_or_weight_overflow")
                    values[group],coverage[group]=_contribution(
                        (base or 0)+extra,base_weight+weight,POINT_BUDGET[group])
                    fcf_earned[key]=extra
                    fcf_counts[key]+=1
        if reviewed_fcf is not None and code in reviewed_fcf:
            entry=reviewed_fcf[code]
            if (cashflow is None or entry.get("code")!=code or
                    entry.get("market")!=listed["market"] or entry.get("asof")!=asof or
                    entry.get("reviewed_comparative") is not True or
                    type(entry.get("available")) is not int or entry["available"]!=4 or
                    type(entry.get("points")) not in (int,float) or
                    not 0<=entry["points"]<=4 or fcf_earned["financial4"] is not None):
                raise LivePartialScorecardError("invalid_or_duplicate_reviewed_fcf")
            extra=entry["points"]
            base,base_weight=values["financial"],coverage["financial"]
            if base_weight+4>POINT_BUDGET["financial"]:
                raise LivePartialScorecardError("reviewed_fcf_weight_overflow")
            values["financial"],coverage["financial"]=_contribution(
                (base or 0)+extra,base_weight+4,POINT_BUDGET["financial"])
            fcf_earned["financial4"]=extra
            fcf_counts["financial4"]+=1
            reviewed_fcf_count+=1
        # Post-spike absorption and 20/60/120-session persistence are only
        # research-grade observations from the actual dated daily scan.
        # Add them *only* when their existing pillar's other evidence is
        # present. Official/certified scores remain unavailable throughout.
        path_research=None
        source_stock=observed.get(code)
        if source_stock is not None:
            path_research=path_preview(source_stock,asof=asof)
        if path_research is not None:
            path_observed+=1
            path_research=dict(path_research)
            add_vol=(coverage["volume"] in (10,16))
            add_mom=(coverage["momentum"]==8)
            if add_vol:
                values["volume"]=round(
                    values["volume"]+path_research[
                        "research_volume_post_spike_absorption_points"],6)
                coverage["volume"]+=4
                path_added["volume4"]+=1
            if add_mom:
                values["momentum"]=round(
                    values["momentum"]+path_research[
                        "research_momentum_additional_points"],6)
                coverage["momentum"]=15
                path_added["momentum7"]+=1
            path_research["research_volume_weight_applied"]=add_vol
            path_research["research_momentum_weight_applied"]=add_mom
        if source_stock is not None and coverage['momentum']==8 and code in official_momentum:
            values['momentum']=round(values['momentum']+official_momentum[code],6)
            coverage['momentum']+=MOMENTUM_MAX
            path_added['momentum7']+=1
            official_momentum_count+=1
        stop_risk=stop_risk_preview(source_stock or {},asof=asof)
        risk_group=("neutral_research_only" if stop_risk["status"] == "reference_only"
                    else "unavailable")
        stop_risk_counts[risk_group]+=1
        for area in counts:
            if coverage[area]>0:
                counts[area]+=1
        for area,budget in POINT_BUDGET.items():
            weight=coverage[area]
            dist=area_available_weight_distribution[area]
            dist[str(weight)]=dist.get(str(weight),0)+1
            unacquired_area_issuers[area]+=int(weight==0)
            partial_area_issuers[area]+=int(0<weight<budget)
            complete_area_issuers[area]+=int(weight==budget)
            unacquired_weight_issuer_slots[area]+=budget-weight
        available=sum(coverage.values())
        earned=sum(v for v in values.values() if v is not None)
        if not 0<=earned<=available<=sum(POINT_BUDGET.values()):
            raise LivePartialScorecardError("invented_current_day_score")
        if available:
            nonblank+=1
        if income_replayed:
            owner_profit_replay_issuers+=1
            full100_from_owner_profit+=int(available==100)
        stock_market=listed["market"]
        market_weights=available_weight_by_market.setdefault(stock_market,{})
        market_weights[str(available)]=market_weights.get(str(available),0)+1
        if all(coverage[area]>0 for area in POINT_BUDGET):
            five_area_overlap+=1
            five_area_overlap_by_market[stock_market]=five_area_overlap_by_market.get(stock_market,0)+1
        available_weight_distribution[str(available)]=available_weight_distribution.get(str(available),0)+1
        output.append({
            "code":code,"name":listed["name"],"market":listed["market"],
            **({"volume_money_source_asof":v["sustained_participation_source"].get(
                    "earliest_asof",v["sustained_participation_source"]["daily_asof"]),
                "volume_money_daily_asof":v["sustained_participation_source"]["daily_asof"],
                "volume_money_weekly_asof":v["sustained_participation_source"]["weekly_session_end"]}
               if v is not None and v.get("sustained_participation_source") else {}),
            "asof":asof,"earned":rounded_observed_total(values.values())
                                  if available else None,
            "available":available,"unavailable":100-available,
            "factors":values,"factor_available":coverage,
            "fcf_subpoints":fcf_earned,
            "path_provisional_research":path_research,
            "stop_loss_severity_research":stop_risk,
            "official_score":None,"certified":False,
        })
    if (len(output)!=catalog["listed_total"]
        or counts["volume"]!=volume["observed_volume_candidate_issuers"]
        or counts["technical"]!=price["technical_research_issuer_count"]+short_history_rsi_count
        or counts["momentum"]!=price["momentum_research_issuer_count"]):
        raise LivePartialScorecardError("source_counts_do_not_reconcile")
    observed_area_max={area:max(r["factor_available"][area] for r in output)
                       for area in POINT_BUDGET}
    missing_area_weight={area:POINT_BUDGET[area]-observed_area_max[area]
                         for area in POINT_BUDGET}
    source_component_counts={
        k:(v if fiscal_components_ready else None)
        for k,v in fiscal_component_counts.items()
    }
    source_component_counts.update({
        "financial_fcf_assets_3y":(
            fcf_counts["financial4"] if cashflow is not None else None),
        "valuation_fcf_yield_latest":(
            fcf_counts["valuation5"] if cashflow is not None else None),
    })
    summary={
        "schema":SCHEMA,"asof":asof,"listed_total":len(output),
        "observed_any_factor_issuers":nonblank,
        "five_area_observed_overlap_issuers":five_area_overlap,
        "available_weight_distribution":available_weight_distribution,
        "available_weight_distribution_by_market":available_weight_by_market,
        "five_area_observed_overlap_by_market":five_area_overlap_by_market,
        "observed_issuer_counts":dict(counts),
        "area_budgets":dict(POINT_BUDGET),
        "area_available_weight_distribution":area_available_weight_distribution,
        "unacquired_area_issuer_counts":unacquired_area_issuers,
        "partial_area_issuer_counts":partial_area_issuers,
        "complete_area_issuer_counts":complete_area_issuers,
        # Sum of missing source-weight slots over ALL issuers. This is not
        # a loss rate, a return forecast, a zero earned-score, or the number
        # of firms missing a certified investment grade.
        "unacquired_weight_issuer_slots":unacquired_weight_issuer_slots,
        "total_unacquired_weight_issuer_slots":sum(
            unacquired_weight_issuer_slots.values()),
        "unacquired_weight_is_not_a_zero_score":True,
        "factor_observed_weight_ceiling":observed_area_max,
        "factor_unobserved_weight_gap":missing_area_weight,
        "total_unobserved_weight_gap":sum(missing_area_weight.values()),
        "highest_currently_observable_weight":sum(observed_area_max.values()),
        "max_single_issuer_available_weight":max(r["available"] for r in output),
        "fcf_observed_issuer_counts":fcf_counts,
        "reviewed_comparative_fcf_replayed_issuers":reviewed_fcf_count,
        "independent_financial_replayed_issuer_counts":independent_financial_counts,
        "reviewed_comparative_fcf_rows":reviewed_fcf or {},
        "owner_profit_2025_official_receipt_replayed_issuers":owner_profit_replay_issuers,
        "observed_100weight_issuers_with_2025_owner_profit_supplement":full100_from_owner_profit,
        "owner_profit_supplement_investment_grade_certified":False,
        # Source-observed issuer counts, NOT earned score points. Null means
        # the source component schema/current-date join is unavailable.
        "financial_valuation_component_observation_status":{
            "fiscal":("same_day_replayed_component_receipts"
                      if fiscal_components_ready else
                      "unavailable_or_legacy_fiscal_component_contract"),
            "cashflow":("same_day_receipt_matched_fcf"
                        if cashflow is not None else
                        "unavailable_or_not_same_source_day"),
        },
        "financial_valuation_component_observed_issuers":source_component_counts,
        "financial_valuation_component_unobserved_issuers":{
            key:(len(output)-count if count is not None else None)
            for key,count in source_component_counts.items()},
        "subfactor_missing_is_not_a_zero_score":True,
        "fcf_reference_join_status":(
            "same_fiscal_year_scope_receipt_replayed" if cashflow is not None
            else "unavailable_or_not_same_source_day"),
        "fiscal_reference_join_status":(
            "same_day_saved_receipts_replayed" if financial is not None
            else "not_ready_or_unverified_annual_source"),
        "official_investor_flows_inferred":False,
        "same_day_financial_and_sector_qualification":False,
        "missing_weight_is_not_zero":True,
        "not_an_investment_ranking":True,
        "certified_100point_count":0,
        "provisional_complete_100point_observation_count":sum(
            r["available"]==100 for r in output),
        "path_observed_121session_issuers":path_observed,
        "path_independent_saved_audit_sha256":(
            path_coverage_receipt["daily_source_sha256"]
            if path_coverage_receipt is not None else None),
        "path_research_subweight_applied_issuer_counts":dict(path_added),
        "regular_close_technical_replayed_issuer_counts":close_technical_counts,
        "regular_close_short_history_rsi_issuers":short_history_rsi_count,
        **({"regular_close_momentum_replayed_issuers":official_momentum_count}
           if official_momentum_count else {}),
        "additional_path_investment_grade_points_authorized":0,
        "stop_loss_severity_research_counts":stop_risk_counts,
        "stop_risk_adjustment_is_not_part_of_100point_total":True,
        "stop_risk_historical_probability_unverified":True,
        "independent_krx_adjusted_path_certification":False,
        "provider_requests":0,
        "source_sha256":{
            "market":_stable_digest(market),"catalog":_stable_digest(catalog),
            "volume":_stable_digest(volume),"price":_stable_digest(price),
        },
    }
    return output,summary


def to_csv(rows,summary):
    sink=StringIO(newline="")
    out=csv.writer(sink,lineterminator="\n")
    out.writerow(["종목코드","종목명","시장","가격자료기준일",
        "거래량_OBV_잠정점수","거래량_OBV_산출배점",
        "기술_잠정점수","기술_산출배점",
        "재무_잠정점수","밸류에이션_잠정점수",
        "모멘텀_잠정점수","모멘텀_산출배점",
        "관측잠정합계_100점중","산출가능배점_100점중",
        "미확보배점_100점중","정식투자점수","투자등급",
        "재무_산출배점","가치_산출배점",
        "FCF자산3년_잠정점수","FCF수익률_잠정점수",
        "손절거리_참고_퍼센트","손절심각도_연구가감점_총점미반영",
        "손절심각도_연구상태","거래대금_일봉자료기준일","거래대금_주봉자료기준일"])
    for row in rows:
        v=row["factors"]
        a=row["factor_available"]
        out.writerow([
            row["code"],row["name"],row["market"],row["asof"],
            "" if v["volume"] is None else v["volume"],a["volume"] or "",
            "" if v["technical"] is None else v["technical"],a["technical"] or "",
            "" if v["financial"] is None else v["financial"],
            "" if v["valuation"] is None else v["valuation"],
            "" if v["momentum"] is None else v["momentum"],a["momentum"] or "",
            "" if row["earned"] is None else row["earned"],
            row["available"] or "",row["unavailable"],"","미검증 연구용",
            a["financial"] or "",a["valuation"] or "",
            "" if row["fcf_subpoints"]["financial4"] is None
                else row["fcf_subpoints"]["financial4"],
            "" if row["fcf_subpoints"]["valuation5"] is None
                else row["fcf_subpoints"]["valuation5"],
            "" if row["stop_loss_severity_research"]["stop_distance_pct"] is None
                else row["stop_loss_severity_research"]["stop_distance_pct"],
            "" if row["stop_loss_severity_research"]["research_adjustment_points_not_applied"] is None
                else row["stop_loss_severity_research"]["research_adjustment_points_not_applied"],
            row["stop_loss_severity_research"]["status"],
            row.get("volume_money_daily_asof",row.get("volume_money_source_asof","")),
            row.get("volume_money_weekly_asof","")
        ])
    return "\ufeff"+sink.getvalue()


def independent_financial_supplement(catalog,history,annual,financial,*,revenue_sources=()):
    """Fill only absent public components with independently observed evidence.

    Revenue CAGR requires four positive same-scope annual revenue observations
    but does not require operating profit. A missing balance-sheet denominator
    may be reconstructed only by the existing exact, unambiguous A=L+E rule.
    Previously observed components and their scores are never overwritten.
    """
    from v3_revenue_growth_evidence import derive
    from v3_operational_research_score import reviewed_short_periods
    from v3_dart_bulk_history import _balance_financial_metrics,_valid_receipt,_day,_midrank
    from v3_dart_cashflow_factor_preview import _receipt_balance_assets
    day=catalog["date"]
    if (financial is None or history.get("asof")!=day or
            (annual or {}).get("asof")!=day or not financial or
            not all(set(FISCAL_COMPONENT_WEIGHTS)<=set(r.get("unverified_components",{}))
                    for r in financial.values())):
        return financial
    members={r["code"]:r["market"] for r in catalog["rows"]}
    short=reviewed_short_periods(history,annual,day)
    fiscal_years=history["fiscal_years"]
    def missing(code,metric):
        return financial.get(code,{}).get("unverified_components",{}).get(metric,{}).get("candidate_points") is None
    revenue,_=derive(history,catalog,*revenue_sources,
                     short_period_codes=short,public_components=True)
    additions={}
    for code,component in revenue.items():
        if missing(code,"revenue_cagr_3y_pct"):
            additions.setdefault(code,{})["revenue_cagr_3y_pct"]={
                **component,"source_basis":"four_annual_revenue_values_independent_of_profit"}
    balance_metrics=("liabilities_to_assets_pct","operating_roa_3y_pct")
    recovered={metric:{} for metric in balance_metrics}
    cutoff=_day(day)
    for code,record in history["records"].items():
        if code not in members or code in short or not any(missing(code,k) for k in balance_metrics):
            continue
        old=_balance_financial_metrics(record,fiscal_years,day)
        updated=deepcopy(record)
        changed=False
        for year in fiscal_years:
            for scope,stmt in updated["years"].get(str(year),{}).items():
                if scope not in ("CFS","OFS") or not _valid_receipt(stmt.get("receipt_id"),year,cutoff):
                    continue
                assets,derived=_receipt_balance_assets(stmt)
                if derived:
                    stmt["values"]["assets"]=assets
                    changed=True
        if not changed:
            continue
        new=_balance_financial_metrics(updated,fiscal_years,day)
        for i,metric in enumerate(balance_metrics):
            if old[i] is None and new[i] is not None and missing(code,metric):
                recovered[metric][code]=new[i]
    for metric,values in recovered.items():
        if not values:
            continue
        direction=-1 if metric=="liabilities_to_assets_pct" else 1
        peers={m:[] for m in ("KOSPI","KOSDAQ")}
        for code,row in financial.items():
            if code in short or code not in members:
                continue
            value=row["unverified_components"][metric].get("observed_value")
            if type(value) in (float,int) and math.isfinite(value):
                peers[members[code]].append(value)
        for code,value in values.items():
            peers[members[code]].append(value)
        for pool in peers.values():
            pool.sort()
        for code,value in values.items():
            pool=peers[members[code]]
            if len(pool)>=30:
                additions.setdefault(code,{})[metric]={
                    "observed_value":value,"candidate_points":round(4*_midrank(value,pool,direction),6),
                    "max_points":4,"peer_count":len(pool),
                    "source_basis":"same_receipt_unambiguous_assets_liabilities_equity_identity"}
    result=dict(financial)
    for code,components in additions.items():
        row=deepcopy(financial[code]) if code in financial else {
            "code":code,"market":members[code],"asof":day,"source_fiscal_years":fiscal_years,
            "unverified_components":{k:{"observed_value":None,"candidate_points":None,
                                         "max_points":0,"peer_count":0}
                                     for k in FISCAL_COMPONENT_WEIGHTS},
            "financial_candidate_points":None,"financial_available_max":0,
            "valuation_candidate_points":None,"valuation_available_max":0,
            "combined_provisional_points":0,"combined_available_max":0,
            "confirmed_v3_score":None,"scoring_certified":False}
        points=row["unverified_components"]
        for metric,entry in components.items():
            if points[metric]["max_points"]!=0 or points[metric]["candidate_points"] is not None:
                raise LivePartialScorecardError("independent_financial_double_count")
            points[metric]=entry
        financial_keys=("revenue_cagr_3y_pct","operating_margin_3y_pct",
                        "liabilities_to_assets_pct","operating_roa_3y_pct")
        row["financial_available_max"]=sum(points[k]["max_points"] for k in financial_keys)
        row["financial_candidate_points"]=round(sum(points[k]["candidate_points"] or 0 for k in financial_keys),6)
        row["combined_available_max"]=row["financial_available_max"]+row["valuation_available_max"]
        row["combined_provisional_points"]=round(row["financial_candidate_points"]+(row["valuation_candidate_points"] or 0),6)
        if row["financial_available_max"]>16 or row["combined_available_max"]>31:
            raise LivePartialScorecardError("independent_financial_budget_overflow")
        result[code]=row
    return result


def load_financial_source(root, catalog, *, history=None, parts=None, weekly=None):
    """Replay the same saved fiscal and supplemental receipts for both CSV publishers."""
    root=Path(root)
    def read(name):
        return json.loads((root/name).read_text(encoding="utf8"))
    annual=None
    try:
        audit=read("v3-real-source-six-area-coverage.json")
        annual=read("v3-dart-book-reference.json")
        profit_source=None
        profit_priority=None
        profit_file=root/"v3-dart-owner-profit-supplement.json"
        if profit_file.is_file():
            candidate=read(profit_file.name)
            observed_day=candidate.get("market_asof")
            if isinstance(observed_day,str) and observed_day>catalog["date"]:
                raise LivePartialScorecardError("future_owner_profit_evidence")
            if observed_day==catalog["date"]:
                profit_source=candidate
                profit_priority=read("v3-near-100-evidence-priority.json")
        parent_equity_source=None
        parent_equity_cash=None
        parent_file=root/'v3-dart-parent-equity-supplement.json'
        if parent_file.is_file():
            candidate=read(parent_file.name)
            if not isinstance(candidate.get('observed_on'),str) or candidate['observed_on']>catalog['date']:
                raise LivePartialScorecardError('future_parent_equity_supplement')
            parent_equity_source=candidate
            parent_equity_cash=read('v3-dart-cashflow-reference.json')
        history=history if history is not None else read("v3-dart-bulk-history.json")
        financial=finance_source(
            catalog,history,
            (parts if parts is not None else read("v3-dart-bulk-provisional.json")),
            annual,audit,
            weekly=((weekly if weekly is not None else read("v3-weekly-rotation.json"))
                    if audit.get("market_asof")!=catalog["date"] else None),
            owner_profit_source=profit_source,
            owner_profit_priority=profit_priority,
            parent_equity_source=parent_equity_source,
            parent_equity_cash=parent_equity_cash,
            original_revenue_source=(read(ORIGINAL_REVENUE_OUTPUT)
                                     if (root/ORIGINAL_REVENUE_OUTPUT).is_file() else None),
            reviewed_revenue_source=(read(REVIEWED_REVENUE_OUTPUT)
                                     if (root/REVIEWED_REVENUE_OUTPUT).is_file() else None),
            comparative_margin_source=(read(COMPARATIVE_MARGIN_OUTPUT)
                                       if (root/COMPARATIVE_MARGIN_OUTPUT).is_file() else None),
            reviewed_margin_source=(read(REVIEWED_MARGIN_OUTPUT)
                                    if (root/REVIEWED_MARGIN_OUTPUT).is_file() else None))
    except (OSError,ValueError,KeyError) as error:
        if isinstance(error,LivePartialScorecardError):
            raise
        financial=None
    if financial is not None:
        revenue_files=("v3-dart-revenue-2022-supplement.json",
                       "v3-dart-revenue-2023-comparative.json",
                       "v3-dart-revenue-2024-comparative.json")
        financial=independent_financial_supplement(catalog,history,annual,financial,
            revenue_sources=tuple(read(name) if (root/name).is_file() else None
                                  for name in revenue_files))
    return financial,annual


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs",default="docs")
    parser.add_argument("--refresh-derived",action="store_true",
                        help="Recompute derived volume and price from saved market/catalog in memory")
    parser.add_argument("--mode",choices=("write","verify"),default="write")
    args=parser.parse_args(argv)
    root=Path(args.docs)
    def read(name):
        return json.loads((root/name).read_text(encoding="utf8"))
    catalog=read("v22-market-catalog.json")
    financial,annual=load_financial_source(root,catalog)
    market=read("data.json")
    path_coverage_receipt=(
        read("v3-unscored-path-coverage.json")
        if market.get("v3_unscored_path_source") is not None else None)
    # Annual BS/IS book-readiness and the separately source-verified CF/FCF
    # checkpoint are independent. A lagging annual-book/scorecard audit
    # must NOT hide valid same-day, same-receipt CAPEX/CFO observations.
    # cashflow_source independently checks issuer/date/scope/receipt against
    # the current major archive; do not turn missing BS/IS into FCF=0.
    cashflow=None
    reviewed_fcf={}
    try:
        history=read("v3-dart-bulk-history.json")
        saved_cash=read("v3-dart-cashflow-reference.json")
        candidate=cashflow_source(
            market,catalog,history,saved_cash,
            read("v3-dart-fcf-research-preview.json"))
        if candidate is not None:
            cashflow,_=candidate
    except (OSError,ValueError,KeyError):
        cashflow=None
    if cashflow is not None:
        reviewed_fcf=load_reviewed_fcf_source(root,market,catalog,history,saved_cash,
                                               cashflow,annual)
    money_source=read(MONEY_OUTPUT) if (root/MONEY_OUTPUT).is_file() else None
    volume=(volume_build(market,catalog,money_source=money_source) if args.refresh_derived
            else read("v3-volume-obv-observed.json"))
    price=(price_build(market,catalog) if args.refresh_derived
           else read("v3-current-price-technical-momentum.json"))
    regular_close_path=root/"v3-regular-close-indicators.json"
    regular_close_source=read(regular_close_path.name) if regular_close_path.is_file() else None
    rows,summary=generate(
        market,catalog,volume,
        price,
        financial=financial,cashflow=cashflow,
        path_coverage_receipt=path_coverage_receipt,money_source=money_source,
        regular_close_source=regular_close_source,reviewed_fcf=reviewed_fcf,
        close_momentum_source=read(CLOSE_MOMENTUM_OUTPUT) if (root/CLOSE_MOMENTUM_OUTPUT).is_file() else None)
    new_csv=to_csv(rows,summary)
    # Per-stock history is additive: a new market census never erases an
    # unrelated issuer's last valid observations. Its dated values are NOT
    # folded back into today's score or ranking.
    ledger_path=root/"v3-issuer-last-observed-factors.json"
    prior_ledger=(json.loads(ledger_path.read_text(encoding="utf8"))
                  if ledger_path.is_file() else None)
    try:
        old_parts=read("v3-dart-bulk-provisional.json")
        old_audit=read("v3-real-source-six-area-coverage.json")
    except (OSError,ValueError,KeyError):
        old_parts=old_audit=None
    issuer_ledger=build_issuer_factor_ledger(
        catalog,rows,prior_ledger,parts=old_parts,audit=old_audit,
        fiscal_rows=financial,fcf_rows=cashflow)
    prior_personal_path=root/"v3-personal-adjusted-score-summary.json"
    prior_personal=(json.loads(prior_personal_path.read_text()) if prior_personal_path.is_file() else {})
    eps_path=root/"v3-dart-reported-eps.json"
    eps_source=(json.loads(eps_path.read_text()) if eps_path.is_file() else None)
    valuation_overrides,eps_status=build_eps_valuation(
        catalog,annual,eps_source,issuer_ledger,
        prior_personal.get('valuation_overrides'))
    personal_rows,personal_summary=build_personal_scores(
        market,catalog,issuer_ledger,valuation_overrides=valuation_overrides)
    personal_summary['reported_eps_source_status']=eps_status
    personal_text=personal_csv(personal_rows)
    personal_target=root/"v3-personal-adjusted-scores.csv"
    personal_status=root/"v3-personal-adjusted-score-summary.json"
    target=root/"v3-current-observed-all-listed.csv"
    status=root/"v3-current-observed-all-listed-summary.json"
    if args.mode=="write":
        if personal_target.is_symlink() or personal_status.is_symlink():
            raise LivePartialScorecardError("personal_score_output_must_not_be_symlink")
        target.write_text(new_csv,encoding="utf8")
        from v3_dart_bulk_history import write_json
        write_json(status,summary)
        write_json(ledger_path,issuer_ledger)
        personal_target.write_text(personal_text,encoding="utf8")
        write_json(personal_status,personal_summary)
    else:
        if (not target.is_file() or not status.is_file()
            or target.read_text(encoding="utf8")!=new_csv
            or json.loads(status.read_text(encoding="utf8"))!=summary
            or not ledger_path.is_file()
            or json.loads(ledger_path.read_text(encoding="utf8"))!=issuer_ledger
            or not personal_target.is_file() or not personal_status.is_file()
            or personal_target.read_text(encoding="utf8")!=personal_text
            or json.loads(personal_status.read_text(encoding="utf8"))!=personal_summary):
            raise LivePartialScorecardError("live_partial_publication_differs_from_sources")
    print(json.dumps({
        "status":"current_market_actual_observed_only",
        "asof":summary["asof"],
        "listed":summary["listed_total"],
        "observed":summary["observed_any_factor_issuers"],
        "by_area":summary["observed_issuer_counts"],
        "available_points_ceiling":summary["highest_currently_observable_weight"],
        "receipt_matched_fcf_issuer_counts":summary["fcf_observed_issuer_counts"],
        "missing_issuers_per_area":summary["unacquired_area_issuer_counts"],
        "partially_observed_issuers_per_area":summary["partial_area_issuer_counts"],
        "total_unacquired_weight_issuer_slots":summary["total_unacquired_weight_issuer_slots"],
        "certified_100point":0,
    },sort_keys=True))


if __name__=="__main__":
    main()
