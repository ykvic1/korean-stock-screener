'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const unified=require('../docs/workspace.js');
const operational=require('../docs/operational-score.js');
const legacy=require('../docs/v3-ranking.js');
const html=fs.readFileSync(path.join(__dirname,'../docs/workspace.html'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'../docs/workspace.css'),'utf8');
const entry=fs.readFileSync(path.join(__dirname,'../docs/index.html'),'utf8');
const backup=fs.readFileSync(path.join(__dirname,'../docs/legacy.html'),'utf8');
const source=fs.readFileSync(path.join(__dirname,'../docs/workspace.js'),'utf8');
const ranking=fs.readFileSync(path.join(__dirname,'../docs/v3-ranking.js'),'utf8');
{
 const data=require('../docs/v3-historical-price-paths-20251113.json');
 const view=unified.historicalPriceCoverageView(data);
 for(const page of [html,entry])assert.match(page,/id="historicalPriceCoverage"/);
 assert.equal(view.status,'12개월 1,870 / 2,573종목');
 assert.match(view.body,/2,337 \/ 2,573/);
 assert.match(view.body,/1,615 \/ 2,041/);
 assert.match(view.body,/진입 시가 미확인 97종목/);
 assert.match(view.body,/12개월 평가값 미확보 606종목/);
 assert.match(view.body,/신주인수권 가치 미확인 9종목 포함/);
 const code=data.unpriced_paid_rights[12][0];
 const details=unified.historicalPricePath({code,...data.rows[code]},data);
 assert.equal(details.status,'12개월 미산출');
 assert.match(details.body,/<th scope="row">12개월<small>[^<]+<\/small><\/th><td>미산출<small>유상증자 신주인수권 가치 미확인/);
 const control=Object.keys(data.rows).find(code=>Number.isFinite(data.rows[code].paths[12]?.[0]));
 assert.doesNotMatch(unified.historicalPricePath({code:control,...data.rows[control]},data).body,
  /유상증자 신주인수권 가치 미확인/);
 const invalid={...data,unpriced_paid_rights:{...data.unpriced_paid_rights,12:[control]}};
 assert.equal(unified.historicalPriceCoverageView(invalid),null);

 assert.equal(unified.historicalPriceCoverageView({...data,rows:{}}),null);
}
const auditWarningSource=fs.readFileSync(path.join(__dirname,'../docs/v3-live-progress.js'),'utf8');
assert.ok(auditWarningSource.includes('종가 불일치의 원인은 아직 확인되지 않았습니다.'));
assert.ok(auditWarningSource.includes('거래세션 혼입 여부'));
assert.ok(!auditWarningSource.includes('혼입이 실제 확인됐습니다.'));
assert.ok(!entry.includes('애프터마켓 종가 혼입이 확인됐습니다.'));
assert.ok(entry.includes('불일치가 관측됐으나 원인은 미확인'));
assert.ok(entry.includes('v3-live-progress.js?v=v30b-20261112-krx-cause-unproven'));
assert.ok(html.includes('v3-live-progress.js?v=v30b-20261112-krx-cause-unproven'));


{
 const data=JSON.parse(fs.readFileSync(path.join(__dirname,
  '../docs/v3-forward-validation-coverage.json'),'utf8'));
 const view=unified.forwardValidationView(data);
 assert.ok(view);
 assert.match(view.summary,/시가 대조 \d+ \/ \d+거래일/);
 assert.match(view.body,/12개월/);
 assert.match(view.body,/가격 자료 확보 \/ 선정 구간/);
 assert.match(view.body,/평가 대기/);
 assert.equal(unified.forwardValidationView({...data,performance_validated:true}),null);
 const bad=structuredClone(data);
 bad.horizons[12].archive_ready_count=bad.horizons[12].selected_window_count+1;
 assert.equal(unified.forwardValidationView(bad),null);
 const ready=structuredClone(data);
 ready.horizons[12]={first_target_date:'2027-11-16',archive_ready_count:1,selected_window_count:1};
 const results={schema:'v3-forward-validation-results-1',performance_validated:false,horizons:{
  12:{published_window_count:1,latest:{score_asof:'2026-11-13',entry_session:'2026-11-16',
   evaluation_session:'2027-11-16',confirmed_opening_count:20,valued_count:18,observed_price_path_count:17,
   median_terminal_return_pct:7.25,median_mae_pct:-12,loss_rate_bounds_pct:[30,40]}}}};
 const observed=unified.forwardValidationView(ready,results);
 assert.match(observed.body,/수익률 7\.25%/);
 assert.match(observed.body,/최대 하락폭 -12\.00% · 손실률 30\.00%~40\.00%/);
 assert.match(observed.body,/수익률 18\/20종목 · 게시 1구간/);
 assert.doesNotMatch(unified.forwardValidationView(data,results).body,/7\.25%/);
 const rankComparison={reference_min_rank:21,reference_max_rank:100,weight_basis:'frozen_candidate_market_mix',
  markets:{KOSPI:{candidate:{selected_count:20,confirmed_opening_count:20,valued_count:18,negative_return_count:6},
   reference:{selected_count:80,confirmed_opening_count:78,valued_count:74,negative_return_count:34}}},
  observed_mean_return_spread_pct_points:4.5,loss_rate_spread_bounds_pct_points:[-16,-2]};
 results.horizons[12].latest.same_market_rank_comparison=rankComparison;
 const compared=unified.forwardValidationView(ready,results);
 assert.match(compared.body,/평균 수익률 차이 \+4\.50%p · 손실률 차이 -16\.00%p~-2\.00%p/);
 assert.match(compared.body,/수익률 확인 18\/20 대 74\/78종목/);
 rankComparison.markets.KOSPI.reference.valued_count=79;
 assert.doesNotMatch(unified.forwardValidationView(ready,results).body,/같은 시장 21~100위 대비/);
 const gaps={entry_open_unconfirmed:0,evaluation_no_trade:1,missing_price_path:0,liquidation_proxy_only:1,other_unresolved:0};
 results.horizons[12].latest.return_gap_counts=gaps;
 assert.match(unified.forwardValidationView(ready,results).body,/평가일 거래 없음 1종목 · 정리매매 참고값만 확보 1종목/);
 gaps.missing_price_path=1;
 assert.doesNotMatch(unified.forwardValidationView(ready,results).body,/수익률 미확인 ·/);
 results.horizons[12].latest.loss_rate_bounds_pct=[40,30];
 assert.match(unified.forwardValidationView(ready,results).body,/결과 게시 대기/);
 assert.ok(entry.includes('id="forwardValidationCoverage"')&&html.includes('id="forwardValidationCoverage"'));
}


// The latest FChart daily bar can include aftermarket trading: never describe
// an unverified provider reference price as certified KRX regular-session close.
assert.ok(source.includes('FChart 기준가 · KRX 정규장 미검증'));
assert.ok(source.includes('FChart 기준가 · '));
assert.ok(source.includes("'가격 미관측'"));

{
 const note=operational.regularCloseMarkup({regular_close_recomputed_parts:['daily_rsi','daily_ma_slope_turn'],
  regular_close_continuous_sessions:160,regular_close_ma_periods:['20','60']});
 assert.match(note,/공식 KRX 종가 재산출/);
 assert.match(note,/일봉 RSI/);
 assert.match(note,/20·60일/);
 assert.ok(!note.includes('120'));
 assert.equal(operational.regularCloseMarkup({regular_close_recomputed_parts:['daily_rsi'],
  regular_close_continuous_sessions:20}), '');
 assert.match(operational.regularCloseMarkup({regular_close_recomputed_parts:['ma20_ma60_cross_near_ma240'],
  regular_close_continuous_sessions:260}), /20·60일 골든크로스 \/ 240일선/);
 assert.equal(operational.regularCloseMarkup({regular_close_recomputed_parts:['ma20_ma60_cross_near_ma240'],
  regular_close_continuous_sessions:259}), '');
 const weekly={regular_close_recomputed_parts:['weekly_ma_slope_turn'],
  regular_close_weekly_asof:'2026-11-13',regular_close_continuous_weeks:54};
 assert.match(operational.regularCloseMarkup(weekly), /20주 이평선 전환 · 2026-11-13 기준 · 연속 54주/);
 assert.equal(operational.regularCloseMarkup({...weekly,regular_close_continuous_weeks:53}), '');
 const long={...weekly,regular_close_recomputed_parts:['weekly_ma_slope_turn','weekly_rsi','long_ma_position'],
  regular_close_weekly_ma_periods:['20','60','120'],regular_close_continuous_weeks:120};
 assert.match(operational.regularCloseMarkup(long),/20·60주 이평선 전환 \/ 주봉 RSI \/ 120주선 위치/);
 assert.ok(!operational.regularCloseMarkup(long).includes('60·120주 이평선'));
}

// Officially corroborated current closes update displayed risk distances while
// the original technical inputs and operational scores retain their provenance.
{
 const day='2026-11-13';
 const r={code:'005930',name:'삼성전자',market:'KOSPI',price:120,price_date:day,
  stop_line:90,stop_pct:-25,reference_resistance:130,
  v3_operational:{score:55,available:90},
  v3_structural_stop_reference:{schema:1,asof:day,unscored_reference_only:true,
   score_impact:0,reference_line:90,distance_pct:25}};
 const report={schema:'v3-current-corroborated-regular-closes-1',asof:day,
  source:'DATED_PUBLIC_FDR_CLOSE_CORROBORATED_WITH_KRX',
  source_market_sha256:'a'.repeat(64),public_cache_sha256:'b'.repeat(64),
  official_source_sha256:{KOSPI:'c'.repeat(64),KOSDAQ:'d'.repeat(64)},
  historical_ohlcv_regular_session_verified:false,score_recalculated:false,
  requested_count:1,matched_count:1,states:{matched:1},
  rows:{'005930':{name:r.name,market:r.market,analysis_close:120,close:100}}};
 const model={date:day,rows:[{r}]};
 const digest='a'.repeat(64);
 const attach=(model,report)=>unified.applyRegularClosePrices(model,report,digest);
 assert.equal(unified.applyRegularClosePrices(model,report,null),0);
 assert.equal(unified.applyRegularClosePrices(model,report,'f'.repeat(64)),0);
 assert.equal(unified.displayPrice(r),120);
 assert.equal(attach(model,report),1);
 assert.equal(unified.displayPrice(r),100);
 assert.match(unified.priceLabel(r),/KRX 대조 종가/);
 assert.equal(r.price,120);
 assert.equal(r.v3_operational.score,55);
 assert.equal(r.v3_structural_stop_reference.distance_pct,25);
 assert.equal(unified.currentPriceReferences(r).stopDistance,10);
 assert.equal(unified.currentPriceReferences(r).targetDistance,30);
 assert.equal(unified.currentPriceReferences(r).rewardRisk,3);
 assert.match(unified.structuralStopMarkup(r),/10\.0%/);
 assert.match(unified.regularCloseReferencesMarkup(r),/3\.00배/);
 assert.equal(unified.stabilityProfile(r,{earned:55}).stopDistancePct,10);
 const crossed=structuredClone(r);crossed.v3_regular_close_quote.close=80;
 assert.match(unified.structuralStopMarkup(crossed),/참고선 이하/);
 assert.equal(unified.currentPriceReferences(crossed).stopDistance,null);
 assert.equal(unified.currentPriceReferences(crossed).rewardRisk,null);
 const fresh=()=>({date:day,rows:[{r:{...r,v3_regular_close_quote:undefined}}]});
 assert.equal(attach(fresh(),{...report,asof:'2026-11-12'}),0);
 assert.equal(attach(fresh(),{...report,rows:{'005930':{
  ...report.rows['005930'],analysis_close:121}}}),0);
 assert.equal(attach(fresh(),{...report,rows:{'005930':{
  ...report.rows['005930'],name:'다른회사'}}}),0);
 assert.equal(attach(fresh(),{...report,requested_count:2}),0);
 const dual={...report,schema:'v3-current-corroborated-regular-closes-2',
  source:'PUBLIC_CLOSES_CORROBORATED_WITH_KRX',public_cache_sha256:null,
  matches_by_public_source:{FDR_DATED_LISTING:0,PUBLISHED_SCREENER_PRICE:1},
  rows:{'005930':{...report.rows['005930'],close:120,public_source:'PUBLISHED_SCREENER_PRICE'}}};
 assert.equal(attach(fresh(),dual),1);
 assert.equal(attach(fresh(),{...dual,rows:{'005930':{
  ...dual.rows['005930'],close:100}}}),0);
 assert.equal(attach(fresh(),{...dual,rows:{'005930':{
  ...dual.rows['005930'],public_source:'FDR_DATED_LISTING'}}}),0);
 const next={...dual,schema:'v3-current-corroborated-regular-closes-3',
  next_session_date:'2026-11-16',next_session_cache_sha256:'e'.repeat(64),
  matches_by_public_source:{FDR_DATED_LISTING:0,PUBLISHED_SCREENER_PRICE:0,FDR_NEXT_SESSION_REFERENCE:1},
  rows:{'005930':{...dual.rows['005930'],close:100,public_source:'FDR_NEXT_SESSION_REFERENCE'}}};
 assert.equal(attach(fresh(),next),1);
 assert.equal(attach(fresh(),{...next,next_session_date:day}),0);
 assert.equal(attach(fresh(),{...next,next_session_cache_sha256:null}),0);
 const fallback=fresh().rows[0].r;
 assert.equal(unified.displayPrice(fallback),120);
 assert.match(unified.priceLabel(fallback,true),/KRX 정규장 미검증/);
}

// A newly listed alphanumeric KRX ticker must not erase ALL operational scores.
{
 const report=JSON.parse(fs.readFileSync(path.join(__dirname,
  '../docs/v3-operational-research-scores.json'),'utf8'));
 const original=Object.keys(report.rows).find(code=>/^[0-9]{6}$/.test(code));
 assert.ok(original);
 const renamed='ZZ9999';
 assert.equal(report.rows[renamed],undefined);
 const changed={...report,rows:{...report.rows}};
 const evidence=changed.rows[original];
 delete changed.rows[original];
 changed.rows[renamed]=evidence;
 const model={date:report.asof,marketEligible:1,rows:[{
  r:{code:renamed,name:evidence.name,market:evidence.market}
 }]};
 const result=operational.attachAllListed(model,changed);
 assert.equal(result.linked,1);
 assert.ok(model.rows[0].r.v3_operational);
 for(const rel of ['operational-score.js','v3-ranking.js','workspace.js',
                   'watchlist.js','stock_research.js','stock_research_ui.js',
                   'v3-trading-status.js']){
  const code=fs.readFileSync(path.join(__dirname,'../docs',rel),'utf8');
  assert.ok(code.includes('[0-9A-Z]{6}'),rel+' must accept mixed ticker codes');
 }
}

// Structural 20/60 support is visible as an independent, unscored reference.
{
 const base={price:105,price_date:'2026-11-10',stop_line:94,stop_pct:-10.48};
 const ref={schema:1,asof:'2026-11-10',score_impact:0,
  unscored_reference_only:true,reference_line:90.55,distance_pct:13.76,
  low20:91,low60:91,ma20:101.3,ma60:99.4,confirmed_swing_low:91,
  lower_volume_zone:{lower:92,upper:93.84,exact_volume_at_price:false},
  pattern_invalidation:null,basis:['20일 저점','60일 저점','확인된 스윙 저점'],
  confidence:'confluence',warning:null};
 const body=unified.structuralStopMarkup({...base,v3_structural_stop_reference:ref});
 assert.match(body,/20·60일 구조적 손절 참고선 · 배점 미반영/);
 assert.match(body,/91원/);
 assert.match(body,/20일 이동평균선/);
 assert.match(body,/60일 이동평균선/);
 assert.match(body,/101원/);
 assert.match(body,/가격계열 근거는 중복 독립확인으로 계산하지 않습니다/);
 assert.match(body,/13\.8%/);
 assert.match(body,/일봉 대표가격·거래량 추정/);
 assert.match(body,/이 참고선과 거리에는 어떤 가점·감점도 없습니다/);
 assert.match(unified.structuralStopMarkup(base),/구조적 참고선 관측 대기/);
 assert.match(unified.structuralStopMarkup({...base,
  v3_structural_stop_reference:{...ref,asof:'2026-11-09'}}),/관측 대기/);
 assert.ok(source.includes('structuralStopMarkup(r,true)+'));
 assert.ok(!source.includes('기존 점수용 손절선 (20·45일)'));
}

// Stock detail's visual five-pillar breakdown must not paint missing evidence as 0.
{
 const c={earned:29,available:61,missing:39,observedPillars:5,pillars:[
  {key:'volume',label:'거래량·OBV',max:20,candidate:7,available:16},
  {key:'technical',label:'기술적 분석',max:25,candidate:5,available:15},
  {key:'financial',label:'재무',max:20,candidate:7,available:10},
  {key:'valuation',label:'밸류에이션',max:20,candidate:5,available:10},
  {key:'momentum',label:'모멘텀',max:15,candidate:5,available:10}
 ]};
 const visual=unified.scoreOverviewMarkup(c,null);
 assert.equal((visual.match(/class="u-score-row"/g)||[]).length,5);
 assert.equal((visual.match(/<details class="u-score-row"/g)||[]).length,5);
 assert.equal((visual.match(/<summary class="u-score-row-main">/g)||[]).length,5);
 assert.match(visual,/눌러서 근거 보기/);
 assert.match(visual,/거래량과 OBV로 계산한 연구값/);
 assert.match(unified.scorePillarExplanation({key:'valuation',max:20,candidate:null,available:0},null),
  /미산출점<\/b> · 산출 가능 0\/20점 · 미확보 20점/);

 const order=['momentum','valuation','financial','technical','volume'];
 const positions=order.map(k=>visual.indexOf('data-pillar="'+k+'"'));
 assert.ok(positions.every(i=>i>=0));
 assert.ok(positions.every((p,i)=>i===0||p>positions[i-1]));
 assert.match(visual,/잠정 획득 29점, 산출 가능 배점 61점, 미확보 39점/);
 assert.match(visual,/data-score-width="33\.33"/);
 assert.match(visual,/잠정 합계 <b>29점<\/b> · 산출 가능 61\/100점 · 미확보 39\/100점/);
 assert.match(visual,/미확보는 0점이 아닙니다/);
 assert.match(visual,/개인용 100점 비율 환산은 5영역·75점 이상 관측/);
 const sparse=structuredClone(c);
 sparse.pillars[0].candidate=null;sparse.pillars[0].available=0;
 sparse.available=45;sparse.earned=22;sparse.missing=55;sparse.observedPillars=4;
 const sparseHtml=unified.scoreOverviewMarkup(sparse,null);
 assert.match(sparseHtml,/data-pillar="volume"[^>]+잠정 —점 \/ 20점, 자료 미확보/);
 assert.match(sparseHtml,/class="u-score-missing" data-score-width="100\.00"/);
 const full=structuredClone(c);
 full.pillars[0].available=20;
 full.pillars[1].available=25;
 full.pillars[2].available=20;
 full.pillars[3].available=20;
 full.pillars[4].available=15;
 full.available=100;full.missing=0;
 const personal=unified.personalHundredFromComposite(full);
 assert.equal(personal,29);
 const normalized=unified.scoreOverviewMarkup(full,personal);
 assert.match(normalized,/별도 비율 환산 29\/100점/);
 assert.match(unified.scoreOverviewMarkup(c,47.5),/재검증 중/);
 assert.match(normalized,/확정 투자점수가 아닙니다/);
 assert.match(unified.scoreOverviewMarkup({...c,available:101},null),/재검증 중/);
 assert.ok(!visual.includes('style="width:'),'CSP must not block score bar fills');
 assert.ok(source.includes('paintScoreOverview(view)'));
 assert.ok(css.includes('.u-score-total-track'));
 assert.ok(css.includes('.u-score-missing'));
 assert.ok(css.includes('.u-score-row[open]'));
 assert.ok(source.includes('scoreOverviewMarkup(composite,personal100,r,stability)'));
 assert.ok(source.includes('scorePillarExplanation(p,r)'));
 assert.ok(entry.includes('v30b-20261118-stock-detail-dialog'),'homepage uses current ranking UI assets');
 assert.ok(html.includes('v30b-20261118-stock-detail-dialog'),'classic research route keeps its pinned assets');
 assert.ok(entry.includes('operational-score.js?v=r1e-stop-unscored')&&
  html.includes('operational-score.js?v=r1e-stop-unscored'),
  'both routes must invalidate cached score markup after removing stop adjustments');
 assert.ok(source.includes('root.V3OperationalScore.reconciliationMarkup(ops,true)'),
  'the stock card must render the same net-score deductions as the detail panel');
}

// Reported 036890 regression: the same issuer's five positive area points
// are GROSS, while the card score is net of 3 capital and 1 stop penalty.
// Verify the LIVE saved issuer record, rather than inventing compensating
// area points to force a match.
{
 const report=JSON.parse(fs.readFileSync(path.join(__dirname,
  '../docs/v3-operational-research-scores.json'),'utf8'));
 const issuer=report.rows['036890'];
 assert.equal(issuer.name,'진성티이씨');
 const liquidityApplied=report.liquidity_adjustment?.status==='applied';
 assert.ok(operational.validRow(issuer,report.asof,report.version,liquidityApplied));
 if(report.version===operational.VERSION){
  assert.equal(issuer.stop_adjustment,0);
  assert.equal(Object.values(report.rows).filter(x=>x.stop_adjustment!==0).length,0);
  assert.equal(operational.validRow({...issuer,stop_adjustment:-1},report.asof,report.version,liquidityApplied),false,
   'R1e rejects nonzero stop adjustment even if the displayed total is unchanged');
 }
 const score=operational.scoreReconciliation(issuer);
 assert.ok(score&&Math.abs(score.gross-
  Object.values(issuer.areas).reduce((sum,a)=>sum+a.points,0))<.00002);
 assert.equal(score.netDeduction,score.capital-score.stop+score.risk-(score.liquidity??0));
 if(liquidityApplied&&issuer.liquidity_points!=null){
  assert.equal(score.liquidity,issuer.liquidity_points);
  assert.equal(operational.validRow({...issuer,liquidity_points:9},report.asof,report.version,true),false);
  assert.match(operational.reconciliationMarkup(issuer,true),/5거래일 거래대금/);
 }
 assert.equal(score.final,Math.round((Math.max(0,Math.min(100,
  score.gross-score.netDeduction))+Number.EPSILON)*10)/10);
 const card=operational.reconciliationMarkup(issuer,true);
 const detail=operational.markup({v3_operational:issuer,
  v3_operational_version:report.version});
 const fixture={base:22.716705,score:18.7,capital_deduction:3,
  stop_adjustment:-1,risk_deduction:0};
 const historicalCard=operational.reconciliationMarkup(fixture,true);
 for(const view of [historicalCard]){
  assert.match(view,/영역 합계.*22\.7/);
  assert.match(view,/시총 −3\.0/);
  assert.match(view,/과거 모델 손절보정 −1\.0/);
  assert.match(view,/순감점 −4\.0/);
  assert.match(view,/최종 18\.7점/);
 }
 assert.match(operational.reconciliationMarkup({...fixture,base:2,score:0},true),
  /0~100점 범위 적용/);
 assert.match(operational.reconciliationMarkup({base:50,score:52,
  capital_deduction:0,stop_adjustment:2,risk_deduction:0},true),
  /순가점 \+2\.0/);
 for(const view of [card,detail]){
  assert.ok(view.includes('최종 '+score.final.toFixed(1)+'점'));
  assert.ok(view.includes('영역 합계'));
 }
 assert.ok(detail.includes('최종 운영점수</th><td>'+score.final.toFixed(1)));
 assert.match(detail,/영역 합계 \(감점 전\)/);
 // The legacy value printed next to the R1d score must use the same
 // personal EPS/valuation overlay as the detail's legacy comparison chart.
 const market=JSON.parse(fs.readFileSync(path.join(__dirname,'../docs/data.json'),'utf8'));
 const factorLedger=JSON.parse(fs.readFileSync(path.join(__dirname,
  '../docs/v3-issuer-last-observed-factors.json'),'utf8'));
 const personal=JSON.parse(fs.readFileSync(path.join(__dirname,
  '../docs/v3-personal-adjusted-score-summary.json'),'utf8'));
 const priced=market.stocks.find(r=>r.code==='036890');
 if(priced&&market.date===report.asof&&factorLedger.market_asof===report.asof&&
    personal.asof===report.asof){
  priced.v3_last_known_factors=factorLedger.rows['036890']?.factors;
  const model={date:market.date,rows:[{r:priced}]};
  assert.equal(unified.applyPersonalValuation(model,personal),1);
  const c=unified.researchComposite(priced);
  const s=unified.stabilityProfile(priced,c);
  if(report.version===operational.VERSION){
   assert.equal(s.score,issuer.legacy_score,
    'new score uses the same unscored-stop rule in list and detail');
  }
  const html=unified.scoreOverviewMarkup(c,unified.personalHundredFromComposite(c),priced,s);
  // The public scorecard omits a trailing .0 (e.g. 31 rather than 31.0).
  // Compare the SAME one-decimal rounded value with display formatting;
  // never require an obsolete decimal glyph from a changed real score.
  const shownScore=s.score.toFixed(1).replace(/\.0$/,'');
  assert.ok(html.includes('class="u-score-total-value">'+shownScore+'</strong>'));
 }
 const legacy={earned:33.4,available:100,missing:0,observedPillars:5,
  pillars:[
   {key:'volume',max:20,available:20,candidate:.1},
   {key:'technical',max:25,available:25,candidate:5},
   {key:'financial',max:20,available:20,candidate:13},
   {key:'valuation',max:20,available:20,candidate:12.5},
   {key:'momentum',max:15,available:15,candidate:2.8}
  ]};
 const stable={score:30.4,capitalDeduction:3,stopAdjustment:0};
 const overview=unified.scoreOverviewMarkup(legacy,
  unified.personalHundredFromComposite(legacy),null,stable);
 assert.match(overview,/class="u-score-total-value">30\.4<\/strong>/);
 assert.match(overview,/영역 합계 \(감점 전\).*33\.4/);
 assert.match(overview,/시총 −3/);
 assert.doesNotMatch(overview,/손절거리 −1/);
 assert.match(overview,/감점 후 최종 30\.4점/);
 assert.match(overview,/data-score-height="30\.40"/);
 assert.doesNotMatch(overview,/class="u-score-total-value">33\.4/);
}

// Keep the latest individually validated factor points in the same research
// sum/rank, even across census rollover, with the original dates visible.
{
 const today='2026-11-02',old='2026-10-30',name='삼성전자',code='005930';
 const row={code,name,market:'KOSPI',price_date:today};
 const model={date:today,marketEligible:1,rows:[{r:row}]};
 const factors={
  financial:{asof:old,available:16,points:11.5,source:'dart_bulk_snapshot'},
  valuation:{asof:old,available:15,points:9,source:'dart_bulk_snapshot'},
  volume:{asof:old,available:20,points:11,source:'current_close_replay'},
  technical:{asof:old,available:25,points:14,source:'current_close_replay'},
  momentum:{asof:old,available:15,points:10,source:'current_close_replay'}
 };
 const saved={schema:'v3-issuer-last-observed-factors-0.1',
  market_asof:today,listed_total:1,active_issuer_count:1,
  investment_score_certified:false,mixed_date_sum_permitted:true,
  missing_is_not_zero:true,
  rows:{[code]:{code,name,market:'KOSPI',active:true,factors}}};
 assert.equal(unified.applyIssuerFactorLedger(model,saved),1);
 const snapshots=structuredClone(saved);
 snapshots.rows[code].components={
  financial:{
   revenue_cagr_3y_pct:{asof:old,available:4,points:2.5,source:'dart_fiscal_subfactor'},
   operating_margin_3y_pct:{asof:today,available:4,points:0,source:'dart_fiscal_subfactor'},
   fcf_assets_3y:{asof:old,available:4,points:1.2,source:'dart_fcf_subfactor'}},
  valuation:{
   pbr:{asof:old,available:5,points:3.1,source:'dart_fiscal_subfactor'},
   fcf_yield:{asof:old,available:5,points:0,source:'dart_fcf_subfactor'}}};
 snapshots.rows[code].component_history={
  financial:{revenue_cagr_3y_pct:[
   {asof:'2026-10-27',points:1.8},{asof:'2026-10-29',points:2.1}]},
  valuation:{pbr:[{asof:'2026-10-25',points:2.5}]}};
 const detailModel={date:today,marketEligible:1,rows:[{r:{...row}}]};
 assert.equal(unified.applyIssuerFactorLedger(detailModel,snapshots),1);
 const detailRow=detailModel.rows[0].r;
 assert.equal(unified.researchComposite(detailRow).earned,55.5,
  'subfactor metadata must not alter the sole composite or ranking');
 const financialDetail=unified.subfactorHistoryMarkup('financial',detailRow);
 assert.match(financialDetail,/3년 매출성장률/);
 assert.match(financialDetail,/2.5 \/ 4점/);
 assert.match(financialDetail,/2026-10-30 관측/);
 assert.match(financialDetail,/직전 2026-10-29 2.1점/);
 assert.match(financialDetail,/최근 수집 미갱신/);
 assert.equal(detailRow.v3_component_history.financial.revenue_cagr_3y_pct.length,2);
 assert.match(financialDetail,/2026-11-02 관측/);
 assert.match(financialDetail,/0 \/ 4점/);
 assert.match(unified.scorePillarExplanation(
  {key:'financial',max:20,available:16,candidate:11.5,asof:old},detailRow),
  /세부항목별 마지막 유효 관측값/);
 assert.match(unified.subfactorHistoryMarkup('valuation',detailRow),/FCF수익률/);
 assert.match(unified.subfactorHistoryMarkup('valuation',detailRow),/0 \/ 5점/);
 const historyForged=structuredClone(snapshots);
 historyForged.rows[code].component_history.valuation.pbr=[
  {asof:'2027-01-01',points:4.1}];
 const historyModel={date:today,marketEligible:1,rows:[{r:{...row}}]};
 assert.equal(unified.applyIssuerFactorLedger(historyModel,historyForged),1);
 assert.match(unified.subfactorHistoryMarkup('valuation',historyModel.rows[0].r),/PBR/);
 assert.doesNotMatch(unified.subfactorHistoryMarkup('valuation',historyModel.rows[0].r),/직전 2026-/);
 const malformed=structuredClone(snapshots);
 malformed.rows[code].components.valuation.pbr.asof='2026-11-03';
 malformed.rows[code].components.valuation.fcf_yield.source='dart_fiscal_subfactor';
 const malformedModel={date:today,marketEligible:1,rows:[{r:{...row}}]};
 assert.equal(unified.applyIssuerFactorLedger(malformedModel,malformed),1,
  'invalid optional components must not erase the established score');
 assert.equal(unified.subfactorHistoryMarkup('valuation',malformedModel.rows[0].r),'');
 assert.equal(unified.researchComposite(malformedModel.rows[0].r).earned,55.5);
 const c=unified.researchComposite(row);
 assert.equal(c.available,91);
 assert.equal(c.earned,55.5);
 assert.equal(c.carriedPillars,5);
 assert.equal(c.stalePillars,5);
 assert.equal(c.oldestAsOf,old);
 assert.deepEqual(unified.retainedCoverageSummary(model,today,1),
  {peak:91,carriedIssuers:1});

 assert.ok(unified.personalHundredFromComposite(c)>0);
 const view=unified.scoreOverviewMarkup(c,unified.personalHundredFromComposite(c),row);
 assert.match(view,/잠정 합계 <b>55.5점<\/b>/);
 assert.match(view,/2026-10-30 기준 \(이전 관측 유지\)/);
 assert.match(view,/이전 관측일이 포함된 영역 5개/);
 assert.match(view,/이 영역의 11.5\/16점은 표시 합계/);
 const historicChip=unified.lastObservedFactorChip(c.pillars.find(p=>p.key==='financial'));
 assert.match(historicChip,/2026-10-30 기준 · 이전 관측 유지/);
 assert.ok(unified.compareResearchScores({r:row},
  {r:{code:'900001',name:'신규',market:'KOSDAQ',price_date:today}})<0,
  'carried factors must remain in real screen ordering');
 const newCensus={date:today,marketEligible:2,rows:[
  {r:{...row,v3_last_known_factors:undefined}},
  {r:{code:'900001',name:'신규상장',market:'KOSDAQ',price_date:today}}]};
 const lagged={...saved,market_asof:old,mixed_date_sum_permitted:false};
 assert.equal(unified.applyIssuerFactorLedger(newCensus,lagged),1,
  'old-format ledgers and unrelated new listings retain per-issuer scores');
 assert.equal(unified.researchComposite(newCensus.rows[0].r).earned,55.5);
 assert.equal(unified.researchComposite(newCensus.rows[1].r).earned,null);
 assert.deepEqual(unified.retainedCoverageSummary(newCensus,today,2),
  {peak:91,carriedIssuers:1},
  'new listings cannot reduce maximum research coverage from retained factors');

 // A partial newly recalculated factor cannot shrink last observed coverage.
 row.v3_same_day_observed_finance={
  asof:today,financial:{available:8,points:2.5}};
 assert.equal(unified.pillarState(row).find(p=>p.key==='financial').candidate,11.5);
 row.v3_same_day_observed_finance={
  asof:today,financial:{available:16,points:0}};
 const fresh=unified.pillarState(row).find(p=>p.key==='financial');
 assert.equal(fresh.candidate,0,'a genuine newly observed zero must replace history');
 assert.equal(fresh.asof,today);
 assert.equal(fresh.carried,false);
 const polluted=structuredClone(saved);
 polluted.rows[code].factors.financial.asof='2026-11-03';
 assert.equal(unified.applyIssuerFactorLedger(
  {date:today,marketEligible:1,rows:[{r:{...row}}]},polluted),0);
}
// Two-stock side-by-side bars must show source coverage, never impute 0.
{
 const a={pillars:[
  {key:'volume',max:20,available:16,candidate:10},
  {key:'technical',max:25,available:25,candidate:13.2},
  {key:'financial',max:20,available:20,candidate:15.9},
  {key:'valuation',max:20,available:20,candidate:17.5},
  {key:'momentum',max:15,available:8,candidate:3.7}
 ]};
 const b=structuredClone(a);
 b.pillars.find(p=>p.key==='volume').candidate=null;
 b.pillars.find(p=>p.key==='volume').available=0;
 const markup=unified.comparisonPillarBars(a,b,['A<종목','B&종목'],false);
 assert.equal((markup.match(/class="u-compare-bars-row"/g)||[]).length,5);
 assert.equal((markup.match(/class="u-compare-meter"/g)||[]).length,10);
 assert.match(markup,/data-pillar="momentum"/);
 assert.match(markup,/data-score-width="24\.67"/);
 assert.match(markup,/data-score-width="100\.00"/);
 assert.match(markup,/미산출/);
 assert.match(markup,/미확보 20/);
 assert.match(markup,/점수의 직접적인 우열 비교는 불가/);
 assert.ok(markup.includes('A&lt;종목')&&markup.includes('B&amp;종목'));
 assert.ok(!markup.includes('style="width:'));
 assert.ok(unified.comparisonPillarBars(a,a,['가','나'],true)
  .includes('관측 기준일과 영역별 확보 배점이 같습니다'));
 const invalid=structuredClone(a);
 invalid.pillars[0].available=21;
 assert.match(unified.comparisonPillarBars(invalid,a,['가','나'],true),/재검증 중/);
 assert.ok(source.includes('comparisonPillarBars(a,b,names,comparable)'));
 assert.ok(source.includes('paintScoreOverview(results)'));
 assert.ok(css.includes('.u-compare-bars-row')&&css.includes('.u-compare-table-details'));
}

// Compact visible progress is a SOURCE-DATED research bar, never a score promotion.
const liveProgress=require('../docs/v3-live-progress.js');
const liveObserved=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-current-observed-all-listed-summary.json'),'utf8'));
const liveReceipts=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-dart-historical-receipt-progress.json'),'utf8'));
const visibleMarket=liveProgress.observedSummary(liveObserved);
const visibleDart=liveProgress.dartSummary(liveReceipts);
const operationalReport=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-operational-research-scores.json'),'utf8'));
const operationalRows=Object.values(operationalReport.rows);
const operationalProgress={version:operationalReport.version,asof:operationalReport.asof,
 performance_validated:false,operational_coverage:{
  status:'provisional_operational',source_digest:operationalReport.source_digest,
  listed_total:operationalReport.listed_total,
  ranked_count:operationalRows.filter(r=>r.rank!==null).length,
  available_100_count:operationalRows.filter(r=>r.available>=100).length,
  available_95_count:operationalRows.filter(r=>r.available>=95).length,
  available_90_count:operationalRows.filter(r=>r.available>=90).length,
  budgets:{volume:25,technical:30,financial:12.5,valuation:12.5,momentum:20},
  provider_calls:0,missing_is_not_zero:true,investment_score_certified:false,
  performance_validated:false}};
const visibleR1d=liveProgress.operationalSummary(operationalProgress);
const savedCloseAudit=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-krx-saved-close-crosscheck.json'),'utf8'));
const closeScope=liveProgress.closeAuditSummary(savedCloseAudit,operationalReport.asof);
assert.ok(closeScope,'official daily close count diagnostic must validate');
assert.equal(closeScope.checked,savedCloseAudit.counts.saved_market.requested);
assert.equal(closeScope.different,savedCloseAudit.counts.saved_market.different_close);
assert.equal(closeScope.fresh,operationalReport.asof===savedCloseAudit.asof);
assert.equal(liveProgress.closeAuditSummary(savedCloseAudit,'2026-11-09').fresh,false);
assert.equal(liveProgress.closeAuditSummary({...savedCloseAudit,
 investment_score_certified:true},operationalReport.asof),null);
assert.equal(liveProgress.closeAuditSummary({...savedCloseAudit,
 counts:{saved_market:{...savedCloseAudit.counts.saved_market,different_close:99999}}},
 operationalReport.asof),null);
assert.equal(visibleR1d.total,operationalReport.listed_total);
assert.equal(visibleR1d.observed,operationalRows.filter(r=>r.available>=100).length);
assert.equal(visibleR1d.near90,operationalRows.filter(r=>r.available>=90).length);
assert.equal(visibleR1d.ranked,operationalRows.filter(r=>r.rank!==null).length);
for(const [field,value] of [
 ['provider_calls',1],['investment_score_certified',true],
 ['missing_is_not_zero',false],['status','certified'],
 ['source_digest','unsigned'],['available_100_count',2502],
 ['available_95_count',0],
 // Aggregate-only UI can reject internally impossible totals but cannot
 // authenticate a plausible changed count without the per-stock ledger.
 // Do not freeze an old 2,501-company test constant after the 2,590 expansion.
 ['available_90_count',operationalProgress.operational_coverage.ranked_count+1],
 ['budgets',{volume:20,technical:25,financial:20,valuation:20,momentum:15}]
]){
 const corrupted=structuredClone(operationalProgress);
 corrupted.operational_coverage[field]=value;
 assert.equal(liveProgress.operationalSummary(corrupted),null,
  'reject tampered R1d coverage '+field);
}
assert.ok(visibleMarket,'same-day observed source must validate for progress display');
assert.ok(visibleDart,'anonymous DART checkpoint must validate for progress display');
assert.equal(visibleMarket.observed,liveObserved.provisional_complete_100point_observation_count);
assert.equal(visibleMarket.total,liveObserved.listed_total);
assert.equal(visibleDart.complete,liveReceipts.filing_months_checkpointed);
assert.equal(visibleDart.remaining,120-visibleDart.complete);
// A same-day price rollover must explain why older DART scores disappear,
// but never add older fiscal scores into today's numeric 100-point total.
{
 const current={...liveObserved,asof:'2026-11-02',
  observed_issuer_counts:{...liveObserved.observed_issuer_counts,
   financial:0,valuation:0},
  factor_unobserved_weight_gap:{...liveObserved.factor_unobserved_weight_gap,
   financial:20,valuation:20},
  fiscal_reference_join_status:'not_ready_or_unverified_annual_source'};
 const prior={schema:'v3-real-saved-source-six-pillar-coverage-0.1',
  market_asof:'2026-10-30',listed_total:2499,
  investment_grade_scores_confirmed:false,
  six_pillar_numeric_provisional_issuer_counts:{financial:2346,valuation:2452}};
 const explain=liveProgress.scoreRolloverNotice(current,prior);
 assert.match(explain,/이전 2026-10-30 참고자료/);
 assert.match(explain,/재무 2,346개·밸류 2,452개/);
 assert.match(explain,/40점.*미확보/);
 assert.match(explain,/과거 종목구성·기준일이 달라/);
 assert.equal(liveProgress.scoreRolloverNotice({
  ...current,observed_issuer_counts:{
   ...current.observed_issuer_counts,financial:1}},prior),'');
 assert.equal(liveProgress.scoreRolloverNotice(current,{
  ...prior,market_asof:'2026-11-03'}).includes('2,346개'),false);
 assert.equal(liveProgress.scoreRolloverNotice(current,{
  ...prior,investment_grade_scores_confirmed:true}).includes('2,346개'),false);
 assert.equal(liveProgress.scoreRolloverNotice(current,null).includes('40점'),true);
}
// The anonymous public writer stores ratios to six decimal places.
// Fractions like 40/120 round to 0.333333; accept that precision without
// weakening the required exact integer count/remaining invariants.
for(const completed of [1,39,40,80,119,120]){
 const rounded=structuredClone(liveReceipts);
 rounded.filing_months_checkpointed=completed;
 rounded.filing_months_remaining=120-completed;
 rounded.filing_months_checkpointed_ratio=Math.round(completed/120*1e6)/1e6;
 assert.equal(liveProgress.dartSummary(rounded)?.complete,completed,
  'published six-decimal month ratios must not hide valid progress');
 rounded.filing_months_checkpointed_ratio+=0.00001;
 assert.equal(liveProgress.dartSummary(rounded),null,
  'materially inconsistent progress ratios must remain rejected');
}
for(const [field,value] of [
 ['certified_100point_count',1],
 ['not_an_investment_ranking',false],
 ['independent_krx_adjusted_path_certification',true],
 ['missing_weight_is_not_zero',false],
 ['provisional_complete_100point_observation_count',liveObserved.listed_total+1],
 ['area_budgets',{...liveObserved.area_budgets,industry:15}],
 ['asof','2026-02-30']
]){
 const forged=structuredClone(liveObserved);forged[field]=value;
 assert.equal(liveProgress.observedSummary(forged),null,'reject forged '+field);
}
for(const [field,value] of [
 ['filing_months_remaining',-1],
 ['filing_months_checkpointed',121],
 ['private_tail_digest_and_schema_verified',false],
 ['private_checkpoint_stable_during_read',false],
 ['full_historical_archive_independently_audited',true],
 ['historical_adjusted_prices_certified',true],
 ['historical_issuer_universe_pit_certified',true],
 ['v3_trade_scores_promoted',true],
 ['provider_api_calls',1]
]){
 const forged=structuredClone(liveReceipts);forged[field]=value;
 assert.equal(liveProgress.dartSummary(forged),null,'reject forged '+field);
}
for(const page of [entry,html]){
 assert.ok(page.includes('id="liveUpdates"'));
 assert.ok(page.includes('id="liveProgressAsOf"'));
 assert.ok(page.includes('id="liveProgressCoverage"'));
 assert.ok(page.includes('id="liveProgressCoverage90"'));
 assert.ok(page.includes('id="liveProgressDart"'));
 assert.ok(page.includes('v3-live-progress.js'));
 assert.ok(page.includes('patch-notes.html'));
}
assert.ok(css.includes('.u-live-updates-grid'));
const patchNotes=fs.readFileSync(path.join(__dirname,'../docs/patch-notes.html'),'utf8');
assert.ok(patchNotes.includes('2026-11-02'));
assert.ok(patchNotes.includes('산업·섹터'));
assert.ok(!patchNotes.includes('실전 6영역 점수체계'));
assert.ok(!fs.readFileSync(path.join(__dirname,'../docs/v3-live-progress.js'),'utf8')
 .includes('innerHTML'));

// Verified PRIVATE KRX derived backfill is a separate research progress meter.
// It NEVER claims adjusted-history price certification or historical PIT.
const krxProgress=require('../docs/v3-krx-progress.js');
const syntheticKrxProgress={
 schema:'v3-verified-private-derived-krx-historical-progress-0.1',
 source_candidate_start:'2016-10-17',source_candidate_end:'2026-10-16',
 five_session_cohorts_target:100,five_session_cohorts_completed:10,
 five_session_cohorts_remaining:90,source_history_coverage_ratio:.1,
 last_completed_source_session:'2017-01-30',
 cross_cohort_bridges_completed:8,
 cross_cohort_bridges_required_for_completed_source:9,
 cross_cohort_bridges_backlog:1,
 rolling_return_horizon_research:{
  '20':{complete_cohort_windows:6,
        possible_windows_from_current_verified_bridges:6,
        backlog_windows_at_this_snapshot:0,
        unadjusted_price_return_approved:false},
  '60':{complete_cohort_windows:0,
        possible_windows_from_current_verified_bridges:0,
        backlog_windows_at_this_snapshot:0,
        unadjusted_price_return_approved:false},
  '120':{complete_cohort_windows:0,
         possible_windows_from_current_verified_bridges:0,
         backlog_windows_at_this_snapshot:0,
         unadjusted_price_return_approved:false},
  '250':{complete_cohort_windows:0,
         possible_windows_from_current_verified_bridges:0,
         backlog_windows_at_this_snapshot:0,
         unadjusted_price_return_approved:false}
 },
 price_discontinuity_heuristic_cohorts_reviewed:9,
 price_discontinuity_review_backlog_at_verified_bridges:0,
 private_immutable_evidence_tails_verified:true,
 private_repo_verified_before_read:true,
 historical_delisted_universe_pit_verified:false,
 corporate_actions_or_adjusted_prices_verified:false,
 official_exchange_historical_factor_certified:false,
 industry_15_or_other_v3_trade_score_promoted:false,
 public_issuer_prices_or_individual_returns_written:false,
 provider_data_new_calls:0
};
const sourceProgress=krxProgress.validate(syntheticKrxProgress);
assert.ok(sourceProgress);
assert.equal(sourceProgress.completed,10);
assert.equal(sourceProgress.historyStart,'2016-10-17');
assert.equal(sourceProgress.historyEnd,'2026-10-16');
assert.ok(fs.readFileSync(path.join(__dirname,'../docs/v3-krx-progress.js'),'utf8')
 .includes('종료일 이후 거래일은 완료율에 미포함'));
assert.equal(sourceProgress.windows[20],6);
assert.equal(sourceProgress.risk,9);
assert.equal(krxProgress.validate({
 ...syntheticKrxProgress,five_session_cohorts_completed:11
}),null);
assert.equal(krxProgress.validate({
 ...syntheticKrxProgress,corporate_actions_or_adjusted_prices_verified:true
}),null);
assert.ok(html.includes('id="krxHistoryProgress"'));
assert.ok(entry.includes('id="krxHistoryProgress"'));
assert.ok(entry.includes('v3-krx-progress.js'));


// Private OpenDART receipt history is an independent research collection
// progress indicator, never a company score or corporate-action certification.
const dartHistoryProgress=require('../docs/v3-dart-receipt-progress.js');
const actualDartProgress=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-dart-historical-receipt-progress.json'),'utf8'));
const validDartProgress=dartHistoryProgress.validate(actualDartProgress);
assert.ok(validDartProgress,'the private cursor aggregate must validate for display');
assert.equal(validDartProgress.total,120);
assert.equal(validDartProgress.completed,actualDartProgress.filing_months_checkpointed);
assert.equal(validDartProgress.pages,actualDartProgress.private_receipt_pages_checkpointed);
assert.equal(validDartProgress.receipts,actualDartProgress.private_filing_receipts_checkpointed);
for(const [field,value] of [
 ['historical_adjusted_prices_certified',true],
 ['corporate_actions_or_effective_dates_certified',true],
 ['historical_issuer_universe_pit_certified',true],
 ['v3_trade_scores_promoted',true],
 ['provider_api_calls',1],
 ['private_checkpoint_stable_during_read',false],
 ['full_historical_archive_independently_audited',true],
 ['private_tail_digest_and_schema_verified',false],
 ['filing_months_remaining',-1],
 ['current_collection_filing_month','1900-01'],
 ['private_filing_receipts_checkpointed',200000001],
 ['filing_months_checkpointed_ratio',actualDartProgress.filing_months_checkpointed_ratio===1?0:1],
 ['filing_category_scope',['B','C','E']]
]){
 const spoof=structuredClone(actualDartProgress);
 spoof[field]=value;
 assert.equal(dartHistoryProgress.validate(spoof),null,
  'research-only receipt progress must reject forged '+field);
}
assert.ok(entry.includes('id="dartHistoryProgress"'));
assert.ok(html.includes('id="dartHistoryProgress"'));
assert.ok(entry.includes('v3-dart-receipt-progress.js'));
assert.ok(html.includes('v3-dart-receipt-progress.js'));
assert.ok(entry.includes('완료 개월 수는 기업행위 효력일'));
assert.ok(!fs.readFileSync(
 path.join(__dirname,'../docs/v3-dart-receipt-progress.js'),'utf8')
 .includes('document.write('));

const actualReceiptAudit=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-dart-receipt-archive-audit.json'),'utf8'));
assert.equal(dartHistoryProgress.validateAudit(actualReceiptAudit,validDartProgress),true);
assert.match(dartHistoryProgress.statusText(validDartProgress,true),/수집·전수검증 완료/);
assert.match(dartHistoryProgress.statusText(validDartProgress,false),/전수검증 미확인/);
for(const [key,value] of [
 ['pages_scanned',actualReceiptAudit.pages_scanned+1],
 ['receipts_scanned',actualReceiptAudit.receipts_scanned+1],
 ['unique_receipts',actualReceiptAudit.unique_receipts-1],
 ['category_scope',['B','C','E']],['months_scanned',119],
 ['source_checkpoint_sha256','invalid'],['archive_structure_sha256','invalid'],
 ['selected_receipt_metadata_structure_verified',false],['provider_api_calls',1],
 ['original_documents_authenticated',true],['provider_snapshot_authenticated',true],
 ['corporate_actions_or_effective_dates_certified',true],
 ['historical_adjusted_prices_certified',true],['historical_issuer_universe_pit_certified',true],
 ['v3_trade_scores_promoted',true],['public_identifiers_or_original_bytes_published',true],
 ['private_source_text','forbidden']
])assert.equal(dartHistoryProgress.validateAudit({...actualReceiptAudit,[key]:value},validDartProgress),false,key);
assert.equal(dartHistoryProgress.validateAudit(actualReceiptAudit,{...validDartProgress,completed:119}),false);
assert.equal(dartHistoryProgress.validateAudit(null,validDartProgress),false);

// Optional audit fetch failures retain the already verified collection counts.
(async()=>{
 const vm=require('node:vm');
 const code=fs.readFileSync(path.join(__dirname,'../docs/v3-dart-receipt-progress.js'),'utf8');
 for(const scenario of ['valid','missing','transport','mismatched']){
  const elements=Object.fromEntries(['dartHistoryStatus','dartHistoryMonths',
   'dartHistoryPages','dartHistoryReceipts','dartHistoryNotes'].map(id=>[id,{textContent:''}]));
  const requests=[];
  const window={document:{getElementById:id=>elements[id]||null},fetch:async url=>{
   requests.push(url);
   if(url==='v3-dart-historical-receipt-progress.json')
    return {ok:true,json:async()=>structuredClone(actualDartProgress)};
   if(scenario==='transport')throw Error('offline');
   return {ok:scenario!=='missing',json:async()=>scenario==='mismatched'?
    {...actualReceiptAudit,receipts_scanned:1}:structuredClone(actualReceiptAudit)};
  }};
  vm.runInNewContext(code,{window});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(requests.length,2);
  assert.match(elements.dartHistoryMonths.textContent,/120 \/ 120개월/);
  assert.ok(elements.dartHistoryReceipts.textContent.includes(actualDartProgress.private_filing_receipts_checkpointed.toLocaleString('ko-KR')));
  assert.equal(elements.dartHistoryStatus.textContent.includes('수집·전수검증 완료'),scenario==='valid');
  assert.match(elements.dartHistoryNotes.textContent,/별도 검증 대상/);
 }
 console.log('Receipt UI: verified counts survive missing, failed or mismatched audit; complete claim requires matching audit PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});


// Industry earnings dashboard is a source-coverage tool, not a scored
// signal. Reject forged source dates, wrong rubrics or sample leakage.
const officialIndustrySample=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-dart-industry-earnings-sample.json'),'utf8'));
const observedIndustry=unified.industryEvidenceView(
 officialIndustrySample,officialIndustrySample.asof);
assert.ok(observedIndustry&&observedIndustry.coverage>=observedIndustry.matched);
assert.ok(observedIndustry.html.includes('표본'));
assert.ok(observedIndustry.html.includes('미확보 반영 범위'));
assert.ok(html.includes('id="industryResearch"'));
assert.ok(entry.includes('id="industryResearch"'),
 'root index must include data panel or JS load would crash on missing element');
assert.ok(source.includes("'v3-dart-industry-earnings-sample.json'"));

assert.ok(source.includes("'v3-industry-observed-relative-strength.json'"));
assert.ok(entry.includes('v3-industry-observed-relative-strength.csv'));
const industryPriceSummary={
 schema:'v3-current-company-industry-relative-strength-observed-v1',
 asof:'2026-10-22',listed_total:100,groups_total:1,
 paired_20_60_observations:85,groups_early_recovery_watch:1,
 relative120_observations:60,
 historical_krx_sector_membership_pit_verified:false,
 official_industry_15_points_authorized:false,
 investment_grade_100point_scores_authorized:false,
 independently_verified_benchmark_session_or_adjusted_prices:false,
 new_provider_calls:0,
 source_sha256:{market:'a'.repeat(64),catalog:'b'.repeat(64),
                current_dart_company_industry_codes:'c'.repeat(64)},
 groups:[{
  market:'KOSPI',current_dart_industry_prefix_2:'20',
  current_listed_issuers:100,same_day_priced_issuers:85,
  complete_relative20_60_issuer_count:85,
  missing_relative20_60_issuer_count:15,observed_20_60_coverage:.85,
  relative120_issuer_count:60,missing_relative120_issuer_count:40,
  observed_120_coverage:.6,median_market_relative_120pct_sample:3.25,
  median_market_relative_20pct_sample:2,
  median_market_relative_60pct_sample:-1,
  positive_relative20_issuers_sample:55,
  positive_relative20_breadth_observed_only:.647059,
  positive_relative20_breadth_all_lower_bound:.55,
  positive_relative20_breadth_all_upper_bound:.7,
  early_rotation_research_state:'early_relative_recovery_watch',
  current_company_codes_not_historical_krx_sector:true,
  market_benchmark_dates_independently_verified:false,
  prices_corporate_action_adjusted_verified:false,
  official_industry_15_points:null
 }]
};
const currentSector=unified.industryPriceEvidenceView(
 industryPriceSummary,'2026-10-22',100);
assert.ok(currentSector&&currentSector.watch===1);
assert.ok(currentSector.html.includes('관찰 후보 1개'));
assert.ok(currentSector.html.includes('120일 상대강도'));
assert.ok(currentSector.html.includes('+3.3%p'));
assert.equal(currentSector.observed120,60);
assert.equal(currentSector.byKey.get('KOSPI:20').m120,3.25);
// Nearly complete current-company classification can show its honest subgroup
// without pretending the two unclassified issuers belong to that sector.
const partialIndustryStrength=structuredClone(industryPriceSummary);
partialIndustryStrength.listed_total=200;
partialIndustryStrength.classified_company_count=198;
partialIndustryStrength.unclassified_company_count=2;
partialIndustryStrength.price_observation_total=200;
partialIndustryStrength.unclassified_priced_issuers=2;
partialIndustryStrength.paired_20_60_observations=185;
partialIndustryStrength.relative120_observations=160;
const partialGroup=partialIndustryStrength.groups[0];
partialGroup.current_listed_issuers=198;
partialGroup.same_day_priced_issuers=198;
partialGroup.complete_relative20_60_issuer_count=185;
partialGroup.missing_relative20_60_issuer_count=13;
partialGroup.observed_20_60_coverage=+(185/198).toFixed(6);
partialGroup.relative120_issuer_count=160;
partialGroup.missing_relative120_issuer_count=38;
partialGroup.observed_120_coverage=+(160/198).toFixed(6);
partialGroup.positive_relative20_issuers_sample=105;
partialGroup.positive_relative20_breadth_observed_only=+(105/185).toFixed(6);
partialGroup.positive_relative20_breadth_all_lower_bound=+(105/198).toFixed(6);
partialGroup.positive_relative20_breadth_all_upper_bound=+(118/198).toFixed(6);
const partialStrength=unified.industryPriceEvidenceView(
 partialIndustryStrength,'2026-10-22',200);
assert.ok(partialStrength&&partialStrength.watch===1);
assert.equal(partialStrength.classified,198);
assert.equal(partialStrength.unclassified,2);
assert.ok(partialStrength.html.includes('업종 미확인 2개'));
assert.equal(partialStrength.byKey.get('KOSPI:20').listed,198);
const forgedMissing=structuredClone(partialIndustryStrength);
forgedMissing.unclassified_company_count=3;
assert.equal(unified.industryPriceEvidenceView(forgedMissing,'2026-10-22',200),null);
forgedMissing.unclassified_company_count=2;
forgedMissing.price_observation_total=199;
assert.equal(unified.industryPriceEvidenceView(forgedMissing,'2026-10-22',200),null);
const sparseClassification=structuredClone(partialIndustryStrength);
sparseClassification.listed_total=210;
sparseClassification.unclassified_company_count=12;
sparseClassification.unclassified_priced_issuers=12;
sparseClassification.price_observation_total=210;
assert.equal(unified.industryPriceEvidenceView(
 sparseClassification,'2026-10-22',210),null);
const bad120=structuredClone(industryPriceSummary);
bad120.groups[0].relative120_issuer_count=61;
assert.equal(unified.industryPriceEvidenceView(bad120,'2026-10-22',100),null);
const no120=structuredClone(industryPriceSummary);
delete no120.relative120_observations;
for(const key of ['relative120_issuer_count','missing_relative120_issuer_count',
 'observed_120_coverage','median_market_relative_120pct_sample'])
 delete no120.groups[0][key];
assert.equal(unified.industryPriceEvidenceView(no120,'2026-10-22',100)
 .byKey.get('KOSPI:20').m120,null);
const classifiedRecords={};
for(let i=1;i<=100;i++)
 classifiedRecords[String(i).padStart(6,'0')]={
  market:'KOSPI',status:'observed',industry_code:'20123',
  checked_on:'2026-10-21',origin:'OpenDART_company_json',
  historical_pit_verified:false,corporation_identity_digest:'d'.repeat(64)
 };
const classified={
 schema:'v3-dart-current-listed-industry-code-reference-0.1',
 asof:'2026-10-22',listed_total:100,observed_industry_codes:100,
 missing_industry_codes:0,not_yet_attempted:0,
 official_krx_sector_membership_verified:false,
 past_constituent_membership_pit_verified:false,
 industry_5433_points_authorized:false,investable_v3_score_certified:false,
 source_records_digest:'f'.repeat(64),records:classifiedRecords
};
const mockModel={date:'2026-10-22',marketEligible:100,rows:[
 {r:{code:'000001',name:'example',market:'KOSPI'}}
]};
const sectorAttached=unified.applyIndustryReference(mockModel,classified,currentSector);
assert.equal(sectorAttached.mapped,1);
assert.equal(mockModel.rows[0].r.v3_sector_research.name,'화학제품(의약품 제외)');
assert.equal(mockModel.rows[0].r.v3_sector_research.group.m120,3.25);
assert.ok(unified.sectorEvidenceMarkup(mockModel.rows[0].r,true).includes('+3.3%p'));
assert.ok(unified.sectorEvidenceMarkup(mockModel.rows[0].r,true).includes('점수 배점 제외'));
const badClassified=structuredClone(classified);
badClassified.records['000001'].market='KOSDAQ';
assert.equal(unified.applyIndustryReference(mockModel,badClassified,currentSector),null);
assert.equal(mockModel.rows[0].r.v3_sector_research.name,'화학제품(의약품 제외)');
const partialClassified=structuredClone(classified);
delete partialClassified.records['000100'];
partialClassified.observed_industry_codes=99;
partialClassified.not_yet_attempted=1;
const partialModel={date:'2026-10-22',marketEligible:100,rows:[
  {r:{code:'000001',name:'present',market:'KOSPI'}},
  {r:{code:'000100',name:'pending',market:'KOSPI'}}
]};
const partialResult=unified.applyIndustryReference(partialModel,partialClassified,null);
assert.equal(partialResult.mapped,1);
assert.equal(partialResult.missing,1);
assert.ok(unified.sectorEvidenceMarkup(partialModel.rows[0].r).includes('화학제품'));
assert.ok(unified.sectorEvidenceMarkup(partialModel.rows[1].r).includes('업종 미확인'));
assert.equal(partialModel.rows[1].r.v3_sector_research,null);
const corruptPartial=structuredClone(partialClassified);
corruptPartial.not_yet_attempted=0;
assert.equal(unified.applyIndustryReference(partialModel,corruptPartial,null),null);
corruptPartial.not_yet_attempted=1;
corruptPartial.records['999998']=structuredClone(corruptPartial.records['000001']);
assert.equal(unified.applyIndustryReference(partialModel,corruptPartial,null),null);
assert.equal(unified.industryPriceEvidenceView(
 industryPriceSummary,'2026-10-21',100),null);
const forgedIndustryPrice=structuredClone(industryPriceSummary);
forgedIndustryPrice.groups[0].official_industry_15_points=3;
assert.equal(unified.industryPriceEvidenceView(
 forgedIndustryPrice,'2026-10-22',100),null);
const contaminatedIndustryPrice=structuredClone(industryPriceSummary);
contaminatedIndustryPrice.groups[0].current_dart_industry_prefix_2='<img>';
assert.equal(unified.industryPriceEvidenceView(
 contaminatedIndustryPrice,'2026-10-22',100),null);

const dayBeforeIndustry=new Date(officialIndustrySample.asof+'T00:00:00Z');
dayBeforeIndustry.setUTCDate(dayBeforeIndustry.getUTCDate()-1);
assert.equal(unified.industryEvidenceView(
 officialIndustrySample,dayBeforeIndustry.toISOString().slice(0,10)),null,
 'industry evidence must reject different source dates, not the actual live asof');
assert.equal(unified.industryEvidenceView(
 {...officialIndustrySample,sector_15_points_earned_issuer_count:1},
 officialIndustrySample.asof),null);
const mutated=structuredClone(officialIndustrySample);
mutated.groups[0].group_15point_investment_score=3;
assert.equal(unified.industryEvidenceView(mutated,mutated.asof),null);
const spoof=structuredClone(officialIndustrySample);
spoof.groups[0].dart_industry_code_prefix_2='<img onerror=alert(1)>';
assert.equal(unified.industryEvidenceView(spoof,spoof.asof),null);
// A fully audited real group may legitimately have an observed zero.
// Never render it as "no data"; only missing remains a dash.
const sample=structuredClone(officialIndustrySample);
const sampleRow=sample.groups.find(g=>g.issuer_year_pair_observed>=3);
assert.ok(sampleRow);
sampleRow.observed_earnings_improving_issuer_ratio_sample_only=0;
sampleRow.improvement_breadth_lower_bound_known_classified_only=0;
sampleRow.improvement_breadth_upper_bound_known_classified_only=0;
sampleRow.classified_sample_earnings_coverage_ratio=
  sampleRow.issuer_year_pair_observed/sampleRow.current_classified_issuers;
assert.ok(unified.industryEvidenceView(sample,sample.asof)
 .html.includes('0.0%'));
// A weekly group is evidence replay, NOT full verification or a fresh API response.
assert.equal(unified.weeklyCoverageText(null,'2026-10-20'),'');
const weekly={schema:'v3-seven-day-research-coverage-0.1',
 market_asof:'2026-10-19',run_kst:'2026-10-20',cycle_start:'2026-10-20',
 listed_total:2497,processed_this_cycle:357,unprocessed_this_cycle:2140,
 cohort_counts:[357,357,357,357,357,356,356],
 source_collection_calls:0,verified_full_six_pillar_issuer_count:0,
 source_reference_counts_this_cycle:{technical_parts:321}};
assert.ok(unified.weeklyCoverageText(weekly,'2026-10-20')
 .includes('357/2497종목'));
assert.ok(unified.weeklyCoverageText(weekly,'2026-10-20')
 .includes('기존 원본 재계산'));
assert.equal(unified.weeklyCoverageText({...weekly,source_collection_calls:6},
 '2026-10-20'),'');
assert.equal(unified.weeklyCoverageText({...weekly,processed_this_cycle:400},
 '2026-10-20'),'');
// Genuine FCF source receipts show counts only, never a synthetic 15pt rank.
const rawFCF={schema:'v3-actual-dart-fcf-raw-feature-and-peer-preview-0.1',
 asof:'2026-10-20',listed_total:2497,
 source_same_filing_scope_receipt_checked:true,
 hist_PIT_verified:false,four_year_financial15_complete:false,
 valuation15_complete:false,joined_to_main_v3_ranking:false,
 buy_recommendations_authorized:false,six_pillar_confirmed_100pt:null,
 minimum_same_market_peers:30,financial_fcf_weight_available_max:4,
 valuation_fcf_weight_available_max:5,
 real_fcf_assets_three_year_raw_issuer_count:24,
 real_latest_fcf_yield_raw_issuer_count:33,
 financial_fcf4_research_candidate_issuer_count:0,
 valuation_fcf5_research_candidate_issuer_count:0,rows:[]};
assert.ok(unified.actualCashflowCoverageText(rawFCF,'2026-10-20',2497)
 .includes('실제 FCF 3년 자료 24종목'));
assert.ok(unified.actualCashflowCoverageText(rawFCF,'2026-10-20',2497)
 .includes('4점 잠정계산 0종목'));
assert.equal(unified.actualCashflowCoverageText(rawFCF,'2026-10-21',2497),'');
assert.equal(unified.actualCashflowCoverageText(rawFCF,'2026-10-20',2496),'');
assert.equal(unified.actualCashflowCoverageText(
 {...rawFCF,buy_recommendations_authorized:true},'2026-10-20',2497),'');
assert.equal(unified.actualCashflowCoverageText(
 {...rawFCF,financial_fcf4_research_candidate_issuer_count:25},
 '2026-10-20',2497),'');
assert.equal(unified.actualCashflowCoverageText(
 {...rawFCF,hist_PIT_verified:true},'2026-10-20',2497),'');
assert.ok(source.includes("'v3-dart-fcf-research-preview.json'")&&
 source.includes('actualCashflowCoverageText(actualCashflowCoverage,model.date,model.marketEligible)'));
// Four-year DART source is read by primary V3; reference CAGR/margin
// remains informational until revision/PIT and certified 20+20 scoring.
const fourRecords=[2022,2023,2024,2025].map(yr=>({
 year:yr,fs_div:'CFS',currency:'KRW',
 receipt_id:String(yr+1)+'0318001162',values:{revenue:1000+yr}
}));
const annualFour={schema:'v3-four-year-dart-financial-evidence-0.1',
 asof:'2026-10-19',listed_total:2497,pilot_issuer_count:1,
 four_years_all_financial_pillars_certified:false,full_v3_ready:false,
 raw_account_rows_stored:false,confirmed_six_pillar_ranks:null,
 records:[{code:'005930',v3_full100_investable_score:null,
 financial15_confirmed_points:null,valuation15_confirmed_points:null,
 four_year_financial_pit_authenticated:false,
 historical_revisions_authenticated:false,buy_certified:false,
 same_scope_four_years:true,accounting_scope:'CFS',
 reports:fourRecords,annual_revenue_cagr3_reference_pct:12.3,
 three_year_operating_margin_mean_reference_pct:9.2,
 fcf_assets_reference_pct:null,net_debt_equity_reference_pct:null,
 valuation_official_pbr:null}]};
const dated=legacy.observedFourYearEvidence(annualFour,'2026-10-20',2497);
assert.equal(dated.get('005930').cagr,12.3);
assert.equal(dated.get('005930').margin,9.2);
assert.equal(dated.get('005930').authenticated,false);
assert.equal(legacy.observedFourYearEvidence(
 {...annualFour,asof:'2026-10-21'},'2026-10-20',2497).size,0,
 'future source date cannot be used');
assert.equal(legacy.observedFourYearEvidence(
 annualFour,'2026-11-25',2497).size,0,'stale fiscal source must expire');
assert.ok(source.includes('v3-dart-four-year-reference.json')&&
 source.includes('core.prepare(...responses.slice(0,6),responses[8])'),
 'primary workspace must ingest separate four-year DART evidence');
assert.ok(source.includes('4개년 연간공시 연구 참고')&&
 source.includes('공시 정정·시점(PIT) 검증 전으로 재무 20점과 가치 20점은 정식 투자점수 미확정'),
 'four-year metrics cannot silently become a certified 30 point ranking');
assert.equal(Object.values(unified.WEIGHTS).reduce((a,b)=>a+b,0),100);
assert.deepEqual(unified.WEIGHTS,
 {volume:20,technical:25,financial:20,valuation:20,momentum:15});
assert.equal(unified.PILLARS[0][0],'volume');
assert.equal(unified.PILLARS[0][1],'거래량·OBV');
assert.deepEqual(unified.VOLUME_COMPONENTS.map(([label,w])=>w),[6,6,4,4]);
assert.ok(source.includes("v3-volume-obv-observed.json"));
assert.ok(source.includes("applyObservedVolume(model,responses[13],marketDigest)"));
assert.ok(source.includes('data-pillar="\'+esc(p.key)'));
assert.ok(source.includes('거래량·OBV /20'));
assert.ok(css.includes('.u-scoresix span[data-pillar="volume"] small'));
assert.equal(unified.validDate('2026-02-30'),false,'calendar rollover is invalid');
assert.deepEqual(unified.marketFreshness('2026-10-20',new Date('2026-10-19T15:10:00Z')),
 {status:'current',calendarDays:0},'KST midnight boundary');
assert.deepEqual(unified.marketFreshness('2026-10-19',new Date('2026-10-19T15:10:00Z')),
 {status:'current',calendarDays:1});
assert.deepEqual(unified.marketFreshness('2026-10-19',new Date('2026-10-26T00:00:00Z')),
 {status:'stale',calendarDays:7});
assert.deepEqual(unified.marketFreshness('2026-10-21',new Date('2026-10-20T00:00:00Z')),
 {status:'future',calendarDays:-1});
assert.ok(html.includes('id="unifiedApp"'));
assert.ok(html.includes('<details class="u-intro" id="marketSummary">'),
 'market observation details must be collapsed on initial mobile load');
assert.ok(!html.includes('<details class="u-intro" id="marketSummary" open'),
 'default market observation must be closed');
assert.ok(html.includes('<details class="u-extra-filters" id="advancedFilters">'),
 'oversized search filter area must be optional, not fixed');
assert.ok(html.indexOf('id="stockSearch"')<html.indexOf('id="tabs"'),
 'global ticker search must be above secondary chart and RSI tabs');
assert.ok(source.includes("if(search)return"),'search must bypass TOP100 and tab scopes');
assert.ok(source.includes("미검증"),'avoid showing dash-only factors without explanation');
assert.ok(source.includes("p.available+'/'+p.max"),'each domain must show its approved maximum');
assert.ok(html.includes('id="top100Only"'),'one-tap top 100 filter required');
assert.ok(html.includes('id="compareForm"')&&entry.includes('id="compareForm"'),
 'both public routes must expose two-stock compare controls');
for(const page of [html,entry]){
 assert.ok(page.includes('id="compareCodeA"')&&page.includes('id="compareCodeB"')&&
  page.includes('id="compareRun"')&&page.includes('id="compareReset"')&&
  page.includes('id="compareResults"'),'compare form, reset, results, and two inputs required');
}
assert.ok(css.includes('.u-compare-cards')&&css.includes('.u-compare-overflow'),
 'two-stock comparison must fit desktop and horizontally scroll only the table on mobile');
assert.ok(source.includes('동일한 종목은 비교할 수 없습니다')&&
 source.includes('관측 기준일과 5영역 확보 배점')&&source.includes('공시 효력시점'),
 'compare research must state missingness and source certification limitations');
assert.ok(html.includes('id="personalRank"')&&entry.includes('id="personalRank"'),
 'personal research 100-point normalization must be accessible on both routes');
assert.ok(html.includes('<option value="personal">개인 연구용 100점 환산순</option>')&&
 entry.includes('<option value="personal">개인 연구용 100점 환산순</option>'),
 'sort controls must distinguish normalized personal beta score');
assert.ok(css.includes('#personalRank[aria-pressed=true]')&&css.includes('.u-personal100'),
 'personal research chip and ranking toggle must have visible CSS treatment');
assert.ok(source.includes('v3-dart-cashflow-issuer-evidence.json')&&
 css.includes('.u-fcf-issuer-years'),
 'lightweight per-year official DART account statuses must be loaded and styled');
assert.ok(source.includes('fcfEvidenceMarkup(r)')&&css.includes('.u-fcf-stock-status'),
 'per-stock FCF evidence must be visible on the selected detail card');
assert.equal(unified.fcfEvidenceStatus({price_date:'2026-10-20',market:'KOSPI'}).state,
 'not_linked','missing FCF preview is unknown, not a zero');
const missingFcfMarkup=unified.fcfEvidenceMarkup({price_date:'2026-10-20',market:'KOSPI'});
assert.ok(missingFcfMarkup.includes('원천 미연결')&&
 missingFcfMarkup.includes('FCF가 0원이라는 뜻이 아닙니다')&&
 missingFcfMarkup.includes('개별 공시 원장'),
 'stock-specific account causes must not be guessed from aggregate gap counts');
assert.ok(source.includes('개인 연구용 100점 환산 · 미인증'),
 'normalized values must never masquerade as a certified investment score');
assert.ok(html.includes('id="obvLagOnly"')&&entry.includes('id="obvLagOnly"'),
 'both screener entry routes must expose one-tap OBV price-lag research filter');
assert.ok(html.includes('id="coverageGroup"')&&entry.includes('id="coverageGroup"'),
 'both entry routes must offer explicit observed five-pillar coverage grouping');
for(const page of [html,entry]){
 assert.ok(page.includes('workspace.js?v=v30b-20261120-close-digest')&&
  page.includes('workspace.css?v=v30b-20261118-stock-detail-dialog')&&
  page.includes('v3-live-progress.js?v=v30b-20261112-krx-cause-unproven')&&
  page.includes('v3-trading-status.js')&&page.includes('id="tradeStatusNote"'),
  'each deployed route must pin its independently versioned JS and CSS assets');
}
assert.ok(source.includes("status==='reference_only'")&&
 source.includes("status==='reference_only'?'neutral_research_only'"),
 'new stop-reference-only CSV must reconcile without discarding financial evidence');
assert.ok(entry.includes('현재 점수 CSV')&&html.includes('시총 보정 점수 CSV (손절은 참고만)'),
 'live route exposes current score export; research route retains its historical export');
assert.ok(css.includes('.u-ma-cross-note'), 'mobile MA crossing evidence needs a separate readable line');
assert.ok(css.includes('.u-score-row-explain .u-parts>div.u-factor-unverified')&&
 css.includes('background:#fff5f6;color:#244258')&&
 css.includes('.u-score-row-explain .u-parts>div.u-factor-unverified>b{color:#1b435a}'),
 'expanded volume factor evidence must use legible text on its light card');
assert.ok(css.includes('#coverageGroup:focus-visible'),
 'coverage selector must remain accessible on mobile and keyboard');
assert.ok(css.includes('#obvLagOnly[aria-pressed=true]')&&css.includes('.u-obv-lag'),
 'active filter and observational candidate chip must be visibly styled');
assert.ok(html.includes('<option value="ops" selected>신규 잠정 운영점수 R1</option>'),
 'default selection must explicitly show the personal stability overlay');
assert.ok(source.includes("sort='ops'"),'default rank must use displayed stability score');
assert.ok(css.includes('dialog.u-detail[open]')&&css.includes('.u-stock{')&&css.includes('.u-scoresix'),
 'compact ranking style and existing deep factor evidence styles must coexist');
assert.ok(css.includes('.u-scoresix span.u-total-factor')&&
 css.includes('box-shadow:inset 0 0 0 1.5px #e66a72'),
 'each unverified factor card should have a red inner outline');
assert.ok(source.includes('shownComposite.pillars.map')&&
 source.includes("p.available===0||p.candidate===null?'—':p.candidate.toFixed(1)"),
 'calculated provisional research candidates remain visible');
assert.ok(source.includes('researchComposite(r)')&&
 source.includes('산출 가능 배점'),
 'V3 score coverage must accompany any available research sum');
assert.ok(source.includes('잠정 합계')&&source.includes('미검증'),
 'do not treat research aggregate as a verified investment decision');
assert.equal((html.match(/id="stockSearch"/g)||[]).length,1);
for(const s of ['id="stockList"','id="detail"','id="market"','id="sort"',
 'id="tabs"','id="saferOnly"','id="reload"','id="statV3"',
 '시장 · 정렬 · 손절 위험 상세 설정','V3 잠정점수 산출 종목','차트 패턴'])
 assert.ok(html.includes(s),'single screen missing '+s);
assert.ok(html.includes('workspace.js')&&html.includes('v3-ranking.js'));
assert.ok(entry.includes('id="unifiedApp"')&&entry.includes('workspace.js'),
 'homepage itself must serve unified V3 without a redirect');
assert.ok(!entry.includes('http-equiv="refresh"'),'avoid legacy intermediate page or double navigation');
assert.ok(backup.includes('통합 스크리너로 돌아가기'),'archived previous UI must be available');
assert.ok(!backup.includes('http-equiv="refresh"'),'old research UI should not auto-redirect');
assert.ok(ranking.includes("if(root.document.getElementById('rankStatus'))init();"),
 'legacy beta mounting cannot crash the new unified main app');
assert.ok(css.includes('@media(max-width:860px)')&&css.includes('@media(max-width:480px)'),
 'mobile stacked research UI is required');
assert.ok(html.includes("script-src 'self'")&&html.includes("connect-src 'self'"),
 'CSP must disallow untrusted JS/data imports');
assert.ok(source.includes('six_pillar_full_candidate_only')===false,
 'never build a full v3 investment ranking in a front-end shortcut');
assert.ok(!source.includes('localStorage')&&!source.includes('github_token'),
 'UI must not require credentials or persistent private trade settings');

const shape={
 schema:'v3-pattern-first-daily-research-0.1',status:'heuristic_unverified',
 timeframe:'daily',asof:'2026-10-20',completed_week_only:undefined,
 rsi14:44,rsi30_cross_recent:true,rsi_bullish_divergence_recent:true,
 patterns:[{type:'bull_flag',stage:'forming'}],
 pattern_geometry:{status:'heuristic_unvalidated',
  falling_wedge_candidate:false,inverse_head_shoulders_breakout_candidate:false,
  triangle_candidate:false,post_rise_consolidation_candidate:false},
 scoring_allowed:false,buy_signal:false,official_regular_session_verified:false
};
const row={
 code:'005930',name:'샘플회사',market:'KOSPI',
 price:100,stop_line:91,stop_pct:-9,score:70,coverage_pct:70,
 price20:1,price60:-7,risk_flags:[],price_date:'2026-10-20',
 patterns:[],obv_rising:false,divergence:false,phase:'조정 중',
 pattern_research:shape,
 pattern_weekly_research:{...shape,timeframe:'weekly',asof:'2026-10-16',
  completed_week_only:true,rsi30_cross_recent:false,rsi_bullish_divergence_recent:false,
  patterns:[{type:'double_bottom',stage:'breakout_observed'}]},
 v3_pattern_integrated:{schema:'v3-pattern-within-six-pillars-research-0.4',
  asof:'2026-10-20',technical_maximum:25,
  technical_research_candidate:22.8,investable_score:null,
  buy_certified:false,v3_release_ready:false}
};
assert.ok(unified.validPattern(row,'daily'));
assert.ok(unified.validPattern(row,'weekly'));
assert.ok(unified.evidence(row,'daily').some(x=>x.label==='Bull Flag'));
assert.ok(unified.evidence(row,'weekly').some(x=>x.label==='더블바텀'));
assert.ok(unified.evidence(row,'daily').some(x=>x.label==='RSI 30 재돌파'));
assert.ok(unified.evidence(row,'daily').some(x=>x.label==='RSI 상승다이버전스'));
assert.equal(unified.technicalCandidate(row),22.8);
assert.deepEqual(unified.pillarState(row).map(x=>x.candidate),
 [null,22.8,null,null,null]);
// Current five-area total is 100. Industry has no hidden 15-point allocation.
assert.equal(Object.values(unified.WEIGHTS).reduce((a,b)=>a+b,0),100);
assert.equal(unified.INDUSTRY_COMPONENTS,undefined);
assert.equal(unified.industryParts,undefined);
assert.equal(unified.researchComposite(row).pillars.length,5);
assert.equal(unified.personalHundredFromComposite({earned:60.3,available:89,observedPillars:5}),67.8,
 'available provisional points must be normalized to 100, preserving one decimal');
assert.equal(unified.personalHundredFromComposite({earned:84,available:100,observedPillars:5}),84);
for(const incomplete of [
 {earned:null,available:100,observedPillars:5},
 {earned:60,available:74,observedPillars:5},
 {earned:60,available:90,observedPillars:4},
 {earned:101,available:100,observedPillars:5},
 {earned:Infinity,available:100,observedPillars:5},
]){
 assert.equal(unified.personalHundredFromComposite(incomplete),null,
  'missing pillars, insufficient coverage, out-of-range and invalid values cannot produce a personal score');
}
assert.equal(unified.personalHundred(row),null,
 'missing research observation must not silently normalize to zero');
assert.ok(source.includes('소속 업종 · 시장 대비 20·60·120일 상대강도'));
assert.ok(!Object.prototype.hasOwnProperty.call(unified.WEIGHTS,'industry'),
 'legacy 15-point industry research is not a sixth scored factor');
assert.equal(typeof unified.fiveAreaResearchView,'undefined');
const missingVolume=unified.pillarState(row)[0];
assert.equal(missingVolume.label,'거래량·OBV');
assert.equal(missingVolume.max,20);
assert.equal(missingVolume.candidate,null);
assert.equal(missingVolume.available,0);
assert.ok(unified.volumeStatus(missingVolume).includes('결측은 0점이 아닙니다'));
const volumeRow={asof:'2026-10-20',market:'KOSPI',observed_points:13,
 observed_available_max:16,unobserved_max:4,
 subpoints:{sustained_volume:3,ma20_ma60_cross_near_ma240:6,
            obv_price_not_reflected:4,post_spike_absorption:null},
 risk_flags:[],source_history_adjusted_verified:false,
 source_exchange_regular_only_verified:false,
 foreign_institutional_net_buy_inferred:false,
 investable_score_certified:false,trading_signal_authorized:false};
const withVolume={...row,v3_volume_observed:volumeRow};
assert.deepEqual(unified.observedVolumeEvidence(withVolume),
 {earned:13,available:16,fullyObserved:false});
assert.match(unified.scorePillarExplanation(
 {key:'volume',max:20,candidate:13,available:16},withVolume),
 /거래량 급증 후 매물 소화/);
// The scorecard adds a separately verified-to-contract 121-session path4.
// The old UI hid it, so 8.3/20 incorrectly looked like 0.3+0+4+missing.
const pathReceipt={
 schema:'v3-unscored-price-path-evidence-0.1',asof:'2026-10-20',
 path_window_trading_sessions:121,up_close_days20:10,
 positive_nonoverlapping_five_interval_blocks60:8,
 prior60_close_change_pct:-2.44,recent60_close_change_pct:-2.35,
 complete_post_spike_events_evaluated:1,
 post_spike_price_hold_with_volume_easing_events:1,
 raw_ohlcv_exported:false,source_regular_session_verified:false,
 corporate_actions_adjusted_verified:false,market_index_path_verified:false,
 new_v3_available_points:0,investment_score_certified:false,
 interpretation:'unscored_dated_source_observation_only'
};
const shownVolume={...row,v3_volume_observed:{...volumeRow,
 observed_points:4.3,subpoints:{...volumeRow.subpoints,sustained_volume:0.3,
 ma20_ma60_cross_near_ma240:0}},v3_unscored_path_observations:pathReceipt};
assert.deepEqual(unified.volumeFactorEvidence(shownVolume),
 {earned:8.3,available:20,path:{earned:4,available:4,asof:row.price_date},
  asof:row.price_date});
const shownPillar=unified.pillarState(shownVolume)[0];
assert.equal(shownPillar.candidate,8.3);
assert.equal(shownPillar.available,20);
assert.match(unified.volumeParts(shownVolume,shownPillar),
 /거래량 급증 후 매물 소화<\/span><b>4\.0 \/ 4/);
assert.match(unified.volumeParts(shownVolume,shownPillar),
 /세부 관측 합계 8\.3\/20점/);
assert.doesNotMatch(unified.volumeParts(shownVolume,shownPillar),
 /기준일이 다른 점수는 더하지 않습니다/);
// A zero-point absorption with valid history is still an observed 4pt budget.
const noAbsorption={...shownVolume,v3_unscored_path_observations:{...pathReceipt,
 post_spike_price_hold_with_volume_easing_events:0}};
assert.equal(unified.volumeFactorEvidence(noAbsorption).earned,4.3);
assert.equal(unified.volumeFactorEvidence(noAbsorption).available,20);
assert.match(unified.volumeParts(noAbsorption),/거래량 급증 후 매물 소화<\/span><b>0\.0 \/ 4/);
for(const bad of [{asof:'2026-10-19'},{source_regular_session_verified:true},
 {new_v3_available_points:4},{post_spike_price_hold_with_volume_easing_events:2},
 {path_window_trading_sessions:120},{unknown_field:'unsupported'}]){
 const malformed={...shownVolume,v3_unscored_path_observations:{...pathReceipt,...bad}};
 assert.equal(unified.volumePathEvidence(malformed),null);
 assert.equal(unified.pillarState(malformed)[0].available,16);
 assert.match(unified.volumeParts(malformed),/거래량 급증 후 매물 소화<\/span><b>— \/ 4/);
}
// Broader prior ledger evidence is not overwritten by a narrower new source.
// Show both dates/denominators explicitly, never invent the omitted points.
const priorVolume={...shownVolume,v3_unscored_path_observations:null,
 v3_last_known_factors:{volume:{asof:'2026-10-16',available:20,
 points:8.3,source:'current_close_replay'}}};
const priorPillar=unified.pillarState(priorVolume)[0];
assert.equal(priorPillar.candidate,8.3);
assert.equal(priorPillar.available,20);
assert.equal(priorPillar.carried,true);
assert.match(unified.volumeParts(priorVolume,priorPillar),
 /기준일이 다른 점수는 더하지 않습니다/);
assert.match(unified.volumeParts(priorVolume,priorPillar),/세부 관측 합계 4\.3\/16점/);
const staleMoney={...shownVolume,v3_volume_observed:{...shownVolume.v3_volume_observed,
 sustained_participation_source:{model:'actual-money-disjoint-d4-w5-persistence-concentration-v1',
 daily_asof:'2026-10-16',weekly_session_end:'2026-10-19',
 earliest_asof:'2026-10-16',computed_asof:'2026-10-20',
 actual_acc_trdval:true,calendar_week_grouping:true,single_day_points:0,
 retained_prior_source:false,certified:false}}};
assert.equal(unified.pillarState(staleMoney)[0].asof,'2026-10-16',
 'a same-day computed score must keep its earliest actual-money source day');

// Actual money replaces only the sustained six-point factor, with honest source dates.
{
 const coverage={schema:'v3-personal-actual-money-coverage-summary-0.1',
  source_schema:'v3-personal-actual-money-participation-six-0.1',
  model:'actual-money-disjoint-d4-w5-persistence-concentration-v1',
  asof:'2026-11-04',listed_total:5,eligible_issuers:4,
  investment_score_certified:false,original_amounts_or_bars_published:false,
  coverage_gap_diagnostic:{full_fresh_evidence_issuers:3,fresh_unscored_issuers:2,
   reason_pair_counts:{incomplete_periods__incomplete_periods:1,
    complete__zero_baseline:1},
   incomplete_periods_do_not_prove_recent_listing:true,
   zero_baseline_is_unavailable_not_zero_points:true,
   issuer_amounts_or_coverage_timeseries_published:false},
  comparison_window_coverage:{
   daily_comparison_eligible_issuers:{'20':5,'60':5,'120':4,'240':4},
   weekly_comparison_eligible_issuers:{'5':5,'10':5,'20':4,'60':3,'120':3},
   complete_window_is_not_full_six_point_eligibility:true,
   issuer_window_flags_or_amounts_published:false}};
 const gap=unified.actualMoneyGapText(coverage,'2026-11-04',5);
 assert.match(gap,/완전 관측 3종목 \/ 미산출 2종목/);
 assert.match(gap,/일봉 연속기간 미확보 1/);
 assert.match(gap,/주봉 연속기간 미확보 1/);
 assert.match(gap,/비교 불가 1종목/);
 assert.match(gap,/원인별 중복 가능/);
 assert.match(gap,/주봉 실제 거래대금 비교 가능 5주 5 \/ 20주 4 \/ 120주 3종목/);
 assert.match(gap,/기간별 부분 관측/);
 assert.doesNotMatch(gap,/신규상장 확정/);
 for(const changed of [{asof:'2026-11-03'},{listed_total:6},
  {coverage_gap_diagnostic:{...coverage.coverage_gap_diagnostic,fresh_unscored_issuers:3}},
  {coverage_gap_diagnostic:{...coverage.coverage_gap_diagnostic,
   reason_pair_counts:{complete__complete:2}}},
  {coverage_gap_diagnostic:{...coverage.coverage_gap_diagnostic,
   issuer_amounts_or_coverage_timeseries_published:true}},
  {comparison_window_coverage:{...coverage.comparison_window_coverage,
   weekly_comparison_eligible_issuers:{...coverage.comparison_window_coverage.weekly_comparison_eligible_issuers,'120':2}}},
  {comparison_window_coverage:{...coverage.comparison_window_coverage,
   issuer_window_flags_or_amounts_published:true}}]){
  assert.equal(unified.actualMoneyGapText({...coverage,...changed},'2026-11-04',5),'');
 }
 assert.ok(source.includes("'v3-actual-money-coverage-summary.json'"));
 assert.ok(source.includes('actualMoneyCoverage=responses[21]'));
 assert.ok(source.includes('actualMoneyGapText(actualMoneyCoverage,model.date,model.marketEligible)'));
 const money={...volumeRow,sustained_participation_source:{
  model:'actual-money-disjoint-d4-w5-persistence-concentration-v1',
  daily_asof:'2026-10-20',weekly_session_end:'2026-10-16',
  actual_acc_trdval:true,calendar_week_grouping:true,single_day_points:0,
  retained_prior_source:false,certified:false}};
 const company={...row,v3_volume_observed:money};
 assert.equal(unified.observedVolumeEvidence(company).earned,13);
 assert.match(unified.volumeParts(company),/다중기간 실제 거래대금/);
 assert.match(unified.volumeParts(company),/20·60·120·240일/);
 assert.match(unified.volumeParts(company),/120주/);
 assert.match(unified.volumeParts(company),/2026-10-16/);
 assert.doesNotMatch(unified.volumeParts(company),/최근20일\/이전40일 거래량/);
 assert.match(unified.sustainedParticipationNote(company),/실제 거래대금 20·60·120·240일/);
 assert.match(unified.sustainedParticipationNote(company),/일 2026-10-20 · 주 2026-10-16/);
 assert.match(unified.sustainedParticipationNote(company),/정규장 원천 미인증/);
 assert.match(unified.sustainedParticipationNote(withVolume),/기존 거래량\(주식수\) 비율 잠정 대체/);
 assert.match(unified.sustainedParticipationNote(row),/지속참여 6점 자료 미확보/);
 const invalidMoney={...row,v3_volume_observed:{...money,
  sustained_participation_source:{...money.sustained_participation_source,certified:true}}};
 assert.match(unified.sustainedParticipationNote(invalidMoney),/자료 미확보/);
 assert.doesNotMatch(unified.volumeParts(invalidMoney),/다중기간 실제 거래대금/);
 assert.doesNotMatch(source,/과거 실제 거래대금 20·60·120·240일 및 5·10·20·60·120주 비교 자료는 미확보 상태/);
 assert.doesNotMatch(source,/기간별 실제 거래대금 20·60·120·240일\/5·10·20·60·120주 검증 전 미반영/);
 assert.doesNotMatch(source,/EPS 성장성·지속성은 아직 미수집/);
 assert.match(source,/actualMoneyCount\+/);
 assert.match(source,/validEPSValuation\(r\.v3_personal_valuation,r\)\?/);
 assert.match(source,/개인 연구용 가치20 · 실제 보고 EPS 개편 적용/);
 assert.match(source,/기존 잠정 가치20 배점 유지/);
 for(const changed of [{single_day_points:1},{certified:true},{daily_asof:'2027-01-01'},
                       {retained_prior_source:true},{calendar_week_grouping:false}]){
  assert.equal(unified.observedVolumeEvidence({...row,v3_volume_observed:{...money,
   sustained_participation_source:{...money.sustained_participation_source,...changed}}}),null);
 }
 const independent={...money,sustained_participation_source:{...money.sustained_participation_source,
  daily_asof:'2026-10-16',weekly_session_end:'2026-10-19',
  earliest_asof:'2026-10-16',computed_asof:'2026-10-20',retained_prior_source:false}};
 assert.equal(unified.observedVolumeEvidence({...row,v3_volume_observed:independent}).earned,13);
 for(const invalid of [{computed_asof:'2026-10-21'},{earliest_asof:'2026-10-19'},
                       {computed_asof:'2026-10-18'}]){
  assert.equal(unified.observedVolumeEvidence({...row,v3_volume_observed:{...independent,
   sustained_participation_source:{...independent.sustained_participation_source,...invalid}}}),null);
 }
 const retained={...money,sustained_participation_source:{...money.sustained_participation_source,
  daily_asof:'2026-10-19',retained_prior_source:true}};
 assert.equal(unified.observedVolumeEvidence({...row,v3_volume_observed:retained}).earned,13);
}

const partialVolume={...volumeRow,observed_points:7,observed_available_max:10,
 unobserved_max:10,subpoints:{...volumeRow.subpoints,
  ma20_ma60_cross_near_ma240:null}};
assert.deepEqual(unified.observedVolumeEvidence({...row,v3_volume_observed:partialVolume}),
 {earned:7,available:10,fullyObserved:false},
 'missing MA240 history is unknown, not a failed cross');
const crossReceipt={
 schema:'v3-ma20-ma60-cross-near-ma240-20session-shadow-0.1',
 asof:'2026-10-20',history_sessions_used:260,recent_sessions:20,
 reference_band_pct:12,cross_point_based_on_price_ma_intersection:true,
 closing_price_band_test_used:false,source_regular_session_verified:false,
 source_corporate_action_adjusted_verified:false,certified_investment_points:null,
 qualified:true,qualifying_cross_date:'2026-10-15',
 qualifying_cross_point_vs_ma240_pct:8.25,cross_event_count:1,
 last_cross_date:'2026-10-15',last_cross_point_vs_ma240_pct:8.25
};
assert.match(unified.volumeParts({...withVolume,v3_ma240_cross_research:crossReceipt}),
 /2026-10-15 교차점 \+8\.25%/,
 'actual MA20/60 intersection distance and date must be shown to the user');
assert.doesNotMatch(unified.volumeParts(withVolume),/u-ma-cross-note/,
 'do not invent cross date when the detailed stock receipt is unavailable');
assert.doesNotMatch(unified.volumeParts({...withVolume,v3_ma240_cross_research:{
 ...crossReceipt,closing_price_band_test_used:true}}),/u-ma-cross-note/,
 'do not label stock closing-price calculations as actual MA intersections');
const zeroCross={...volumeRow,observed_points:7,
 subpoints:{...volumeRow.subpoints,ma20_ma60_cross_near_ma240:0}};
assert.match(unified.volumeParts({...row,v3_volume_observed:zeroCross,
 v3_ma240_cross_research:{...crossReceipt,qualified:false,
 qualifying_cross_date:null,qualifying_cross_point_vs_ma240_pct:null,
 cross_event_count:0,last_cross_date:null,last_cross_point_vs_ma240_pct:null}}),
 /최근 20거래일 골든크로스 미발생/);
assert.match(unified.volumeParts({...row,v3_volume_observed:zeroCross,
 v3_ma240_cross_research:{...crossReceipt,qualified:false,
 qualifying_cross_date:null,qualifying_cross_point_vs_ma240_pct:null,
 last_cross_point_vs_ma240_pct:13.12}}),
 /범위 초과.*교차점 \+13\.12%/);
assert.equal(unified.obvLagCandidate(withVolume),true,
 'only OBV/price lag determines the filter, independent of removed OBV-rise bonus');
assert.equal(unified.obvLagCandidate(row),false,
 'missing source is never a match');
assert.equal(unified.obvLagCandidate({...row,v3_volume_observed:{
 ...volumeRow,subpoints:{...volumeRow.subpoints,ma20_ma60_cross_near_ma240:0,
  obv_price_not_reflected:0},observed_points:3}}),false,
 'zero OBV/price divergence cannot qualify');
assert.equal(unified.obvLagCandidate({...row,v3_volume_observed:{
 ...volumeRow,subpoints:{...volumeRow.subpoints,obv_price_not_reflected:0},
 observed_points:9}}),false,
 'a MA cross without price lag cannot qualify OBV/price lag');
assert.equal(unified.obvLagCandidate({...row,v3_volume_observed:{
 ...volumeRow,asof:'2026-10-21'}}),false,
 'stale or future-dated OBV must fail closed');
assert.equal(unified.researchComposite(withVolume).earned,35.8);
assert.equal(unified.researchComposite(withVolume).available,41);
assert.ok(unified.volumeStatus(unified.pillarState(withVolume)[0])
 .includes('매집 증거 또는 매수 신호가 아닙니다'));
assert.ok(unified.volumeParts(withVolume).includes('매물 소화'));
assert.ok(unified.volumeParts(withVolume).includes('미확보'));
for(const malformed of [
 {...volumeRow,asof:'2026-10-21'},
 {...volumeRow,observed_points:99},
 {...volumeRow,foreign_institutional_net_buy_inferred:true},
 {...volumeRow,subpoints:{...volumeRow.subpoints,post_spike_absorption:4}},
 {...volumeRow,investable_score_certified:true}
])assert.equal(unified.observedVolumeEvidence({...row,v3_volume_observed:malformed}),null);
assert.equal(unified.pillarState({...row,score:100})[0].candidate,null,
 'old v2.2 score cannot be inserted into observed V3 volume points');
assert.equal(unified.pillarState({...row,v3_pattern_integrated:{
 ...row.v3_pattern_integrated,
 six_pillar_maximum:{volume:20,technical:25,financial:15,
                     valuation:15,industry:15,momentum:10},
 six_pillar_candidates:{volume:20,ias:20}
}})[0].candidate,null,
 'synthetic old IAS candidate cannot masquerade as actual observed volume');
assert.ok(!unified.riskState({r:row},legacy).unsafe);
assert.equal(unified.riskState({r:{...row,stop_line:60,stop_pct:-40}},legacy).unsafe,true);
assert.equal(unified.technicalCandidate({...row,v3_pattern_integrated:{
 ...row.v3_pattern_integrated,investable_score:70}}),null,
 'forged completed trade score invalidates display');
assert.equal(unified.technicalCandidate({...row,v3_pattern_integrated:{
 ...row.v3_pattern_integrated,technical_research_candidate:26}}),null);
for(const item of [
 {...row,pattern_research:{...shape,asof:'2026-10-21'}},
 {...row,pattern_research:{...shape,buy_signal:true}},
 {...row,pattern_research:{...shape,patterns:[{type:'invented',stage:'forming'}]}},
 {...row,pattern_research:{...shape,scoring_allowed:true}},
])assert.equal(unified.validPattern(item,'daily'),null,'invalid daily source must fail closed');
for(const item of [
 {...row,pattern_weekly_research:{...row.pattern_weekly_research,completed_week_only:false}},
 {...row,pattern_weekly_research:{...row.pattern_weekly_research,asof:'2026-10-23'}},
 {...row,pattern_weekly_research:{...row.pattern_weekly_research,asof:'2026-10-17'}},
 {...row,pattern_weekly_research:{...row.pattern_weekly_research,asof:'2026-10-02'}}
])assert.equal(unified.validPattern(item,'weekly'),null,'incomplete/stale/future week must fail closed');
assert.equal(unified.esc('<script>"/&'), '&lt;script&gt;&quot;/&amp;');

// Only calculable same-date research candidates can be shown, even if
// the source has not yet certified them for trading. Never insert missing=0.
const partial={...row,v3_pattern_integrated:{
 ...row.v3_pattern_integrated,
 technical_research_candidate:null,
 technical_observed_maximum:11,
 technical_parts:{
  daily_pattern:3.5,weekly_pattern:null,daily_rsi:1,weekly_rsi:null,
  weekly_ma120:null,volume_confirmation:2
 }
}};
assert.equal(unified.technicalCandidate(partial),null,
 'incomplete technical factor cannot masquerade as fully scored 25-point factor');
assert.deepEqual(unified.technicalEvidence(partial),
 {earned:6.5,available:11,fullyObserved:false});
assert.equal(unified.researchComposite(partial).earned,6.5);
assert.equal(unified.researchComposite(partial).available,11);
assert.equal(unified.researchComposite(partial).missing,89);
assert.deepEqual(unified.pillarState(partial).map(p=>p.candidate),
 [null,6.5,null,null,null]);
// Backfilled V3 values from the bounded 7-day rotation require exact date,
// same ticker, source counts, numeric parts and explicit noncertification.
const missingAdapter={...partial,v3_pattern_integrated:null};
const backedRec={
 code:missingAdapter.code,market_source_asof:'2026-10-20',
 last_recalculated_kst:'2026-10-20',available_weight:11,
 research_score_points:6.5,technical_rebuilt_from_saved_source:true,
 technical_research_backfill:partial.v3_pattern_integrated,
 six_pillar_research_score_confirmed:false
};
const backState={schema:'v3-seven-day-research-source-rotation-0.1',
 market_asof:'2026-10-20',cycle_start:'2026-10-20',run_kst:'2026-10-20',
 source_collection_calls:0,legacy_v22_score_used:false,
 v3_live_full_six_pillar_score_claimed:false,
 records:{'005930':backedRec}};
const backModel={date:'2026-10-20',rows:[{r:missingAdapter}]};
assert.equal(unified.applyRotationTechnicalBackfill(backModel,backState),1);
assert.equal(unified.researchComposite(missingAdapter).earned,6.5);
assert.equal(unified.researchComposite(missingAdapter).available,11);
assert.equal(unified.applyRotationTechnicalBackfill(backModel,backState),0,
 'proven adapter cannot be overwritten on subsequent replay');
for(const bad of [
 {...backState,market_asof:'2026-10-19'},
 {...backState,source_collection_calls:4},
 {...backState,records:{'005930':{...backedRec,research_score_points:100}}},
 {...backState,records:{'005930':{...backedRec,technical_research_backfill:{
  ...partial.v3_pattern_integrated,investable_score:99}}}},
]){
 const shadow={date:'2026-10-20',rows:[{r:{...missingAdapter,v3_pattern_integrated:null}}]};
 assert.equal(unified.applyRotationTechnicalBackfill(shadow,bad),0,
  'source/date/score mismatches must never turn into V3 user scores');
}
const momentumReference={
 schema:'v3-observed-market-momentum-8of10-research-0.1',
 asof:'2026-10-20',market:'KOSPI',momentum_maximum:15,
 momentum_parts:{relative20:3,relative60:2,positive_days20:null,
  trend_persistence60:null,reversal_breadth120:null},
 momentum_observed_maximum:8,momentum_research_candidate:5,
 peer20_count:100,peer60_count:100,
 buy_certified:false,investable_score:null,
 market_benchmark_date_independently_verified:false,
 source_unadjusted_corporate_events_verified:false,
 positive_days20_observed:false
};
const momentumDrill=unified.scorePillarExplanation(
 {key:'momentum',max:15,candidate:5,available:8},
 {price_date:'2026-10-20',market:'KOSPI',v3_momentum_research:momentumReference});
assert.match(momentumDrill,/시장 대비 20일/);
assert.match(momentumDrill,/3\.0 \/ 4/);
assert.match(momentumDrill,/그 외 상승일 비율/);
const partialMomentum={...row,v3_pattern_integrated:null};
const stateWithMomentum={...backState,records:{
 '005930':{...backedRec,technical_rebuilt_from_saved_source:false,
 technical_research_backfill:null,momentum_research_reference:momentumReference,
 momentum_research_points:5,momentum_available_weight:8}
}};
assert.equal(unified.applyRotationTechnicalBackfill(
 {date:'2026-10-20',rows:[{r:partialMomentum}]},stateWithMomentum),1);
assert.equal(unified.researchComposite(partialMomentum).earned,5);
assert.equal(unified.researchComposite(partialMomentum).available,8);
assert.equal(unified.pillarState(partialMomentum)[4].max,15);
assert.equal(unified.momentumEvidence({...partialMomentum,
 v3_momentum_research:{...momentumReference,momentum_maximum:10}}),null,
 'old ten-point maximum must not be treated as the new fifteen-point area');
assert.equal(unified.momentumEvidence({...partialMomentum,
 v3_momentum_research:{...momentumReference,
 market_benchmark_date_independently_verified:true}}),null);
assert.equal(unified.momentumEvidence({...partialMomentum,
 v3_momentum_research:{...momentumReference,peer20_count:2}}),null);
assert.equal(unified.momentumEvidence({...partialMomentum,
 v3_momentum_research:{...momentumReference,
 momentum_parts:{...momentumReference.momentum_parts,positive_days20:2}}}),null);
// A second all-listed, same-day derived-price replay can cover every
// ALREADY PRICED current issuer without recollecting KRX quotes or
// waiting seven calendar days for a weekly 357-name cohort.
const replayRecord={
 code:row.code,market:row.market,asof:row.price_date,
 technical_research_reference:partial.v3_pattern_integrated,
 momentum_research_reference:momentumReference,
 official_investment_score_certified:false,
 price_source_corporate_action_verified:false
};
const replaySource={
 schema:'v3-all-listed-current-market-price-only-technical-momentum-replay-0.1',
 asof:row.price_date,listed_total:2,priced_current_session:1,
 technical_research_issuer_count:1,momentum_research_issuer_count:1,
 at_least_one_price_factor_issuer_count:1,
 source_market_sha256:'b'.repeat(64),source_catalog_sha256:'a'.repeat(64),
 separate_source_provider_calls:0,official_ias_or_buyer_identity_inferred:false,
 corporate_action_adjusted_verified:false,historical_PIT_certified:false,
 sector_score_authentic:false,certified_100point_investment_issuers:0,
 rows:{[row.code]:replayRecord}
};
const seeded={...row,v3_pattern_integrated:null,v3_momentum_research:null};
const seededModel={date:row.price_date,marketEligible:2,rows:[{r:seeded}]};
assert.equal(unified.applyCurrentPriceReplay(seededModel,replaySource),2);
assert.equal(unified.researchComposite(seeded).available,19);
assert.ok(unified.researchComposite(seeded).earned!==null);
assert.equal(unified.pillarState(seeded)[1].available,11);
assert.equal(unified.pillarState(seeded)[4].available,8);
assert.equal(unified.pillarState(seeded)[4].max,15);
for(const forged of [
 {...replaySource,asof:'2026-10-21'},
 {...replaySource,separate_source_provider_calls:1},
 {...replaySource,technical_research_issuer_count:999},
 {...replaySource,official_ias_or_buyer_identity_inferred:true},
 {...replaySource,rows:{[row.code]:{...replayRecord,
   official_investment_score_certified:true}}},
 {...replaySource,rows:{[row.code]:{...replayRecord,
   momentum_research_reference:{...momentumReference,peer20_count:1}}}}
]){
 const other={...row,v3_pattern_integrated:null,v3_momentum_research:null};
 assert.equal(unified.applyCurrentPriceReplay({
   date:row.price_date,marketEligible:2,rows:[{r:other}]},forged),0);
 assert.equal(unified.researchComposite(other).earned,null);
}
assert.ok(source.includes("applyCurrentPriceReplay(model,responses[14])"));
assert.ok(source.includes("'v3-current-price-technical-momentum.json'"));
const missing={...row,v3_pattern_integrated:null};
assert.equal(unified.researchComposite(missing).earned,null,
 'missing factor must not appear as 0.0/100');
assert.equal(unified.researchComposite(missing).available,0);
const zero={...partial,v3_pattern_integrated:{
 ...partial.v3_pattern_integrated,
 technical_parts:{daily_pattern:0,weekly_pattern:null,daily_rsi:0,
  weekly_rsi:null,weekly_ma120:null,volume_confirmation:0}
}};
assert.equal(unified.researchComposite(zero).earned,0,
 'legitimate calculated zero stays a numeric zero');
assert.equal(unified.researchComposite(zero).available,11);
const timeMismatch={...partial,v3_pattern_integrated:{
 ...partial.v3_pattern_integrated,asof:'2026-10-19'}};
assert.equal(unified.researchComposite(timeMismatch).earned,null,
 'mismatched source date blocks numeric aggregate');
const partial3={...partial,v3_pattern_integrated:{
 ...partial.v3_pattern_integrated,
 six_pillar_maximum:unified.WEIGHTS,
 six_pillar_candidates:{volume:null,technical:null,financial:6,
   valuation:null,industry:null,momentum:4}
}};
assert.equal(unified.researchComposite(partial3).earned,6.5);
assert.equal(unified.researchComposite(partial3).available,11,
 'previously supplied momentum data cannot enter a V3 subtotal without independently checked 8-point benchmark research');
assert.equal(unified.researchComposite({...partial3,
 v3_pattern_integrated:{...partial3.v3_pattern_integrated,
 six_pillar_maximum:{...unified.WEIGHTS,financial:25}}
}).earned,6.5,'out-of-contract candidate maxima cannot inflate a total');

const highLegacy={...row,code:'000001',name:'높은 구형점수',
 score:98,v3_pattern_integrated:null,
 pattern_research:null,pattern_weekly_research:null};
const safe={r:row,q:null,watch:null,quant:false,researchCandidate:false};
const unsafe={r:highLegacy,q:null,watch:null,quant:false,researchCandidate:false};
const model={date:'2026-10-20',rows:[unsafe,safe],marketEligible:2,
 rollingBookCount:0,quantCount:0};
assert.deepEqual(unified.rankItems(model,legacy,'all').map(x=>x.r.code),
 ['005930','000001'],'V2.2 98 points cannot outrank V3 research evidence');
assert.equal(unified.rankItems(model,legacy,'all')[0].composite.earned,22.8);
assert.equal(unified.rankItems(model,legacy,'all')[1].composite.earned,null);
assert.ok(unified.rankItems(model,legacy,'all','all','','personal').every(x=>x.personal100===null),
 'personal sorting must keep missing normalized scores as unknown, never zero');
assert.equal(unified.matchCompareStock(model,'005930')?.r.name,'샘플회사');
assert.equal(unified.matchCompareStock(model,'샘플회사')?.r.code,'005930');
assert.equal(unified.matchCompareStock(model,'샘플'),null,
 'partial issuer names must not guess a different stock');
assert.equal(unified.matchCompareStock({...model,rows:[safe,{...safe,r:{...row,code:'123456'}}]},'샘플회사'),null,
 'duplicate exact issuer names must not silently resolve to arbitrary issuer');
const pair=unified.resolveComparePair(model,'샘플회사','000001');
assert.equal(pair.ok,true);
assert.equal(pair.left.r.code,'005930');
assert.equal(pair.right.r.code,'000001');
assert.equal(pair.sameDate,true);
assert.equal(pair.sameCoverage,false,
 'equal market date does not mean matching source coverage vectors');
assert.equal(unified.resolveComparePair(model,'005930','005930').reason,'same_stock');
assert.equal(unified.resolveComparePair(model,'','000001').reason,'left_required');
assert.equal(unified.resolveComparePair(model,'005930','').reason,'right_required');
assert.equal(unified.resolveComparePair(model,'999999','000001').reason,'left_not_found');
assert.equal(unified.resolveComparePair(model,'005930','999999').reason,'right_not_found');
assert.equal(unified.resolveComparePair({...model,date:'2026-10-21'},'005930','000001').sameDate,false,
 'stale or mismatched dates cannot be described as directly comparable');
const obvModel={...model,rows:[unsafe,{...safe,r:withVolume}]};
assert.deepEqual(unified.rankItems(obvModel,legacy,'all','all','','score',
 false,false,true).map(x=>x.r.code),[withVolume.code],
 'OBV quick filter must include only observed rise-and-lag rows');
assert.deepEqual(unified.rankItems(obvModel,legacy,'all','all','높은','score',
 false,false,true).map(x=>x.r.code),[highLegacy.code],
 'explicit ticker search must still bypass research filters');
const oneCoverage=unified.coverageKey(row);
assert.equal(oneCoverage.split('-').length,5);
assert.notEqual(unified.coverageVector([{available:16},{available:25},
 {available:20},{available:20},{available:8}]),
 unified.coverageVector([{available:16},{available:25},
 {available:20},{available:15},{available:13}]),
 'same total available ceiling must not hide different pillar availability');
const coverageModel={...model,rows:[safe,
 {...safe,r:{...row,code:'111111',name:'동일배점'}},unsafe]};
const common=unified.coverageGroups(coverageModel).find(x=>x.key===oneCoverage);
assert.ok(common&&common.count===2&&common.total===
 unified.researchComposite(row).available,
 'only actually observed two-or-more issuer coverage groups are selectable');
assert.deepEqual(unified.rankItems(coverageModel,legacy,'all','all','','score',
 false,false,false,oneCoverage).map(x=>x.r.code).sort(),
 ['005930','111111'],
 'all five available pillar ceilings must match the selected group');
assert.deepEqual(unified.rankItems(coverageModel,legacy,'rsi','KOSDAQ','높은',
 'score',true,true,true,oneCoverage).map(x=>x.r.code),
 [highLegacy.code],
 'direct ticker search must bypass coverage groups and other browse filters');
assert.equal(unified.rankItems(model,legacy,'patterns').length,1);
assert.equal(unified.rankItems(model,legacy,'rsi').length,1);
assert.equal(unified.rankItems(model,legacy,'quant').length,0);
assert.deepEqual(unified.rankItems(model,legacy,'all','all','높은').map(x=>x.r.code),
 ['000001']);
assert.equal(unified.summary(model,legacy).officialFullScore,0,
 'provisional sum is not a final investment ranking');
assert.equal(unified.summary(model,legacy).provisional,1);
const safeHighRisk={...row,code:'111111',name:'손절위험',stop_line:60,
 stop_pct:-40,v3_pattern_integrated:{...row.v3_pattern_integrated,
 technical_research_candidate:24}};
const risks={...model,rows:[safe,{...safe,r:safeHighRisk}]};
assert.equal(unified.rankItems(risks,legacy,'all')[0].r.code,'111111',
 'default stability sort must not prefer a narrower stop distance');
assert.equal(unified.rankItems(risks,legacy,'all','all','','score')[0].r.code,'111111',
 'the unmodified observed V3 score order remains accessible');
assert.equal(unified.rankItems(risks,legacy,'all','all','','score',true).length,1);
assert.ok(unified.rankItems(risks,legacy,'all')
 .find(x=>x.r.code==='111111').risk.unsafe);

// A 100-candidate browse filter operates ONLY on stocks with research values.
const candidates=Array.from({length:106},(_,i)=>({
 ...safe,r:{...row,code:String(i).padStart(6,'0'),name:'모의'+i,
  score:i, // old 2.2 points deliberately run in opposite direction
  v3_pattern_integrated:{...row.v3_pattern_integrated,
   technical_research_candidate:Math.round((25-i*0.1)*10)/10}}
}));
const many={...model,rows:candidates.reverse()};
const top=unified.rankItems(many,legacy,'all','all','','score',false,true);
assert.equal(top.length,100);
assert.equal(top[0].r.code,'000000');
assert.equal(top[99].r.code,'000099');
assert.equal(top[0].candidatePosition,1);
assert.equal(top[99].candidatePosition,100);
const outsideTop=many.rows[0].r;
const globalSearch=unified.rankItems(many,legacy,'rsi','KOSDAQ',
 outsideTop.code,'score',true,true);
assert.deepEqual(globalSearch.map(x=>x.r.code),[outsideTop.code],
 'search always bypasses the optional top100 and tab filter');
assert.equal(globalSearch[0].candidatePosition,106);
const noEvidence={...model,rows:[unsafe]};
assert.equal(unified.rankItems(noEvidence,legacy,'all','all','','score',false,true).length,0,
 'TOP100 does not fabricate observed stock candidates');
assert.equal(unified.rankItems(noEvidence,legacy,'all').length,1,
 'the full list retains unavailable-source tickers for direct inspection');

// Historical OpenDART BS/IS partial 8+5 points integrate into six-area UI
// only when same-market date, separately verified research provenance matches.
const funded={...row,market:'KOSPI'};
const display={date:'2026-10-20',rows:[{r:funded}]};
const bulkParts={
 schema:'v3-dart-multi-year-research-parts-0.1',
 asof:'2026-10-20',listed_total:2497,model_financial_full_points:15,
 model_valuation_full_points:15,financial_partial_max_possible:8,
 valuation_partial_max_possible:10,
 historical_PIT_certified:false,fully_verified_six_pillar_count:0,
 all_scores_provisional_unverified:true,
 rows:[{code:funded.code,market:'KOSPI',asof:'2026-10-20',
   confirmed_v3_score:null,scoring_certified:false,
   financial_candidate_points:6,financial_available_max:8,
   valuation_candidate_points:3.5,valuation_available_max:5,
   combined_provisional_points:9.5,combined_available_max:13}]
};
assert.equal(unified.applyBulkFinancialPreview(display,bulkParts),1);
assert.equal(unified.pillarState(funded)[2].candidate,6);
assert.equal(unified.pillarState(funded)[2].available,8);
assert.equal(unified.pillarState(funded)[3].candidate,3.5);
assert.equal(unified.pillarState(funded)[3].available,5);
assert.equal(unified.pillarState(funded)[0].available,0);
assert.equal(unified.researchComposite(funded).earned,32.3);
assert.equal(unified.researchComposite(funded).available,38);
// New 4+4 leverage / operating-ROA source contract is accepted only with
// bounded observed issuer counts; older published contracts remain usable.
const balanceFunded={...row,market:'KOSPI'};
const balanceDisplay={date:'2026-10-20',rows:[{r:balanceFunded}]};
const balanceParts={...bulkParts,financial_partial_max_possible:16,
 valuation_partial_max_possible:15,five_factor_financial_budget:20,
 balance_factor_peer_limitations:'KOSPI_KOSDAQ_only_not_sector_neutral_unverified_research',
 five_factor_valuation_budget:20,
 companies_with_computable_liabilities_to_assets_scores:1869,
 companies_with_computable_operating_roa_scores:1663,
 companies_with_computable_sales_to_cap_scores:2354,
 rows:[{...bulkParts.rows[0],financial_candidate_points:11.5,
   financial_available_max:16,valuation_candidate_points:9,
   valuation_available_max:15,combined_provisional_points:20.5,
   combined_available_max:31}]};
assert.equal(unified.applyBulkFinancialPreview(balanceDisplay,balanceParts),1);
assert.equal(unified.pillarState(balanceFunded)[2].available,16);
assert.equal(unified.pillarState(balanceFunded)[3].available,15);
assert.equal(unified.applyBulkFinancialPreview(balanceDisplay,
 {...balanceParts,companies_with_computable_operating_roa_scores:9999}),0);
assert.equal(unified.applyBulkFinancialPreview(balanceDisplay,
 {...balanceParts,rows:[{...balanceParts.rows[0],financial_available_max:20}]}),0);
// Actual same-filing OpenDART FCF qualifies extra 4/5 subfactor points,
// never a new full 15pt financial/valuation score or a 100pt certification.
const fcfRow={
 code:funded.code,market:funded.market,asof:'2026-10-20',
 historical_PIT_certified:false,scoring_certified:false,
 strict_receipt_scope_matched:true,
 raw_observed_financial_fcf_assets_3y_pct:3.12,
 raw_observed_valuation_fcf_yield_pct:-1.75,
 financial_fcf_assets_candidate_points:2,
 financial_fcf_assets_available_max:4,financial_fcf_peer_count:33,
 valuation_fcf_yield_candidate_points:4,
 valuation_fcf_yield_available_max:5,valuation_fcf_peer_count:35
};
const linkedEvidence=unified.fcfEvidenceStatus({...funded,v3_dart_fcf_research:fcfRow});
assert.equal(linkedEvidence.state,'matched');
assert.equal(linkedEvidence.threeYear.state,'provisional');
assert.equal(linkedEvidence.latest.state,'provisional');
assert.equal(linkedEvidence.threeYear.points,2);
assert.ok(unified.fcfEvidenceMarkup({...funded,v3_dart_fcf_research:fcfRow})
 .includes('FCF 잠정 2.0/4점'),'same-day peer-qualified FCF keeps its provisional status');
const absentThreeYear=unified.fcfEvidenceStatus({...funded,v3_dart_fcf_research:{
 ...fcfRow,raw_observed_financial_fcf_assets_3y_pct:null,
 financial_fcf_assets_candidate_points:null,financial_fcf_assets_available_max:0}});
assert.equal(absentThreeYear.threeYear.state,'not_observed');
assert.equal(absentThreeYear.latest.state,'provisional');
const shortPeer=unified.fcfEvidenceStatus({...funded,v3_dart_fcf_research:{
 ...fcfRow,financial_fcf_peer_count:22,
 financial_fcf_assets_candidate_points:null,financial_fcf_assets_available_max:0}});
assert.equal(shortPeer.threeYear.state,'insufficient_peers');
assert.ok(unified.fcfEvidenceMarkup({...funded,v3_dart_fcf_research:{
 ...fcfRow,financial_fcf_peer_count:22,
 financial_fcf_assets_candidate_points:null,financial_fcf_assets_available_max:0}})
 .includes('30개 미달'),'raw data must not disappear when only peer sample is insufficient');
assert.equal(unified.fcfEvidenceStatus({...funded,v3_dart_fcf_research:{
 ...fcfRow,asof:'2026-10-19'}}).state,'source_mismatch');
// Derivative issuer-year status is source-hash/date/partition gated. A
// missing account is never inferred from a null FCF subfactor or set to zero.
const issuerGapDigest='a'.repeat(64);
const issuerGapModel={date:'2026-10-20',marketEligible:2,rows:[
 {r:{code:'005930',market:'KOSPI',price_date:'2026-10-20'}},
 {r:{code:'000660',market:'KOSPI',price_date:'2026-10-20'}}
]};
const issuerGapReport={
 schema:'v3-listed-issuer-annual-fcf-account-availability-0.1',
 asof:'2026-10-20',listed_total:2,
 fiscal_years:[2023,2024,2025],source_cashflow_sha256:issuerGapDigest,
 records:{'005930':['CFS','X','I','V']},
 issuers_with_saved_cashflow_years:1,issuers_without_saved_cashflow_years:1,
 attempted_company_years:3,unfetched_company_year_slots:3,
 status_counts:{B:0,C:0,I:1,P:0,U:0,V:1,X:1},
 source_receipt_scope_checked:true,unobserved_not_zero:true,
 raw_amounts_or_receipt_ids_published:false,
 historical_pit_verified:false,provider_api_calls:0,trading_score_promoted:false
};
const referenceGap={asof:'2026-10-20',cashflow_snapshot_sha256:issuerGapDigest};
assert.equal(unified.applyIssuerCashflowEvidence(issuerGapModel,issuerGapReport,referenceGap),1);
// The issuer reference covers ALL listed companies (including suspended or
// unpriced); the unified screen intentionally displays only priced stocks.
const pricedSubset={date:issuerGapModel.date,marketEligible:2,
 rows:[{r:{code:'005930',market:'KOSPI',price_date:'2026-10-20'}}]};
assert.equal(unified.applyIssuerCashflowEvidence(pricedSubset,issuerGapReport,referenceGap),1,
 'a complete listed-source report must attach safely to only priced screen rows');
assert.ok(unified.issuerCashflowGapMarkup(pricedSubset.rows[0].r).includes('2024년'));

const annualGap=unified.issuerCashflowGapMarkup(issuerGapModel.rows[0].r);
assert.ok(annualGap.includes('2023년')&&annualGap.includes('CFO와 CAPEX')&&
 annualGap.includes('2024년')&&annualGap.includes('무형자산')&&
 annualGap.includes('2025년')&&annualGap.includes('접수번호 일치'),
 'actual issuer-year IFRS classifications must be explained independently');
assert.ok(unified.issuerCashflowGapMarkup(issuerGapModel.rows[1].r)
 .includes('현금흐름 원천 미수집'),'no saved source must not be labeled missing CFO');
assert.ok(unified.fcfEvidenceMarkup({...issuerGapModel.rows[0].r,
 v3_dart_fcf_research:fcfRow}).includes('연도별 공식 현금흐름 계정 확보 상태'));
for(const forged of [
 {...issuerGapReport,source_cashflow_sha256:'b'.repeat(64)},
 {...issuerGapReport,asof:'2026-10-21'},
 {...issuerGapReport,status_counts:{...issuerGapReport.status_counts,V:2}},
 {...issuerGapReport,records:{'005930':['CFS','X','Z','V']}},
 {...issuerGapReport,trading_score_promoted:true}
]){
 const clean={...issuerGapModel,rows:issuerGapModel.rows.map(x=>({r:{...x.r,
 v3_dart_fcf_issuer_gap:undefined}}))};
 assert.equal(unified.applyIssuerCashflowEvidence(clean,forged,referenceGap),0,
  'stale, altered or promoted per-year evidence cannot be accepted');
 assert.equal(clean.rows[0].r.v3_dart_fcf_issuer_gap,undefined,
  'a failed source partition must not partially mutate any stock');
}
const fcf={
 schema:'v3-actual-dart-fcf-raw-feature-and-peer-preview-0.1',
 asof:'2026-10-20',listed_total:2497,
 source_same_filing_scope_receipt_checked:true,raw_source_rows_stored:false,
 hist_PIT_verified:false,four_year_financial15_complete:false,
 valuation15_complete:false,joined_to_main_v3_ranking:false,
 buy_recommendations_authorized:false,six_pillar_confirmed_100pt:null,
 minimum_same_market_peers:30,financial_fcf_weight_available_max:4,
 valuation_fcf_weight_available_max:5,
 real_fcf_assets_three_year_raw_issuer_count:1,
 real_latest_fcf_yield_raw_issuer_count:1,
 financial_fcf4_research_candidate_issuer_count:1,
 valuation_fcf5_research_candidate_issuer_count:1,
 rows:[fcfRow]
};
display.marketEligible=2497;
assert.equal(unified.applyActualCashflowPreview(display,fcf),1);
assert.equal(unified.pillarState(funded)[2].candidate,8);
assert.equal(unified.pillarState(funded)[2].available,12);
assert.equal(unified.pillarState(funded)[3].candidate,7.5);
assert.equal(unified.pillarState(funded)[3].available,10);
assert.equal(unified.pillarState(funded)[0].candidate,null);
assert.equal(unified.researchComposite(funded).earned,38.3);
assert.equal(unified.researchComposite(funded).available,47);
assert.equal(unified.researchComposite(funded).complete,false);
assert.equal(unified.applyActualCashflowPreview(display,{
 ...fcf,asof:'2026-10-21'}),0);
assert.equal(unified.applyActualCashflowPreview(display,{
 ...fcf,rows:[fcfRow,fcfRow]}),0);
assert.equal(unified.applyActualCashflowPreview(display,{
 ...fcf,rows:[{...fcfRow,financial_fcf_assets_candidate_points:7}]}),0);
assert.equal(unified.applyActualCashflowPreview(display,{
 ...fcf,rows:[{...fcfRow,valuation_fcf_peer_count:29}]}),0);
assert.equal(unified.applyActualCashflowPreview(display,{
 ...fcf,rows:[{...fcfRow,scoring_certified:true}]}),0);
assert.equal(unified.applyActualCashflowPreview(display,{
 ...fcf,financial_fcf4_research_candidate_issuer_count:2}),0);
assert.equal(unified.applyActualCashflowPreview(display,{
 ...fcf,buy_recommendations_authorized:true}),0);
assert.ok(source.includes('applyActualCashflowPreview(model,actualCashflowCoverage)'));
// A missing factor stays null, rather than being assigned zero points.
const unobserved={...funded,v3_dart_fcf_research:{
 ...fcfRow,financial_fcf_assets_candidate_points:null,
 financial_fcf_assets_available_max:0,
 valuation_fcf_yield_candidate_points:null,
 valuation_fcf_yield_available_max:0}};
assert.equal(unified.pillarState(unobserved)[2].available,8);
assert.equal(unified.pillarState(unobserved)[3].available,5);
const forged={...bulkParts,rows:[{...bulkParts.rows[0],
  financial_candidate_points:15,financial_available_max:8}]};
assert.equal(unified.applyBulkFinancialPreview(display,forged),0,
 'overweight financial research score should be blocked');
assert.equal(unified.applyBulkFinancialPreview(display,
 {...bulkParts,asof:'2026-10-21'}),0);
assert.equal(unified.applyBulkFinancialPreview(display,
 {...bulkParts,all_scores_provisional_unverified:false}),0);
assert.equal(unified.applyBulkFinancialPreview(display,
 {...bulkParts,rows:[bulkParts.rows[0],bulkParts.rows[0]]}),0,
 'a duplicate score row should invalidate the whole import');

const savedCoverage=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-real-source-six-area-coverage.json'),'utf8'));
const actualSixText=unified.realSourceCoverageText(
 savedCoverage,savedCoverage.market_asof);
assert.ok(actualSixText.includes('6영역 계산가능 연구점수'));
assert.ok(actualSixText.includes('4영역 데이터 검증 시험군'));
assert.ok(actualSixText.includes('공식 투자자별 수급 0'));
assert.ok(actualSixText.includes(
 '재무 '+savedCoverage.six_pillar_numeric_provisional_issuer_counts.financial));
assert.equal(unified.realSourceCoverageText(
 savedCoverage,'2026-10-19'),'','old/future coverage source cannot blend into a market day');
assert.equal(unified.realSourceCoverageText(
 {...savedCoverage,six_pillar_official_complete_100pt_issuer_count:1},
 savedCoverage.market_asof),'','fabricated full V3 availability is rejected');
assert.equal(unified.realSourceCoverageText(
 {...savedCoverage,six_pillar_numeric_provisional_issuer_counts:{
  ...savedCoverage.six_pillar_numeric_provisional_issuer_counts,ias:25}},
 savedCoverage.market_asof),'','IAS cannot be inferred from other research evidence');
assert.equal(unified.realSourceCoverageText(null,savedCoverage.market_asof),'');
// All currently saved volume/OBV observations are displayed ONLY when the
// full current-listing asof, source counts, issuer markets and bounded
// non-certification are consistent. No artificial foreign net buying.
const volumeSaved=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-volume-obv-observed.json'),'utf8'));
const volumeMarketBytes=fs.readFileSync(path.join(__dirname,'../docs/data.json'));
const volumeMarketDigest=require('node:crypto').createHash('sha256').update(volumeMarketBytes).digest('hex');
const volumeActual=JSON.parse(volumeMarketBytes.toString('utf8'));
const prepared=legacy.prepare(structuredClone(volumeActual),null,null,null,null,null);
const volumeMatchesDate=volumeSaved.asof===prepared.date;
const expectedVolumeCount=volumeMatchesDate?volumeSaved.observed_volume_candidate_issuers:0;
const volumeHasCurrentDigest=volumeSaved.source_market_publication_sha256===volumeMarketDigest;
assert.equal(unified.applyObservedVolume(prepared,volumeSaved,volumeMarketDigest),
 volumeHasCurrentDigest?expectedVolumeCount:0);
// During migration the genuine saved report can predate the publication digest.
// Stamp it only in this test to exercise the linked UI before the publish job runs.
const boundVolume={...volumeSaved,source_market_publication_sha256:volumeMarketDigest};
assert.equal(unified.applyObservedVolume(prepared,boundVolume,volumeMarketDigest),expectedVolumeCount);
assert.equal(prepared.rows.some(x=>unified.pillarState(x.r)[0].available===10),
 expectedVolumeCount>0,'valid dated base retained after removing old OBV-rise six points');
const observedLagRows=unified.rankItems(prepared,legacy,'all','all','','score',
 false,false,true);
assert.ok(observedLagRows.every(x=>unified.obvLagCandidate(x.r)),
 'real saved-source filter must never include a non-observed candidate');
assert.equal(observedLagRows.length,prepared.rows.filter(x=>
 unified.obvLagCandidate(x.r)).length,
 'real saved-source OBV filter must account for all and only matched stocks');
const realCoverageGroups=unified.coverageGroups(prepared);
assert.ok(realCoverageGroups.length>0);
assert.ok(realCoverageGroups.every(g=>g.count>=2&&g.parts.length===5&&
 g.total===g.parts.reduce((a,b)=>a+b,0)));
const observedGroup=realCoverageGroups[0];
const exactCoverageRows=unified.rankItems(prepared,legacy,'all','all','','score',
 false,false,false,observedGroup.key);
assert.equal(exactCoverageRows.length,observedGroup.count,
 'saved stock data must yield the same coverage group count as the browser');
assert.ok(exactCoverageRows.every(x=>x.coverageKey===observedGroup.key));
assert.ok(prepared.rows.every(x=>unified.pillarState(x.r)[0].available<=20));
assert.ok(prepared.rows.every(x=>unified.pillarState(x.r)[0].candidate===null||
  unified.pillarState(x.r)[0].candidate<=unified.pillarState(x.r)[0].available));
if(volumeSaved.asof!==prepared.date){
 assert.ok(prepared.rows.every(x=>unified.pillarState(x.r)[0].available===0),
  'a stale volume archive supplies no current absorption budget');
}
const beforeScores=unified.summary(prepared,legacy).provisional;
assert.ok(beforeScores>=expectedVolumeCount);
const badCount={...boundVolume,observed_volume_candidate_issuers:9999};
const second=legacy.prepare(structuredClone(volumeActual),null,null,null,null,null);
assert.equal(unified.applyObservedVolume(second,boundVolume,'0'.repeat(64)),0);
assert.equal(unified.applyObservedVolume(second,boundVolume,null),0);
assert.equal(unified.applyObservedVolume(second,badCount,volumeMarketDigest),0);
assert.ok(second.rows.every(x=>unified.pillarState(x.r)[0].available===0));
const badBuyer=structuredClone(boundVolume);
const one=Object.keys(badBuyer.records)[0];
badBuyer.records[one].foreign_institutional_net_buy_inferred=true;
const third=legacy.prepare(structuredClone(volumeActual),null,null,null,null,null);
assert.equal(unified.applyObservedVolume(third,badBuyer,volumeMarketDigest),0);
assert.ok(third.rows.every(x=>unified.pillarState(x.r)[0].available===0));


const actual=JSON.parse(fs.readFileSync(path.join(__dirname,'../docs/data.json'),'utf8'));
const dailyModel=legacy.prepare(actual,null,null,null,null,null);
const actualAll=unified.rankItems(dailyModel,legacy,'all');
assert.equal(actualAll.length,dailyModel.rows.length);
assert.ok(actualAll.every(x=>x.r.score>=0&&x.r.score<=100));
assert.ok(actualAll.every(x=>x.tech===null||x.tech<=25));
assert.equal(unified.summary(dailyModel,legacy).officialFullScore,0);
// This file is now published by the zero-provider GitHub workflow. Verify
// the ACTUAL production source, not merely an invented synthetic fixture.
const livePrice=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-current-price-technical-momentum.json'),'utf8'));
const freshModel=legacy.prepare(structuredClone(actual),null,null,null,null,null);
const currentPriceAligned=livePrice.asof===freshModel.date;
if(currentPriceAligned) assert.equal(livePrice.priced_current_session,freshModel.rows.length);
assert.ok(livePrice.technical_research_issuer_count>0);
assert.ok(livePrice.momentum_research_issuer_count>0);
const priorTechnicalCount=freshModel.rows.filter(x=>unified.technicalEvidence(x.r)!==null).length;
const priorMomentumCount=freshModel.rows.filter(x=>unified.momentumEvidence(x.r)!==null).length;
const mergedPrice=unified.applyCurrentPriceReplay(freshModel,livePrice);
assert.equal(mergedPrice>0,currentPriceAligned,'only same-day price replay attaches candidates');
assert.equal(freshModel.rows.filter(x=>
 unified.momentumEvidence(x.r)!==null).length,
 currentPriceAligned?livePrice.momentum_research_issuer_count:priorMomentumCount,
 'the same-date real momentum8 evidence must be shown, not silently dropped');
assert.equal(freshModel.rows.filter(x=>
 unified.technicalEvidence(x.r)!==null).length,
 currentPriceAligned?livePrice.technical_research_issuer_count:priorTechnicalCount,
 'the real technical source must be visible on each actually observed ticker');
const freshPrior=unified.summary(freshModel,legacy).provisional;
assert.ok(freshPrior>=(currentPriceAligned?livePrice.at_least_one_price_factor_issuer_count:0));
assert.equal(unified.summary(freshModel,legacy).officialFullScore,0);
const badReal=structuredClone(livePrice);
const realKey=Object.keys(badReal.rows)[0];
badReal.rows[realKey].official_investment_score_certified=true;
const otherMarket=legacy.prepare(structuredClone(actual),null,null,null,null,null);
assert.equal(unified.applyCurrentPriceReplay(otherMarket,badReal),0,
 'tampered real record must fail close before ANY issuer gets boosted');

// Actual same-day CSV has complete real financial/value observed points.
// Reconcile every listed code and available weight before attaching ANY row.
const observedPartialSummary=JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-current-observed-all-listed-summary.json'),'utf8'));
const observedPartialCsv=fs.readFileSync(
 path.join(__dirname,'../docs/v3-current-observed-all-listed.csv'),'utf8');
assert.ok(source.includes("'v3-current-observed-all-listed-summary.json'"));
assert.ok(source.includes('v3-current-observed-all-listed.csv?v='));
assert.ok(observedPartialSummary.asof<=freshModel.date,'saved scorecard cannot be future evidence');
if(observedPartialSummary.asof===freshModel.date){
 assert.equal(observedPartialSummary.listed_total,freshModel.marketEligible);
}else{
 assert.equal(unified.fiveAreaCoverageView(observedPartialSummary,
  freshModel.date,freshModel.marketEligible),null,'stale coverage cannot become current coverage');
}
assert.ok(html.includes('id="fiveAreaCoverage"'));
assert.ok(entry.includes('id="fiveAreaCoverage"'));
assert.ok(css.includes('.u-coverage-scroll'));
const actualCoverage=unified.fiveAreaCoverageView(
 observedPartialSummary,observedPartialSummary.asof,observedPartialSummary.listed_total);
assert.ok(actualCoverage?.includes('5개 영역 실제 데이터 확보'));
assert.ok(actualCoverage.includes('산업은 배점에서 제외됩니다'));
assert.ok(actualCoverage.includes(
 observedPartialSummary.highest_currently_observable_weight+'/100점'));
assert.ok(actualCoverage.includes('<th scope="col">미확보 배점</th>'));
assert.ok(actualCoverage.includes(
 '미확보 <b>'+observedPartialSummary.total_unobserved_weight_gap+'점</b>'));
// The nested nine-factor audit must be source-gated and must not turn missing into zero.
const withNineComponentReceipts=structuredClone(observedPartialSummary);
withNineComponentReceipts.subfactor_missing_is_not_a_zero_score=true;
withNineComponentReceipts.financial_valuation_component_observation_status={
 fiscal:'same_day_replayed_component_receipts',
 cashflow:'same_day_receipt_matched_fcf'
};
withNineComponentReceipts.financial_valuation_component_observed_issuers={};
withNineComponentReceipts.financial_valuation_component_unobserved_issuers={};
for(const key of ["earnings_yield_pct","financial_fcf_assets_3y","liabilities_to_assets_pct","operating_margin_3y_pct","operating_roa_3y_pct","pbr","revenue_cagr_3y_pct","sales_to_market_cap","valuation_fcf_yield_latest"]){
 withNineComponentReceipts.financial_valuation_component_observed_issuers[key]=
  observedPartialSummary.listed_total-1;
 withNineComponentReceipts.financial_valuation_component_unobserved_issuers[key]=1;
}
const nineMarkup=unified.fiveAreaCoverageView(withNineComponentReceipts,
 withNineComponentReceipts.asof,withNineComponentReceipts.listed_total);
assert.ok(nineMarkup.includes('재무·가치평가 9개 세부지표 원천 확보 현황'));
assert.ok(nineMarkup.includes('3개년 FCF / 자산'));
assert.ok(nineMarkup.includes('PBR (참고 계산치)'));
assert.ok(nineMarkup.includes('미확보는 0점이 아닌 미확인'));
assert.ok(nineMarkup.includes('<details class="u-subfactor-breakdown">'));
assert.ok(nineMarkup.includes('<div class="u-coverage-scroll"><table'));
assert.ok(css.includes('.u-subfactor-breakdown'));
const missingNineSource=structuredClone(withNineComponentReceipts);
delete missingNineSource.financial_valuation_component_observed_issuers.pbr;
assert.equal(unified.financialSubfactorCoverageView(missingNineSource,
 missingNineSource.asof,missingNineSource.listed_total),'');
const inconsistentNine=structuredClone(withNineComponentReceipts);
inconsistentNine.financial_valuation_component_unobserved_issuers.pbr=0;
assert.equal(unified.financialSubfactorCoverageView(inconsistentNine,
 inconsistentNine.asof,inconsistentNine.listed_total),'');
const falselyCertifiedNine=structuredClone(withNineComponentReceipts);
falselyCertifiedNine.certified_100point_count=1;
assert.equal(unified.financialSubfactorCoverageView(falselyCertifiedNine,
 falselyCertifiedNine.asof,falselyCertifiedNine.listed_total),'');
const staleNine=structuredClone(withNineComponentReceipts);
staleNine.financial_valuation_component_observation_status.cashflow='stale';
assert.equal(unified.financialSubfactorCoverageView(staleNine,
 staleNine.asof,staleNine.listed_total),'');
const explicitlyUnverifiedNine=structuredClone(withNineComponentReceipts);
explicitlyUnverifiedNine.financial_valuation_component_observed_issuers.pbr=null;
explicitlyUnverifiedNine.financial_valuation_component_unobserved_issuers.pbr=null;
assert.ok(unified.financialSubfactorCoverageView(explicitlyUnverifiedNine,
 explicitlyUnverifiedNine.asof,explicitlyUnverifiedNine.listed_total).includes('미확인'));
const absentNineAudit=structuredClone(observedPartialSummary);
delete absentNineAudit.financial_valuation_component_observation_status;
delete absentNineAudit.financial_valuation_component_observed_issuers;
delete absentNineAudit.financial_valuation_component_unobserved_issuers;
assert.ok(!unified.fiveAreaCoverageView(absentNineAudit,
 absentNineAudit.asof,absentNineAudit.listed_total).includes('9개 세부지표'));
const withProvisional100=structuredClone(observedPartialSummary);
withProvisional100.provisional_complete_100point_observation_count=0;
const provisionalCoverage=unified.fiveAreaCoverageView(
 withProvisional100,withProvisional100.asof,withProvisional100.listed_total);
assert.ok(provisionalCoverage.includes('전영역 100점 배점 관측 완료: <b>0개</b>'));
assert.ok(provisionalCoverage.includes('정식 투자점수 인증: 0개'));
const forged100Overlap=structuredClone(observedPartialSummary);
forged100Overlap.provisional_complete_100point_observation_count=observedPartialSummary.listed_total;
assert.equal(unified.fiveAreaCoverageView(
 forged100Overlap,forged100Overlap.asof,forged100Overlap.listed_total),null,
 'cannot claim complete 100-point source depth beyond smallest area overlap');
for(const [area,title] of unified.PILLARS){
 const missing=observedPartialSummary.factor_unobserved_weight_gap[area];
 assert.ok(actualCoverage.includes('<td>'+missing+'점</td></tr>'),
  title+' missing ceiling must remain explicitly visible');
}
const forgedCoverage=structuredClone(observedPartialSummary);
forgedCoverage.observed_issuer_counts.financial++;
assert.equal(unified.fiveAreaCoverageView(
 forgedCoverage,forgedCoverage.asof,forgedCoverage.listed_total),null);
const forgedMissingSlots=structuredClone(observedPartialSummary);
forgedMissingSlots.unacquired_weight_issuer_slots.financial++;
assert.equal(unified.fiveAreaCoverageView(
 forgedMissingSlots,forgedMissingSlots.asof,forgedMissingSlots.listed_total),null,
 'cannot publish inconsistent issuer-weight missingness');
const forgedMissingCeiling=structuredClone(observedPartialSummary);
forgedMissingCeiling.total_unobserved_weight_gap++;
assert.equal(unified.fiveAreaCoverageView(
 forgedMissingCeiling,forgedMissingCeiling.asof,forgedMissingCeiling.listed_total),null,
 'cannot publish contradictory missing weight ceiling');
const mismatchedCoverage=structuredClone(observedPartialSummary);
mismatchedCoverage.factor_observed_weight_ceiling.financial++;
assert.equal(unified.fiveAreaCoverageView(
 mismatchedCoverage,mismatchedCoverage.asof,mismatchedCoverage.listed_total),null);
const allegedIndustry=structuredClone(observedPartialSummary);
allegedIndustry.observed_issuer_counts.industry=10;
assert.equal(unified.fiveAreaCoverageView(
 allegedIndustry,allegedIndustry.asof,allegedIndustry.listed_total),null);
assert.equal(unified.fiveAreaCoverageView(
 observedPartialSummary,'1900-01-01',observedPartialSummary.listed_total),null);

const overlayCount=unified.applyCurrentObservedFinance(
 freshModel,observedPartialSummary,observedPartialCsv);
assert.ok(overlayCount>=0&&
 overlayCount<=observedPartialSummary.observed_issuer_counts.financial);
// The new publisher suppresses even research-only stop adjustments. Its
// reference-only rows must still attach all dated financial observations.
if(observedPartialSummary.asof===freshModel.date&&overlayCount>0){
 const raw=observedPartialCsv.trimEnd().split(/\r?\n/);
 const columns=raw[0].replace(/^\ufeff/,'').split(',');
 const iStatus=columns.indexOf('손절심각도_연구상태');
 const iAdjust=columns.indexOf('손절심각도_연구가감점_총점미반영');
 const iDistance=columns.indexOf('손절거리_참고_퍼센트');
 assert.ok(iStatus>0&&iAdjust>0&&iDistance>0);
 let referenced=0,unavailable=0;
 const nextRows=raw.slice(1).map(line=>{
  const fields=line.split(',');
  if(fields[iDistance]!==''){
   fields[iStatus]='reference_only';fields[iAdjust]='';referenced++;
  }else{
   fields[iStatus]='source_unavailable';fields[iAdjust]='';unavailable++;
  }
  return fields.join(',');
 });
 const nextSummary=structuredClone(observedPartialSummary);
 nextSummary.stop_loss_severity_research_counts={
  bonus_research_only:0,penalty_research_only:0,
  neutral_research_only:referenced,unavailable};
 const nextCsv=[raw[0],...nextRows].join('\n')+'\n';
 assert.equal(unified.applyCurrentObservedFinance(
  structuredClone(freshModel),nextSummary,nextCsv),overlayCount);
 const malicious=nextRows.slice();
 const fake=malicious.findIndex(s=>s.includes(',reference_only,'));
 assert.ok(fake>=0);
 const fields=malicious[fake].split(',');
 fields[iAdjust]='2';malicious[fake]=fields.join(',');
 assert.equal(unified.applyCurrentObservedFinance(
  structuredClone(freshModel),nextSummary,[raw[0],...malicious].join('\n')+'\n'),0);
}
// The additive money source dates preserve the existing financial source joins.
if(observedPartialSummary.asof===freshModel.date&&overlayCount>0){
 const lines=observedPartialCsv.trimEnd().split(/\r?\n/);
 const fields=['거래대금_일봉자료기준일','거래대금_주봉자료기준일'];
 if(!lines[0].endsWith(fields.join(','))){
  lines[0]+=','+fields.join(',');for(let i=1;i<lines.length;i++)lines[i]+=',,';
 }
 const encode=rows=>rows.join('\n')+'\n';
 assert.equal(unified.applyCurrentObservedFinance(structuredClone(freshModel),observedPartialSummary,encode(lines)),overlayCount);
 lines[1]=lines[1].replace(/,[^,]*,[^,]*$/,',2027-01-01,2026-10-30');
 assert.equal(unified.applyCurrentObservedFinance(structuredClone(freshModel),observedPartialSummary,encode(lines)),0);
}

if(observedPartialSummary.asof===freshModel.date&&observedPartialSummary.observed_issuer_counts.financial>0){
 assert.ok(overlayCount>0,'same-date verified research should be displayed');
 const financialRow=freshModel.rows.find(x=>
  x.r.v3_same_day_observed_finance?.financial?.available>0);
 assert.ok(financialRow);
 const sourceFinance=financialRow.r.v3_same_day_observed_finance.financial;
 const displayedFinance=unified.pillarState(financialRow.r).find(x=>x.key==='financial');
 assert.equal(displayedFinance.available,sourceFinance.available);
 assert.equal(displayedFinance.candidate,sourceFinance.points);
 assert.equal(displayedFinance.status,'미검증 연구점수');
}else{
 assert.equal(overlayCount,0,'no same-date DART must leave finance missing');
 assert.ok(freshModel.rows.every(x=>unified.pillarState(x.r)[2].available===0));
}
assert.equal(unified.summary(freshModel,legacy).officialFullScore,0);
const badOverlayModel=legacy.prepare(structuredClone(actual),null,null,null,null,null);
const futureObserved={...observedPartialSummary,
 asof:new Date(Date.parse(freshModel.date+'T00:00:00Z')+86400000)
  .toISOString().slice(0,10)};
assert.equal(unified.applyCurrentObservedFinance(
 badOverlayModel,futureObserved,observedPartialCsv),0);
assert.equal(unified.applyCurrentObservedFinance(
 badOverlayModel,observedPartialSummary,
 observedPartialCsv.replace('미검증 연구용','확정 투자등급')),0);
assert.ok(badOverlayModel.rows.every(x=>
 x.r.v3_same_day_observed_finance===undefined),
 'reject an entire source batch on any mismatched row');

console.log('Unified workspace: V3 provisional sum, missing-data safety, refreshed research scoring, mobile source handling, real-market compatibility PASS; records='+actualAll.length);


// Public readiness must not promote forged self-reported "certified" counts.
// The fixed public JSON schema can show source coverage, never independent proof.
const vmForReadiness = require('node:vm');
const readinessSource = fs.readFileSync(
 path.join(__dirname,'../docs/v3-data-readiness.js'),'utf8');
const readinessHistory = JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-real-source-six-area-coverage.json'),'utf8'));
const readinessScore = JSON.parse(fs.readFileSync(
 path.join(__dirname,'../docs/v3-all-listed-scorecard-summary.json'),'utf8'));
assert.ok(entry.includes('공시 근거로 잠정 계산'));
assert.ok(html.includes('공시 근거로 잠정 계산'));
assert.ok(!html.includes('검증된 관측자료만'));
assert.ok(entry.includes('정규장·수정주가·기업행위 검증 완료를 뜻하지 않습니다'));
assert.ok(!entry.includes('공식 수집 실행 기록 확인'));
async function simulateReadiness(current, history=readinessHistory, score=readinessScore){
 const ids=['readinessStatus','readinessFinancial','readinessPrice',
  'readinessCashflow','readinessFinancialIssuers','readinessValuationIssuers',
  'readinessProvisional100','readinessCertified','readinessNotes','reload'];
 const elements=Object.fromEntries(ids.map(id=>[id,{
  textContent:'',addEventListener(){}}]));
 const contents={
  'v3-current-observed-all-listed-summary.json':current,
  'v3-real-source-six-area-coverage.json':history,
  'v3-all-listed-scorecard-summary.json':score
 };
 const document={getElementById(id){return elements[id]||null;}};
 const fetch=async path=>({
  ok:contents[path]!==undefined&&contents[path]!==null,
  json:async()=>contents[path]
 });
 vmForReadiness.runInNewContext(readinessSource,{document,fetch},
  {timeout:1000});
 await new Promise(resolve=>setImmediate(resolve));
 return elements;
}
(async()=>{
 const base=structuredClone(observedPartialSummary);
 const live=await simulateReadiness(base);
 if(base.asof!==readinessHistory.market_asof||
    base.listed_total!==readinessHistory.listed_total){
  const lag=(Date.parse(base.asof+'T00:00:00Z')-
    Date.parse(readinessHistory.market_asof+'T00:00:00Z'))/86400000;
  if(readinessHistory.schema==='v3-real-saved-source-six-pillar-coverage-0.1' &&
     base.asof.slice(0,4)===readinessHistory.market_asof.slice(0,4) &&
     Number.isInteger(lag)&&lag>=1&&lag<=10){
   const sameDayScore=readinessScore.asof===base.asof &&
    readinessScore.listed_total===base.listed_total &&
    readinessScore.provisional_numeric_issuer_counts.financial===base.observed_issuer_counts.financial &&
    readinessScore.provisional_numeric_issuer_counts.valuation===base.observed_issuer_counts.valuation &&
    readinessScore.provisional_numeric_issuer_counts.technical===base.observed_issuer_counts.technical;
   assert.ok(live.readinessStatus.textContent.includes(sameDayScore?
    '당일 재무 잠정근거 확보':'DART 동기화 대기'));
   assert.equal(live.readinessPrice.textContent,
    base.observed_issuer_counts.technical.toLocaleString('ko-KR')+' / '+
    base.listed_total.toLocaleString('ko-KR'));
   assert.equal(live.readinessFinancial.textContent,'동기화 대기');
   if(sameDayScore){
    assert.equal(live.readinessFinancialIssuers.textContent,
     base.observed_issuer_counts.financial.toLocaleString('ko-KR')+' / '+
     base.listed_total.toLocaleString('ko-KR'));
    assert.equal(live.readinessValuationIssuers.textContent,
     base.observed_issuer_counts.valuation.toLocaleString('ko-KR')+' / '+
     base.listed_total.toLocaleString('ko-KR'));
    assert.equal(live.readinessCashflow.textContent,
     readinessScore.observed_source_depth.three_year_receipt_matched_fcf_issuers.toLocaleString('ko-KR')+
     ' / '+base.listed_total.toLocaleString('ko-KR'));
   }else{
    for(const id of ['readinessCashflow','readinessFinancialIssuers',
      'readinessValuationIssuers','readinessProvisional100'])
     assert.equal(live[id].textContent,'동기화 대기');
   }
   assert.equal(live.readinessCertified.textContent,'0종목');
   assert.ok(live.readinessNotes.textContent.includes('독립 인증 전'));
  }else{
   assert.equal(live.readinessStatus.textContent,'출처 재검증 중');
   assert.equal(live.readinessFinancialIssuers.textContent,'미확인');
   assert.equal(live.readinessCertified.textContent,'미확인');
  }
 }else{
  assert.ok(live.readinessStatus.textContent.includes(base.asof));
 }
 // Isolate positive browser rendering with a same-day synthetic history;
 // never redatetime or publish the real old DART source.
 const alignedHistory=structuredClone(readinessHistory);
 alignedHistory.market_asof=base.asof;
 alignedHistory.listed_total=base.listed_total;
 for (const year of Object.keys(alignedHistory.historical_dart_company_years_attempted_by_fiscal)) {
  alignedHistory.historical_dart_company_years_attempted_by_fiscal[year]=100;
  alignedHistory.historical_dart_company_years_with_accounts_by_fiscal[year]=50;
 }
 // Explicit source-day matrix: bounded older six-area DART totals must not
 // suppress independently replayed same-day research scores.
 const oneDayOldHistory=structuredClone(alignedHistory);
 oneDayOldHistory.market_asof=new Date(Date.parse(base.asof+'T00:00:00Z')-86400000)
  .toISOString().slice(0,10);
 oneDayOldHistory.listed_total=base.listed_total-2;
 const syntheticSameDayScore=structuredClone(readinessScore);
 syntheticSameDayScore.asof=base.asof;
 syntheticSameDayScore.listed_total=base.listed_total;
 for(const key of ['technical','financial','valuation'])
  syntheticSameDayScore.provisional_numeric_issuer_counts[key]=
   base.observed_issuer_counts[key];
 const partial=await simulateReadiness(base,oneDayOldHistory,syntheticSameDayScore);
 assert.ok(partial.readinessStatus.textContent.includes('당일 재무 잠정근거 확보'));
 assert.equal(partial.readinessPrice.textContent,
  base.observed_issuer_counts.technical.toLocaleString('ko-KR')+' / '+
  base.listed_total.toLocaleString('ko-KR'));
 assert.equal(partial.readinessFinancial.textContent,'동기화 대기');
 assert.equal(partial.readinessFinancialIssuers.textContent,
  base.observed_issuer_counts.financial.toLocaleString('ko-KR')+' / '+
  base.listed_total.toLocaleString('ko-KR'));
 assert.equal(partial.readinessValuationIssuers.textContent,
  base.observed_issuer_counts.valuation.toLocaleString('ko-KR')+' / '+
  base.listed_total.toLocaleString('ko-KR'));
 assert.equal(partial.readinessCertified.textContent,'0종목');
 const staleAuxiliary=structuredClone(syntheticSameDayScore);
 staleAuxiliary.asof=oneDayOldHistory.market_asof;
 const noReplay=await simulateReadiness(base,oneDayOldHistory,staleAuxiliary);
 assert.ok(noReplay.readinessStatus.textContent.includes('DART 동기화 대기'));
 for(const id of ['readinessFinancial','readinessCashflow',
   'readinessFinancialIssuers','readinessValuationIssuers','readinessProvisional100']){
  assert.equal(noReplay[id].textContent,'동기화 대기');
 }
 const mismatchedSameDay=structuredClone(alignedHistory);
 mismatchedSameDay.listed_total=base.listed_total-1;
 const censusConflict=await simulateReadiness(base,mismatchedSameDay);
 assert.equal(censusConflict.readinessStatus.textContent,'출처 재검증 중');
 assert.equal(censusConflict.readinessPrice.textContent,'미확인');
 assert.equal(censusConflict.readinessCertified.textContent,'미확인');
 const tooOldHistory=structuredClone(alignedHistory);
 tooOldHistory.market_asof=new Date(Date.parse(base.asof+'T00:00:00Z')-11*86400000)
  .toISOString().slice(0,10);
 const expired=await simulateReadiness(base,tooOldHistory);
 assert.equal(expired.readinessStatus.textContent,'출처 재검증 중');
 const futureHistory=structuredClone(alignedHistory);
 futureHistory.market_asof=new Date(Date.parse(base.asof+'T00:00:00Z')+86400000)
  .toISOString().slice(0,10);
 const future=await simulateReadiness(base,futureHistory);
 assert.equal(future.readinessStatus.textContent,'출처 재검증 중');
 const forgedPartial=structuredClone(base);
 forgedPartial.certified_100point_count=1;
 const forgedWait=await simulateReadiness(forgedPartial,oneDayOldHistory);
 assert.equal(forgedWait.readinessStatus.textContent,'출처 재검증 중');
 assert.equal(forgedWait.readinessPrice.textContent,'미확인');
 const wrongHistorySchema=structuredClone(oneDayOldHistory);
 wrongHistorySchema.schema='unverified-external';
 assert.equal((await simulateReadiness(base,wrongHistorySchema))
  .readinessStatus.textContent,'출처 재검증 중');
 const good=await simulateReadiness(base,alignedHistory,syntheticSameDayScore);
 assert.equal(good.readinessFinancialIssuers.textContent,
  base.observed_issuer_counts.financial.toLocaleString('ko-KR')+' / '+base.listed_total.toLocaleString('ko-KR'));
 assert.equal(good.readinessValuationIssuers.textContent,
  base.observed_issuer_counts.valuation.toLocaleString('ko-KR')+' / '+base.listed_total.toLocaleString('ko-KR'));
 assert.equal(good.readinessProvisional100.textContent,
  base.provisional_complete_100point_observation_count.toLocaleString('ko-KR')+'종목 · 미인증');
 assert.equal(good.readinessCertified.textContent,'0종목');
 assert.ok(good.readinessStatus.textContent.includes(base.asof));
 assert.ok(good.readinessNotes.textContent.includes('독립 인증 전'));
 const forgedCount=structuredClone(base);
 forgedCount.certified_100point_count=1;
 const badCount=await simulateReadiness(forgedCount,alignedHistory);
 assert.equal(badCount.readinessCertified.textContent,'미확인');
 assert.equal(badCount.readinessStatus.textContent,'출처 재검증 중');
 const forgedProvider=structuredClone(base);
 forgedProvider.independent_krx_adjusted_path_certification=true;
 const badProvider=await simulateReadiness(forgedProvider,alignedHistory);
 assert.equal(badProvider.readinessCertified.textContent,'미확인');
 const forgedScore=structuredClone(readinessScore);
 forgedScore.asof=base.asof;
 forgedScore.listed_total=base.listed_total;
 forgedScore.full_six_pillar_certified_count=1;
 const badScore=await simulateReadiness(base,alignedHistory,forgedScore);
 assert.equal(badScore.readinessCertified.textContent,'미확인');
 const impossibleDay=structuredClone(base);
 const impossibleHistory=structuredClone(alignedHistory);
 impossibleDay.asof='2026-02-31';
 impossibleHistory.market_asof=impossibleDay.asof;
 const badDay=await simulateReadiness(impossibleDay,impossibleHistory);
 assert.equal(badDay.readinessStatus.textContent,'출처 재검증 중');
 const missingOptional=await simulateReadiness(base,alignedHistory,null);
 assert.equal(missingOptional.readinessCashflow.textContent,'미확인');
 assert.equal(missingOptional.readinessCertified.textContent,'0종목');
 console.log('Readiness UI: bounded DART lag preserves validated same-day finance; stale auxiliary/census/date/certification fail closed PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});

// Issuer readiness explains missing coverage and retained dates without score mutation.
{
 const r={price_date:'2026-11-02',market:'KOSPI',v3_last_known_factors:{
  financial:{asof:'2026-10-30',available:16,points:0,source:'current_close_replay'}
 }};
 const before=JSON.stringify(r),c=unified.researchComposite(r);
 const markup=unified.issuerReadinessMarkup(r);
 assert.equal(c.available,16);
 assert.match(markup,/확보 배점 16\/100/);
 assert.match(markup,/추가 자료가 필요한 배점 84\/100/);
 assert.match(markup,/2026-10-30/);
 assert.match(markup,/오르거나 내릴/);
 assert.equal(JSON.stringify(r),before);
 assert.deepEqual(unified.researchComposite(r),c);
 const blank=unified.issuerReadinessMarkup({price_date:'2026-11-02'});
 assert.match(blank,/추가 자료가 필요한 배점 100\/100/);
 assert.doesNotMatch(blank,/NaN|undefined/);
}


/* Stable-profile regression: no single-day money or stop-loss adjustment. */
{
 const source={code:'005930',market:'KOSPI',price_date:'2026-11-02',
  market_cap_eok:56000,trading_eok:220};
 const composite={earned:63.2,available:100};
 const normal=unified.stabilityProfile(source,composite);
 assert.equal(normal.score,63.2);
 assert.equal(normal.deduction,0);
 assert.equal(normal.missing,0,'unscored stop evidence cannot block scoring');
 const tiny=unified.stabilityProfile({...source,market_cap_eok:900,trading_eok:0.8},composite);
 assert.equal(tiny.capitalDeduction,4.1);
 assert.equal(tiny.liquidityDeduction,0);
 assert.equal(tiny.score,59.1);
 assert.equal(composite.earned,63.2,'the original 5-area score must never be changed');
 const missing=unified.stabilityProfile({...source,market_cap_eok:null,trading_eok:undefined},composite);
 assert.equal(missing.score,63.2,'missing evidence must not become a zero score');
 assert.equal(missing.missing,1);
 assert.equal(unified.stabilityProfile(source,{earned:null,available:0}).score,null);
 // Same cap and stop: any amount from 0 to 5000억원 MUST NOT change score.
 const allTrading=[0,0.1,0.99,1.01,2,10,30,5000].map(trading_eok=>
  unified.stabilityProfile({...source,market_cap_eok:3000,trading_eok},composite));
 assert.ok(allTrading.every(x=>x.liquidityDeduction===0&&x.score===61.2));
 const at999=unified.stabilityProfile({...source,market_cap_eok:999},composite);
 const at1001=unified.stabilityProfile({...source,market_cap_eok:1001},composite);
 assert.equal(at999.capitalDeduction,4);
 assert.equal(at1001.capitalDeduction,4);
 for(const v of [10,100,999,1001,2999,3001,4999,5001,10000]){
  const x=unified.stabilityProfile({...source,market_cap_eok:v},composite);
  assert.ok(x.capitalDeduction>=0&&x.capitalDeduction<=5);
 }
 const ref={...source,price:100,stop_line:94,stop_pct:-6};
 const safe=unified.stabilityProfile(ref,composite);
 assert.equal(safe.stopDistancePct,6);
 assert.equal(safe.stopAdjustment,0);
 assert.equal(safe.score,63.2,'stop distance cannot earn a research bonus');
 assert.equal(safe.missing,0);
 const highRisk=unified.stabilityProfile({...ref,price60:50},composite);
 assert.equal(highRisk.stopAdjustment,0,'stop reference remains informational');
 const tooTight=unified.stabilityProfile({...ref,stop_line:99,stop_pct:-1},composite);
 assert.equal(tooTight.stopAdjustment,0,'tight reference cannot change score');
 const tooWide=unified.stabilityProfile({...ref,stop_line:80,stop_pct:-20},composite);
 assert.equal(tooWide.stopAdjustment,0,'wide reference cannot change score');
 assert.equal(tooWide.score,63.2);
 assert.equal(unified.stabilityProfile({...ref,stop_pct:-25},composite).stopAdjustment,0,
  'contradictory stop reference cannot earn points');
 const totalCap=unified.stabilityProfile({...ref,market_cap_eok:900},composite);
 assert.equal(totalCap.score,59.1,'capital adjustment is independent of unscored stop');
 assert.equal(JSON.stringify(ref),JSON.stringify({...source,price:100,stop_line:94,stop_pct:-6}),
  'source object remains unchanged');
 console.log('Personal stability overlay: cap <=5, stop reference unscored, missing retained PASS');
}

// Live maintenance: use only current operating area points, not legacy or normalized points.
{
 const make=(code,score,points,available)=>({r:{code,v3_operational:{score,available:100,areas:{volume:{points,available}}}}});
 const a=make('000001',70,5,25),b=make('000002',55,12,15),c=make('000003',80,12,25),d=make('000004',null,0,0);
 assert.equal(unified.liveAreaKey('area:volume'),'volume');
 assert.equal(unified.liveAreaKey('area:constructor'),null);
 assert.deepEqual([a,b,d,c].sort((x,y)=>unified.compareOperationalArea(x,y,'volume')).map(x=>x.r.code),['000003','000002','000001','000004']);
 assert.equal(unified.compareOperationalArea({r:{code:'000005'}},a,'volume')>0,true);
 for(const key of ['volume','technical','financial','valuation','momentum'])assert.ok(entry.includes('data-score-sort="area:'+key+'"'));
 assert.ok(entry.includes('data-score-sort="ops"'));
}

// Live loads only sources used by operating scores, quote/risk, OBV and industry.
{
 const retained=['data.json','v3-weekly-rotation.json','v3-volume-obv-observed.json','v3-current-price-technical-momentum.json','v3-industry-observed-relative-strength.json','v3-dart-industry-classification.json','v3-operational-research-scores.json','v3-trading-status.json','v3-regular-close-prices.json'];
 assert.ok(retained.every(unified.liveDataFile));
 for(const file of ['quant.json','official.json','v3-current-observed-all-listed.csv','v3-issuer-last-observed-factors.json','v3-forward-validation-results.json'])assert.equal(unified.liveDataFile(file),false);
 const core={stopDistance:()=>10,highRisk:()=>false};
 const fixture={rows:[{r:{code:'000001',name:'Alpha',market:'KOSPI',price_date:'2026-11-24',v3_operational:{score:60,rank:1,available:90,areas:{volume:{points:5,available:25}}}}},{r:{code:'000002',name:'Beta',market:'KOSDAQ',price_date:'2026-11-24',v3_operational:{score:55,rank:2,available:80,areas:{volume:{points:12,available:25}}}}}]};
 const expected=unified.rankItems(fixture,core,'all','all','','area:volume');
 const first=unified.liveRankItems(fixture,core,'all','','area:volume');
 assert.deepEqual(first,expected);
 assert.strictEqual(unified.liveRankItems(fixture,core,'KOSPI','','area:volume')[0],first[1]);
 assert.deepEqual(unified.liveRankItems(fixture,core,'KOSPI','Beta','area:volume',true,true,true).map(x=>x.r.code),['000002']);
 assert.notStrictEqual(unified.liveRankItems({...fixture},core,'all','','area:volume')[0],first[0]);
}


// V3.4: real observed zero remains distinguishable from unavailable data.
// Dates are relative to the market snapshot, not the most recent factor.
{
 const parts={technical:{daily_rsi:[0,1.2,'2026-11-18'],
  weekly_rsi:[0,1.8,'2026-11-20']},financial:{revenue_growth:[0,3.5,'2026-10-01']}};
 const f=operational.freshnessSummary({parts},'2026-11-25');
 assert.deepEqual(f.daily,{count:1,older:1,maxAge:7});
 assert.deepEqual(f.weekly,{count:1,older:0,maxAge:5});
 assert.deepEqual(f.financial,{count:1,older:0,maxAge:55});
 assert.equal(operational.observationAge([0,1,'2026-11-26'],'2026-11-25'),null);
 assert.match(operational.freshnessMarkup({parts},'2026-11-25'),/확보배점 100은 최신성 보장이 아닙니다/);
 const saved=JSON.parse(fs.readFileSync(path.join(__dirname,'../docs/v3-operational-research-scores.json'),'utf8'));
 const issuer=Object.values(saved.rows).find(r=>r.available>0&&r.available<100);
 const detail=operational.markup({v3_operational:issuer,v3_operational_version:saved.version,
  v3_operational_market_asof:saved.asof},true);
 assert.match(detail,/가장 오래된 세부 관측/);
 assert.match(detail,/— \(미관측\)|추가 근거 필요/);
 assert.match(detail,/관측일 .*일 경과/);
}

// V3.4 optional evidence filter: no re-ranking or ticker search suppression.
{
 const make=(code,available,rank)=>({r:{code,v3_operational:{available,rank}}});
 const rows=[make('000001',89.99,1),make('000002',100,2),make('000003',95,3),make('000004',90,4),{r:{code:'000005'}}];
 assert.strictEqual(unified.filterOperationalCoverage(rows,'','all'),rows);
 assert.deepEqual(unified.filterOperationalCoverage(rows,'','90').map(x=>x.r.code),['000002','000003','000004']);
 assert.deepEqual(unified.filterOperationalCoverage(rows,'','95').map(x=>x.r.v3_operational.rank),[2,3]);
 assert.deepEqual(unified.filterOperationalCoverage(rows,'','100').map(x=>x.r.code),['000002']);
 assert.strictEqual(unified.filterOperationalCoverage(rows,'000001','100'),rows);
 assert.strictEqual(unified.filterOperationalCoverage(rows,'','invalid'),rows);
 for(const page of [entry,html])assert.match(page,/id="operationalCoverageMin"/);
 const report=JSON.parse(fs.readFileSync(path.join(__dirname,'../docs/v3-operational-research-scores.json'),'utf8'));
 const actual=Object.entries(report.rows).map(([code,r])=>({r:{code,v3_operational:r}}));
 for(const minimum of ['90','95','100']){
  const selected=unified.filterOperationalCoverage(actual,'',minimum);
  assert.equal(selected.length,Object.values(report.rows).filter(r=>r.available>=Number(minimum)).length);
  assert.ok(selected.every(x=>actual.includes(x)));
 }
}
