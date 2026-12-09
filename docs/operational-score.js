(function(root){
'use strict';
const VERSION='v3-stable-r1e-operational-research';
const ACCEPTED_VERSIONS=new Set([VERSION,'v3-stable-r1d-operational-research','v3-stable-r1c-operational-research','v3-stable-r1b-operational-research','v3-stable-r1a-operational-research']);
const BUDGET={volume:25,technical:30,financial:12.5,valuation:12.5,momentum:20};
const MAXES={volume:{long_horizon_growth:6,persistence:5,concentration_quality:2,up_down_asymmetry:2,post_spike_absorption:3,correction_contraction:1,weekly_structure_increment:2,obv_price_divergence:4},technical:{daily_pattern:8.4,weekly_pattern:9.6,ma20_ma60_cross_near_ma240:6,daily_rsi:1.2,weekly_rsi:1.8,long_ma_position:1.8,independent_breakout_confirmation:1.2},financial:{revenue_growth:3.5,operating_growth_margin:3,cashflow_fcf_persistence:3,balance_sheet_strength:3},valuation:{per_eps_quality_growth:5,pbr_equity_quality:2.5,fcf_yield:2.5,sales_to_cap:2.5},momentum:{existing_momentum:15,daily_ma_slope_turn:2,weekly_ma_slope_turn:3}};
const isDay=d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d)&&!Number.isNaN(Date.parse(d+'T00:00:00Z'))&&new Date(d+'T00:00:00Z').toISOString().slice(0,10)===d;
const LABELS={volume:'거래량·거래대금',technical:'기술',financial:'재무',valuation:'가치',momentum:'모멘텀'};
const COMPONENTS={long_horizon_growth:'다중기간 거래대금 증가',persistence:'거래 지속성',concentration_quality:'거래 집중도',up_down_asymmetry:'상승·하락 거래 비대칭',post_spike_absorption:'매물 소화',correction_contraction:'조정 거래 감소',weekly_structure_increment:'주봉 거래 추가 확인',obv_price_divergence:'OBV·가격 괴리',daily_pattern:'일봉 패턴',weekly_pattern:'주봉 패턴',ma20_ma60_cross_near_ma240:'20·60MA 교차/240MA 조건',daily_rsi:'일봉 RSI',weekly_rsi:'주봉 RSI',long_ma_position:'장기 MA 위치',independent_breakout_confirmation:'독립 돌파 확인',revenue_growth:'매출 성장',operating_growth_margin:'영업 수익성(기존 관측)',cashflow_fcf_persistence:'현금흐름·FCF',balance_sheet_strength:'재무건전성',per_eps_quality_growth:'PER·EPS',pbr_equity_quality:'PBR',fcf_yield:'FCF 수익률',sales_to_cap:'매출/시총',existing_momentum:'기존 모멘텀',daily_ma_slope_turn:'일봉 MA 전환',weekly_ma_slope_turn:'주봉 MA 전환'};
const finite=n=>typeof n==='number'&&Number.isFinite(n);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const near=(a,b)=>finite(a)&&finite(b)&&Math.abs(a-b)<.00002;
const round=n=>Math.round((n+Number.EPSILON)*10)/10;
function validRow(r,day,version=VERSION,liquidityApplied=false){
 if(!r||typeof r.name!=='string'||!['KOSPI','KOSDAQ'].includes(r.market)||
    !finite(r.available)||r.available<0||r.available>100||!r.areas||!r.parts||
    !['unknown','partial'].includes(r.risk_status)||!Array.isArray(r.risk_warnings)||
    !finite(r.capital_deduction)||r.capital_deduction<0||r.capital_deduction>5||
    !finite(r.stop_adjustment)||r.stop_adjustment< -3||r.stop_adjustment>2||
    (version===VERSION&&r.stop_adjustment!==0)||
    !finite(r.risk_deduction)||r.risk_deduction<0||r.risk_deduction>5||
    !isDay(r.asof)||r.asof>day)return false;
 let points=0,available=0;
 for(const [a,max] of Object.entries(BUDGET)){
  const area=r.areas[a],parts=r.parts[a];if(!area||!parts)return false;
  let p=0,w=0;
  for(const [key,v] of Object.entries(parts)){
   if(!Object.hasOwn(MAXES[a],key)||!Array.isArray(v)||v.length!==3||
     !finite(v[0])||!finite(v[1])||v[0]<0||v[1]<=0||v[0]>v[1]+.000001||v[1]>MAXES[a][key]+.000001||
     !isDay(v[2])||v[2]>day)return false;
   p+=v[0];w+=v[1];
  }
  if(!near(p,area.points)||!near(w,area.available)||w>max+.000001)return false;
  points+=p;available+=w;
 }
 if(!near(available,r.available))return false;
 const lp=r.liquidity_points??null;
 if(lp!==null&&(!liquidityApplied||version!==VERSION||![-5,-3,-1,1,3,5].includes(lp)||r.liquidity_status!=='reference_observed'))return false;
 if(lp===null&&Object.hasOwn(r,'liquidity_status')&&!['missing','all_rounded_zero'].includes(r.liquidity_status))return false;
 if(!available)return r.score===null&&r.base===null;
 const legacyStop=version===VERSION?0:r.stop_adjustment;
 return near(points,r.base)&&near(r.score,round(Math.max(0,Math.min(100,r.base-r.capital_deduction+legacyStop-r.risk_deduction+(lp??0)))));
}

function validSessionScope(scope){
 const regular='KRX_REGULAR_0900_1530_ASIA_SEOUL';
 return !!scope&&scope.schema==='v3-operational-session-scope-1'&&
  ['price_target','volume_target','turnover_target'].every(k=>scope[k]===regular)&&
  scope.price_observation==='PER_COMPONENT_OFFICIAL_CLOSE_WHERE_AVAILABLE'&&
  ['volume_observation','turnover_observation','obv_observation'].every(k=>scope[k]==='UNVERIFIED')&&
  [regular,'KRX_NXT_ALL_SESSION_VOLUME_TO_2000'].includes(scope.legacy_volume_target)&&
  scope.legacy_volume_target_matches_operational===(scope.legacy_volume_target===regular)&&
  scope.regular_only_market_history_verified===false&&scope.numeric_agreement_proves_session===false;
}

function validLiquidity(report){
 const m=report?.liquidity_adjustment;if(m===undefined)return true;
 if(!m||m.asof!==report.asof||m.listed_count!==report.listed_total||m.venue_scope_verified!==false||!['applied','pending'].includes(m.status))return false;
 const n=Object.values(report.rows||{}).filter(r=>r.liquidity_points!=null).length;
 if(m.observed_count!==n)return false;
 if(m.status==='pending')return n===0&&m.source===null&&Array.isArray(m.sessions)&&m.sessions.length===0;
 return n>0&&report.version===VERSION&&['saved_operating_catalog','saved_catalog_plus_dec03_KRX_reference'].includes(m.source)&&Array.isArray(m.sessions)&&m.sessions.length===5&&m.sessions.every((d,i)=>isDay(d)&&(i===0||d>m.sessions[i-1]))&&m.sessions[4]===report.asof;
}
function attach(model,report){
 if(!model||!Array.isArray(model.rows)||!report||!ACCEPTED_VERSIONS.has(report.version)||
    report.format!=='compact-parts-v1'||report.status!=='provisional_operational'||
    !isDay(report.asof)||report.asof>model.date||report.investment_score_certified!==false||report.performance_validated!==false||
    report.missing_is_not_zero!==true||report.unobserved_weight_not_normalized!==true||
    (report.session_scope!==undefined&&!validSessionScope(report.session_scope))||
    report.provider_calls!==0||!Number.isInteger(report.listed_total)||report.listed_total<1||report.listed_total>10000||!report.rows||Object.keys(report.rows).some(k=>!/^[0-9A-Z]{6}$/.test(k))||Object.keys(report.rows).length!==report.listed_total||
    Object.entries(BUDGET).some(([k,v])=>report.budgets?.[k]!==v)||
    !validLiquidity(report)||Object.values(report.rows).some(r=>!validRow(r,report.asof,report.version,report.liquidity_adjustment?.status==='applied')))return 0;
 // A new listing or a renamed/reclassified issuer must never blank the
 // entire market. Quarantine disputed identities, never assign by code alone.
 let n=0;
 for(const {r} of model.rows){
  const v=report.rows[r.code];if(!v){
   delete r.v3_operational;
   delete r.v3_operational_version;
   delete r.v3_operational_session_scope;
   delete r.v3_operational_market_asof;
   r.v3_operational_evidence_missing=true;
   continue;
  }
  delete r.v3_operational_evidence_missing;
  if(v.name!==r.name||v.market!==r.market){
   delete r.v3_operational;
   delete r.v3_operational_version;
   delete r.v3_operational_session_scope;
   delete r.v3_operational_market_asof;
   r.v3_operational_identity_blocked=true;
   continue;
  }
  delete r.v3_operational_identity_blocked;
  r.v3_operational=v;r.v3_operational_version=report.version;
  r.v3_operational_session_scope=report.session_scope||null;r.v3_operational_market_asof=model.date;n++;
 }
 model.operationalVersion=report.version;model.operationalLiquidity=report.liquidity_adjustment||null;return n;
}
// The price snapshot intentionally omits suspended/newly listed/unpriced
// issuers. Append them only if today's source date, roster size and every
// currently priced code agree. On a roster rollover, preserve per-issuer
// dated scores without presenting old delistings as today's active listings.
function attachAllListed(model,report){
 if(!model||!Array.isArray(model.rows)||!Number.isInteger(model.marketEligible)||
    model.marketEligible<1||model.marketEligible>10000||
    model.rows.length>model.marketEligible)return {linked:0,unpriced:0,blocked:0,missing:0,stale:false};
 const seen=new Set();
 for(const item of model.rows){
  const code=item?.r?.code;
  if(typeof code!=='string'||!/^[0-9A-Z]{6}$/.test(code)||seen.has(code))
   return {linked:0,unpriced:0,blocked:0,missing:0,stale:false};
  seen.add(code);
 }
 const attached=attach(model,report);
 const blocked=model.rows.filter(x=>x.r.v3_operational_identity_blocked).length;
 const missing=model.rows.filter(x=>x.r.v3_operational_evidence_missing).length;
 if(attached+blocked+missing!==seen.size||!model.operationalVersion)
  return {linked:0,unpriced:0,blocked:0,missing:0,stale:false};
 let unpriced=0;
 const sameRoster=!missing&&model.date===report.asof&&model.marketEligible===report.listed_total;
 if(sameRoster){
  for(const [code,v] of Object.entries(report.rows)){
   if(seen.has(code))continue;
   model.rows.push({r:{code,name:v.name,market:v.market,price:null,
     price_date:null,score:null,coverage_pct:null,components:null,
     unpriced_operational_only:true,v3_operational:v,
     v3_operational_version:report.version,
     v3_operational_session_scope:report.session_scope||null,v3_operational_market_asof:model.date},q:null,rec:null,
     watch:null,quant:false,researchCandidate:false,qualified:false,
     caution:false,risk:null,highRisk:true,financialRef:null,
     rollingBook:null,fourYearRef:null,decision:null});
   unpriced++;
  }
 }
 return {linked:attached+unpriced,unpriced,blocked,missing,stale:!sameRoster};
}
function compare(a,b){const x=a.r?.v3_operational,y=b.r?.v3_operational;
 return (y?.score??-1)-(x?.score??-1)||(y?.available??0)-(x?.available??0)||String(a.r?.code).localeCompare(String(b.r?.code));}
function composite(r){const v=r?.v3_operational;
 return {earned:v?.base??null,available:v?.available??0,pillars:Object.entries(BUDGET).map(([key,max])=>({key,label:LABELS[key],max,
  candidate:v?.areas?.[key]?.points??null,available:v?.areas?.[key]?.available??0}))};}
function missingComponents(v){
 if(!v||!v.parts)return [];
 const gaps=[];
 for(const [area,components] of Object.entries(MAXES)){
  for(const [key,maximum] of Object.entries(components)){
   const receipt=v.parts[area]?.[key];
   const observed=Array.isArray(receipt)&&finite(receipt[1])?receipt[1]:0;
   const missing=maximum-observed;
   if(missing>0.00002)gaps.push({area,key,missing,partiallyObserved:observed>0});
  }
 }
 return gaps;
}
function missingMarkup(v){
 const gaps=missingComponents(v);
 if(!gaps.length)return '<p class="u-muted">평가항목 100점 배점의 근거가 모두 관측되었습니다. 원천 독립검증·실제 성과 인증은 별도입니다.</p>';
 return '<details class="u-operational-missing"><summary>미관측 항목 '+gaps.length+'개 · 부족한 근거 '+(100-v.available).toFixed(1)+' / 100점</summary>'+
  '<p class="u-muted">미확보 부분의 평가점수는 0점으로 반영합니다. 원천 데이터가 실제 0이라는 의미는 아닙니다. 확보배점은 별도로 표시하며 100점으로 환산하지 않습니다.</p><ul>'+
  gaps.map(g=>'<li>'+esc(LABELS[g.area])+' · '+esc(COMPONENTS[g.key])+' · '+g.missing.toFixed(2)+'점 '+(g.partiallyObserved?'추가 근거 필요':'근거 미관측')+'</li>').join('')+'</ul></details>';
}
// R1e scores omit stop-distance bonuses/penalties entirely. Older historical
// versions are reconciled using their recorded rule without rewriting history.
function scoreReconciliation(v){
 if(!v||![v.base,v.score,v.capital_deduction,v.stop_adjustment,v.risk_deduction].every(finite))return null;
 const oldStop=v.stop_adjustment;
 return {gross:v.base,capital:v.capital_deduction,stop:oldStop,
  risk:v.risk_deduction,liquidity:v.liquidity_points??null,netDeduction:v.capital_deduction-oldStop+v.risk_deduction-(v.liquidity_points??0),
  final:v.score};
}
function reconciliationMarkup(v,compact=false){
 const s=scoreReconciliation(v);if(!s)return '';
 const n=value=>value.toFixed(1);
 const signed=value=>(value<0?'−':value>0?'+':'')+n(Math.abs(value));
 const clamped=s.gross-s.netDeduction<0||s.gross-s.netDeduction>100;
 const netLabel=s.netDeduction>0?'순감점 −'+n(s.netDeduction):
  s.netDeduction<0?'순가점 +'+n(-s.netDeduction):'가감점 0.0';
 return '<div class="u-score-reconcile'+(compact?' u-score-reconcile-compact':'')+'" aria-label="운영점수 산출 및 가감점">'+
  '<span>영역 합계 <b>'+n(s.gross)+'</b></span>'+
  '<span class="'+(s.capital>0?'u-score-deduction':'')+'">시총 '+(s.capital>0?'−':'')+n(s.capital)+'</span>'+
  (s.stop!==0?'<span class="'+(s.stop<0?'u-score-deduction':'u-score-bonus')+'">과거 모델 손절보정 '+signed(s.stop)+'</span>':'')+
  '<span class="'+(s.risk>0?'u-score-deduction':'')+'">재무위험 '+(s.risk>0?'−':'')+n(s.risk)+'</span>'+
  (Object.hasOwn(v,'liquidity_points')?'<span class="'+(s.liquidity<0?'u-score-deduction':s.liquidity>0?'u-score-bonus':'')+'">5거래일 거래대금 '+(s.liquidity===null?'미관측':signed(s.liquidity))+'</span>':'')+
  '<span class="u-score-adjustment">'+netLabel+'</span>'+
  (clamped?'<span class="u-score-clip">0~100점 범위 적용</span>':'')+
  '<strong>최종 '+n(s.final)+'점</strong></div>';
}
function regularCloseMarkup(v){
 if(!Array.isArray(v?.regular_close_recomputed_parts))return '';
 const {regular_close_continuous_sessions:sessions,regular_close_continuous_weeks:weeks,
  regular_close_weekly_asof:friday}=v;
 const parts=[];
 if(Number.isInteger(sessions)&&sessions>=90&&sessions<=260){
  if(v.regular_close_recomputed_parts.includes('daily_rsi'))parts.push('일봉 RSI');
  const periods=Array.isArray(v.regular_close_ma_periods)?
   v.regular_close_ma_periods.filter(p=>['20','60','120'].includes(p)):[];
  if(v.regular_close_recomputed_parts.includes('daily_ma_slope_turn')&&periods.length)
   parts.push('일봉 MA 전환 '+periods.join('·')+'일');
  if(v.regular_close_recomputed_parts.includes('ma20_ma60_cross_near_ma240')&&sessions===260)
   parts.push('20·60일 골든크로스 / 240일선');
  if(parts.length)parts[parts.length-1]+=' · 연속 '+sessions+'거래일';
 }
 if(Number.isInteger(weeks)&&weeks>=54&&weeks<=154&&typeof friday==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(friday)){
  const weekly=[];
  const required={'20':54,'60':94,'120':154};
  const periods=(Array.isArray(v.regular_close_weekly_ma_periods)?v.regular_close_weekly_ma_periods:['20'])
   .filter(p=>typeof p==='string'&&Object.hasOwn(required,p)&&weeks>=required[p]);
  if(v.regular_close_recomputed_parts.includes('weekly_ma_slope_turn')&&periods.length)
   weekly.push(periods.join('·')+'주 이평선 전환');
  if(v.regular_close_recomputed_parts.includes('weekly_rsi')&&weeks>=90)weekly.push('주봉 RSI');
  if(v.regular_close_recomputed_parts.includes('long_ma_position')&&weeks>=120)weekly.push('120주선 위치');
  if(weekly.length)parts.push(weekly.join(' / ')+' · '+friday+' 기준 · 연속 '+weeks+'주');
 }
 return parts.length?'<p class="u-muted">공식 KRX 종가 재산출 · '+parts.join(' / ')+'</p>':'';
}

function sessionScopeMarkup(r){
 const v=r?.v3_operational;if(!v)return '';
 const price=regularCloseMarkup(v)?
  '위에 표시한 가격 지표·기간만 공식 KRX 종가로 재산출했습니다.':
  '공식 KRX 종가 재산출 근거가 연결되지 않은 가격 지표는 원천 범위 확인 중입니다.';
 return '<p class="u-muted u-session-scope" aria-label="가격과 거래 원천 집계 범위">'+
  price+' 거래량·거래대금·OBV의 09:00~15:30 전용 집계 범위는 미확인입니다. '+
  '가격 일치나 가격 지표 재산출은 거래량·거래대금의 정규장 검증을 뜻하지 않습니다.</p>';
}

// Display observed dates, not a new scoring or eligibility rule.
function observationAge(p,marketDay){
 if(!Array.isArray(p)||!isDay(p[2])||!isDay(marketDay)||p[2]>marketDay)return null;
 return Math.round((Date.parse(marketDay+'T00:00:00Z')-Date.parse(p[2]+'T00:00:00Z'))/86400000);
}
function freshnessSummary(v,marketDay){
 const groups={daily:{count:0,older:0,maxAge:0},weekly:{count:0,older:0,maxAge:0},
  otherMarket:{count:0,older:0,maxAge:0},financial:{count:0,older:0,maxAge:0}};
 if(!isDay(marketDay))return null;
 for(const [area,ps] of Object.entries(v.parts||{}))for(const [key,p] of Object.entries(ps||{})){
  const age=observationAge(p,marketDay);if(age===null)continue;
  const cadence=['weekly_pattern','weekly_rsi','long_ma_position','weekly_ma_slope_turn','weekly_structure_increment'].includes(key)?'weekly':
   ['daily_pattern','daily_rsi','daily_ma_slope_turn','ma20_ma60_cross_near_ma240','independent_breakout_confirmation'].includes(key)?'daily':
   area==='financial'||area==='valuation'?'financial':'otherMarket';
  const g=groups[cadence];g.count++;g.maxAge=Math.max(g.maxAge,age);
  // A conservative review flag, not a determination of invalidity.
  if(cadence!=='financial'&&age>=(cadence==='weekly'?14:7))g.older++;
 }
 return groups;
}
function freshnessMarkup(v,marketDay){
 const groups=freshnessSummary(v,marketDay);if(!groups)return '';
 const names={daily:'일봉',weekly:'주봉',otherMarket:'기타 시장지표',financial:'재무·가치'};
 const info=Object.entries(groups).filter(([,g])=>g.count).map(([k,g])=>
  names[k]+' '+g.count+'개 · 최대 '+g.maxAge+'일 경과'+(g.older?' · 확인 필요 '+g.older+'개':''));
 return '<p class="u-muted">자료 시점 (시장 기준 '+esc(marketDay)+', 달력일): '+info.join(' / ')+
  ' · 일봉·기타 7일, 주봉 14일 이상은 검토 표시일 뿐 점수 변경 없음. 재무·가치 관측일은 공시일과 다를 수 있습니다. 확보배점 100은 최신성 보장이 아닙니다.</p>';
}
function markup(r,currentOnly=false){const v=r?.v3_operational;if(!v&&currentOnly)return '<p class="u-muted">현재 점수 자료 미연결 · 이전 점수를 대입하지 않습니다.</p>';if(!v)return r?.v3_operational_identity_blocked?
 '<p class="u-muted">종목명 또는 시장구분 불일치 · 이 종목의 신규 운영점수 연결만 보류합니다. 기존 모델은 비교용으로 유지합니다.</p>':
 r?.v3_operational_evidence_missing?
 '<p class="u-muted">이 종목의 신규 운영점수 근거가 현재 저장본에 없습니다. 다른 종목의 과거 점수를 대입하지 않습니다.</p>':
 '<p class="u-muted">신규 운영점수 연결 대기 · 기존 모델은 아래 비교용으로 유지합니다.</p>';
 return '<section class="u-operational-detail"><h3>'+(currentOnly?'현재 점수 · 세부 근거':'잠정 운영점수 · '+(r.v3_operational_version===VERSION?'R1e':r.v3_operational_version==='v3-stable-r1d-operational-research'?'R1d':r.v3_operational_version==='v3-stable-r1c-operational-research'?'R1c':r.v3_operational_version==='v3-stable-r1b-operational-research'?'R1b':'R1a'))+'</h3><p><strong>'+(v.score===null?'— / 100 (관측 없음·순위 제외)':v.score.toFixed(1)+' / 100')+
  '</strong> · 확보배점 '+v.available.toFixed(1)+' / 100 · 기준일 '+esc(v.asof)+' · 가장 오래된 세부 관측 '+esc(v.oldest_asof)+
  '</p>'+freshnessMarkup(v,r.v3_operational_market_asof||v.asof)+reconciliationMarkup(v)+(currentOnly?'':regularCloseMarkup(v)+sessionScopeMarkup(r))+
  '<p class="u-muted">재무 자료일 '+esc(v.risk_asof||'미확인')+' (확인된 위험 하한 · '+(v.risk_status==='partial'?'일부 확인':'위험 미확인')+')</p>'+
  (v.risk_warnings.length?'<p class="u-muted">'+v.risk_warnings.map(esc).join(' · ')+'</p>':'')+
  (currentOnly?'':'<p>기존 모델 '+(finite(v.legacy_score)?v.legacy_score.toFixed(1)+'점':'미관측')+' · 신규 '+(v.rank??'—')+'위 / 기존 '+(v.legacy_rank??'—')+'위</p>')+
  (!currentOnly&&finite(v.prior_operational_score)?'<p class="u-muted">직전 운영모델 '+v.prior_operational_score.toFixed(1)+'점 · '+(v.prior_operational_rank??'—')+'위 (점수 계산식 변경 전 비교)</p>':'')+
  '<table><thead><tr><th>영역</th><th>점수</th><th>확보/전체</th></tr></thead><tbody>'+Object.entries(BUDGET).map(([a,max])=>
   '<tr><td>'+LABELS[a]+'</td><td>'+(v.areas[a].available>0?v.areas[a].points.toFixed(2):'— (미관측)')+'</td><td>'+v.areas[a].available.toFixed(1)+' / '+max+'</td></tr>').join('')+
  (scoreReconciliation(v)?'<tr class="u-score-table-gross"><th scope="row">영역 합계 (감점 전)</th><td>'+v.base.toFixed(2)+'</td><td>'+v.available.toFixed(1)+' / 100</td></tr>'+
   '<tr class="u-score-table-deduction"><th scope="row">'+(r.v3_operational_version===VERSION?(Object.hasOwn(v,'liquidity_points')?'시총·재무위험·5일 거래대금 순가감점':'시총·재무위험 순감점 (손절 미반영)'):'시총·재무위험·과거 손절보정 순감점')+'</th><td>'+
    (scoreReconciliation(v).netDeduction>0?'−':scoreReconciliation(v).netDeduction<0?'+':'')+
    Math.abs(scoreReconciliation(v).netDeduction).toFixed(2)+'</td><td>점수 조정 (확보배점 아님)</td></tr>'+
   '<tr class="u-score-table-final"><th scope="row">최종 운영점수</th><td>'+v.score.toFixed(1)+'</td><td>/ 100</td></tr>':'')+
  '</tbody></table><p class="u-muted">영역별 표시 점수는 소수 둘째 자리로 반올림되어 합계와 약간 다를 수 있습니다. 최종점수는 반올림 전 원본으로 계산합니다.</p>'+
  missingMarkup(v)+
  '<details><summary>'+(currentOnly?'평가항목별 점수':'신규 점수 세부 근거')+'</summary>'+Object.entries(MAXES).map(([a,limits])=>'<h4>'+LABELS[a]+'</h4><ul>'+Object.entries(limits).map(([k,max])=>{const p=v.parts[a]?.[k];return '<li>'+esc(COMPONENTS[k])+': '+(p?p[0].toFixed(2):'— (미관측)')+' / '+max.toFixed(2)+' · 확보 '+(p?p[1].toFixed(2):'0.00')+'점'+(p?' · 관측일 '+esc(p[2])+(observationAge(p,r.v3_operational_market_asof||v.asof)!==null?' · '+observationAge(p,r.v3_operational_market_asof||v.asof)+'일 경과':''):' · 원천 미확보')+'</li>';}).join('')+'</ul>').join('')+
  '<p>MA 기울기 전환은 종목별 일·주봉 가격 이력이 준비된 경우에만 관측합니다. 거래 구조 12점은 완성된 장기 거래대금 자료가 있을 때만 분해하여 반영하고, 독립 돌파 확인 1.2점은 60거래일 고점 돌파 뒤 5일 이상 가격 유지가 관측된 경우에만 반영합니다. 부채 상환·반복 현금흐름 위험은 검증 중입니다. 결측을 100점으로 환산하지 않습니다.</p></details>'+
  (currentOnly?'<details class="u-price-source-details"><summary>가격·거래량 원천 검증 안내</summary>'+regularCloseMarkup(v)+sessionScopeMarkup(r)+'</details><p class="u-muted">투자성과·손절확률 미검증</p>':'<p class="u-muted">단계적 전환 모델 · 과거 성과·손절확률 미검증 · 기존 점수 이력 별도 유지</p>')+'</section>';
}
function collectionStatus(record,currentDay){
 const bands=['100','95_to_under_100','90_to_under_95','80_to_under_90','70_to_under_80','60_to_under_70','under_60'];
 if(!record||record.schema!=='v3-initial-data-collection-closeout-1'||
   record.status!=='complete_with_missing_data_excluded'||!isDay(record.asof)||
   !isDay(currentDay)||record.asof>currentDay||
   record.initial_data_collection_complete!==true||record.missing_data_excluded_from_completion!==true||
   record.all_listed_100_weight_required!==false||record.missing_values_filled_or_weights_normalized!==false||
   record.daily_refresh_continues!==true||record.investment_score_certified!==false||
   record.performance_validated!==false||record.v30b_release_ready!==false||
   !Number.isInteger(record.listed_total)||record.listed_total<1||
   !record.available_weight_distribution||Object.keys(record.available_weight_distribution).length!==bands.length||
   !bands.every(k=>Number.isInteger(record.available_weight_distribution[k])&&record.available_weight_distribution[k]>=0)||
   bands.reduce((n,k)=>n+record.available_weight_distribution[k],0)!==record.listed_total||
   !['publication_coherent','available_fcf_sources_attempted','historical_receipt_collection_complete','fixed_krx_window_extracted']
     .every(k=>record.checks?.[k]===true)||
   record.source_eligible_unfetched_fcf_company_years!==0||record.historical_receipt_completed_months!==120||
   record.fixed_krx_completed_windows!==490||record.fixed_krx_target_windows!==490)return null;
 return '초기 데이터 수집 완료 (결측 제외) · 마감 기준 '+record.asof+
   ' · 일일 자동 갱신 계속 · 정식 검증 진행 중';
}
const api={collectionStatus,observationAge,freshnessSummary,freshnessMarkup,VERSION,BUDGET,validSessionScope,sessionScopeMarkup,attach,attachAllListed,validRow,compare,composite,missingComponents,scoreReconciliation,reconciliationMarkup,regularCloseMarkup,markup};
root.V3OperationalScore=api;if(typeof module!=='undefined'&&module.exports)module.exports=api;
})(typeof window!=='undefined'?window:globalThis);
