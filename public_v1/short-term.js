'use strict';
function pos(x){return typeof x==='number'&&Number.isFinite(x)&&x>0}
function plan(e,s,t){return [e,s,t].every(pos)&&s<e&&e<t?{e,s,t,risk:100*(e-s)/e,gain:100*(t/e-1),rr:(t-e)/(e-s)}:null}
function build(data){
 return data.stocks.flatMap(r=>{
  const a=r.v3_structural_stop_reference;
  if(r.price_date!==data.date||!pos(r.price))return [];
  const dated=a?.asof===data.date, volumeKnown=pos(r.one_day_volume_ratio);
  const price=r.price, signals=[...(r.patterns||[]),...(r.signals||[])].filter(s=>typeof s==='string');
  const breakoutSignals=signals.filter(s=>/돌파/.test(s)&&!(/미확인|실패|주의|대기|예정|접근|후보|이탈/.test(s)));
  const breakout=breakoutSignals.length>0, geometry=r.pattern_research?.asof===data.date?r.pattern_research.pattern_geometry:null;
  if(!breakout&&!dated)return [];
  const reversal=!!(r.divergence||geometry?.falling_wedge_candidate||geometry?.inverse_head_shoulders_breakout_candidate||signals.some(s=>/하락쐐기|역헤드|이중바닥|반등/.test(s)));
  const near=dated&&pos(a.ma20)&&Math.abs(price/a.ma20-1)<=.05;
  const rising=r.obv_rising===true;
  const necklines=r.pattern_research?.asof===data.date?(r.pattern_research.patterns||[]).filter(p=>/breakout|confirmed/.test(String(p.stage))&&!/unconfirmed|not_confirmed|failed/.test(String(p.stage))).map(p=>['돌파 패턴 목선',p.reference_neckline]):[];
  const support=(dated?[['20일선',a.ma20],['60일선',a.ma60],['하단 매물대 상단',a.lower_volume_zone?.upper]]:[]).filter(([,x])=>pos(x)&&x<=price&&x>=price*.92);
  const shortSupport=[...support.filter(([k])=>k!=='60일선'),...(dated?[['확인된 스윙 저점',a.confirmed_swing_low]]:[]),...necklines].filter(([,x])=>pos(x)&&x<=price&&x>=price*.92).sort((a,b)=>b[1]-a[1]);
  const targets=[...(dated?[['기존 저항가',r.reference_resistance],['20일선',a.ma20],['60일선',a.ma60]]:[]),...(r.pattern_research?.asof===data.date?(r.pattern_research.patterns||[]).map(p=>['패턴 목선',p.reference_neckline]):[])].filter(([,x])=>pos(x)&&x>price).sort((a,b)=>a[1]-b[1]);
  const stop=dated?(pos(r.stop_line)?r.stop_line:a.reference_line):null;
  if(!breakout&&(!pos(stop)||!targets.length||(!reversal&&!near&&!rising)))return [];
  const [targetBasis,t]=targets[0]||[];
  const second=targets.find(([,v])=>Math.round(v)>Math.round(t));
  const entries=[['종가',price],...support,...(breakout?shortSupport:[])];
  const plans=dated&&targets.length?entries.map(([entryBasis,e])=>{
   const level=breakout?shortSupport.find(([,v])=>v<=e):null;
   const s=level?Math.floor(level[1]*.99):Math.floor(stop||0);
   return {entryBasis,targetBasis,stopBasis:level?level[0]+' -1% 완충':'기존 손절 참고선',p:plan(Math.round(e),s,Math.round(t))};
  }).filter(x=>x.p&&x.p.t>price&&x.p.gain<=25):[];
  const kinds=[...(breakout?['breakout']:[]),...(reversal?['reversal']:[]),...(near||support.length?['pullback']:[]),...(rising?['obv']:[])];
  if(!plans.length&&!breakout)return [];
  const reasons=[...new Set([...breakoutSignals,...signals])].slice(0,3);
  if(rising)reasons.push('OBV 상승');if(r.divergence)reasons.push('OBV/가격 다이버전스 지표');if(near)reasons.push('20일선 ±5% 접근');
  const score=(volumeKnown?Math.min(3,r.one_day_volume_ratio)*10:0)+(rising?10:0)+(breakout?12:0)+(reversal?8:0)+(near?5:0)+(typeof r.relative20==='number'?Math.max(-10,Math.min(10,r.relative20/2)):0);
  return [{r,plans,kinds,reasons,score,second}];
 });
}
function candleContext(r,date){
 const obs=r.short_term_observation, c=obs?.candle_context;
 if(r.price_date!==date||obs?.asof!==date||c?.asof!==date||c.schema!=='short-term-candle-context-v1')return null;
 const finite=x=>typeof x==='number'&&Number.isFinite(x);
 const validPct=x=>finite(x)&&x>=0&&x<=100;
 const validBar=x=>x&&finite(x.volume_ratio20)&&x.volume_ratio20>0&&['upper_wick_pct','close_position_pct','body_pct'].every(k=>x[k]===null||validPct(x[k]));
 if(!validBar(c.latest))return null;
 const validEvent=e=>validBar(e)&&typeof e.date==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(e.date)&&e.date<=date&&Number.isInteger(e.age_sessions)&&e.age_sessions>=0&&e.age_sessions<10&&e.volume_ratio20>=2&&['bottom','top','other'].includes(e.location)&&e.followup;
 const validWindow=(w,d)=>w&&['volume_vs_event_pct','close_change_pct','min_low_vs_event_pct','max_high_vs_event_pct'].every(k=>finite(w[k]))&&['higher_high_days','higher_low_days','lower_high_days','lower_low_days'].every(k=>Number.isInteger(w[k])&&w[k]>=0&&w[k]<=d);
 const normalize=e=>validEvent(e)?{...e,followup:Object.fromEntries([1,3,5].map(d=>[d,e.age_sessions>=d&&validWindow(e.followup[d],d)?e.followup[d]:null]))}:null;
 const wick=normalize(c.latest_long_upper_wick_spike);
 return {latest:c.latest,spike:normalize(c.latest_spike),wick:wick&&wick.upper_wick_pct>=50?wick:null};
}
function classifyContext(r,date,existingKinds=[]){
 const num=x=>typeof x==='number'&&Number.isFinite(x);
 const positive=x=>num(x)&&x>0;
 const dated=x=>x?.asof===date?x:null;
 const a=dated(r.v3_structural_stop_reference),path=dated(r.v3_unscored_path_observations),obs=dated(r.short_term_observation),pat=dated(r.pattern_research);
 if(r.price_date!==date||!positive(r.price))return {kinds:[],evidence:[],note:'기준일 가격 미확인 · 윗꼬리/후속 일봉 미확인'};
 const kinds=[],evidence=[],candles=candleContext(r,date);
 const recent=path?.recent60_close_change_pct,prior=path?.prior60_close_change_pct;
 const nearLow=positive(a?.low60)&&r.price>=a.low60&&r.price/a.low60<=1.12;
 const down=(num(recent)&&recent<=-10)||(num(prior)&&prior<=-10);
 const bottom=nearLow&&down;
 const high=num(r.high52_gap)&&r.high52_gap>=-10;
 const up=(num(recent)&&recent>=10)||(num(prior)&&prior>=10);
 const spike=num(r.one_day_volume_ratio)&&r.one_day_volume_ratio>=2;
 const easing=num(obs?.volume5_vs_prior15)&&obs.volume5_vs_prior15<=.8;
 const convergence=positive(a?.ma20)&&positive(a?.ma60)&&Math.abs(a.ma20/a.ma60-1)<=.03;
 const geometry=pat?.pattern_geometry;
 const reversal=existingKinds.includes('reversal')||geometry?.falling_wedge_candidate===true||geometry?.inverse_head_shoulders_breakout_candidate===true;
 const breakout=existingKinds.includes('breakout');
 const pastHold=num(path?.post_spike_price_hold_with_volume_easing_events)&&path.post_spike_price_hold_with_volume_easing_events>0;
 if(bottom&&spike&&!breakout)kinds.push('context_a');
 if(bottom&&convergence&&easing&&!breakout)kinds.push('context_b');
 if(breakout)kinds.push('context_c');
 if(up&&geometry?.post_rise_consolidation_candidate===true&&easing&&!breakout)kinds.push('context_d');
 if(num(r.price20)&&r.price20<=-10&&(reversal||(num(pat?.rsi14)&&pat.rsi14<=35)))kinds.push('context_e');
 if(high&&up&&spike&&!breakout)kinds.push('context_f');
 if(candles?.wick){
  kinds.push('context_wick');
  const w=candles.wick;
  if(w.location==='bottom'&&!kinds.includes('context_a')&&!breakout)kinds.push('context_a');
  if(w.location==='top'&&!kinds.includes('context_f'))kinds.push('context_f');
 }
 if(bottom)evidence.push('60일 저점 12% 이내 + 최근/직전 60일 하락');
 if(high)evidence.push('52주 고점 10% 이내');
 if(up)evidence.push('최근/직전 60일 상승 10% 이상');
 if(spike)evidence.push('당일 거래량 2배 이상');
 if(convergence)evidence.push('20·60일선 이격 3% 이내');
 if(easing)evidence.push('최근 5일 거래량/직전 15일 ≤0.8 (급증 직후 여부 미확인)');
 if(pastHold)evidence.push('과거 121일 내 급증 후 가격 유지·거래량 완화 관측 '+path.post_spike_price_hold_with_volume_easing_events+'건 (발생일 미확인)');
 if(r.obv_rising===true)evidence.push('OBV 상승 지표');
 if(pat?.rsi_bullish_divergence_recent===true)evidence.push('RSI 상승 다이버전스 후보');
 return {kinds,evidence,candles,note:candles?'잠정 연구 분류 · 기존 일봉 원천 정규장·기업행위 미검증 · 점수 및 매수조건 변경 없음': '잠정 연구 분류 · 윗꼬리/후속 일봉 계산값 미확인 · 과거 시세 정규장·기업행위 추가 검증 필요'};
}
const contextLabels={context_a:'A 초기 매집 가능성 후보',context_b:'B 상승 준비 후보',context_c:'C 추세 돌파형',context_d:'D 눌림목형',context_e:'E 낙폭과대 반등 후보',context_f:'F 고점권 대량거래 경계',context_wick:'대량 거래 긴 윗꼬리 관찰'};
function selectSearchPrices(data){
 return data.stocks.map(r=>{
  const current=r.price_date===data.date&&pos(r.price);
  return {...r,price:current?r.price:null,short_term_price_available:current};
 });
}
function filterRows(rows,f){
 return rows.filter(x=>f.kind==='all'||x.kinds.includes(f.kind)).flatMap(x=>{
 const moneyKnown=typeof x.r.trading_eok==='number'&&Number.isFinite(x.r.trading_eok)&&x.r.trading_eok>=0;
 const volumeKnown=typeof x.r.one_day_volume_ratio==='number'&&Number.isFinite(x.r.one_day_volume_ratio)&&x.r.one_day_volume_ratio>=0;
 const moneyPass=f.money===0||(moneyKnown&&x.r.trading_eok>=f.money), volumePass=f.volume===0||(volumeKnown&&x.r.one_day_volume_ratio>=f.volume);
 const best=x.plans.find(y=>y.p.rr>=f.rr&&y.p.risk<=f.risk);
 const pricePending=x.r.short_term_price_available===false;
 const missing=pricePending||(!moneyKnown&&f.money>0)||(!volumeKnown&&f.volume>0);
 const observedFail=(moneyKnown&&!moneyPass)||(volumeKnown&&!volumePass);
 if(best&&moneyPass&&volumePass&&!pricePending)return [{...x,...best,passes:true,pending:false}];
 if(best&&missing&&!observedFail)return [{...x,...best,passes:false,pending:true}];
 if(f.kind==='breakout'||f.kind.startsWith('context_'))return [{...x,...(x.plans[0]||{}),passes:false,pending:false}];
 return [];
 }).sort((a,b)=>Number(b.passes)-Number(a.passes)||Number(b.pending)-Number(a.pending)||b.score-a.score||(b.p?.rr??0)-(a.p?.rr??0)||(a.p?.risk??Infinity)-(b.p?.risk??Infinity)||a.r.code.localeCompare(b.r.code));
}
const $=id=>document.getElementById(id);
const fmt=x=>typeof x==='number'&&Number.isFinite(x)?x.toLocaleString('ko-KR',{maximumFractionDigits:2}):'미확인';
const metric=(x,unit)=>typeof x==='number'&&Number.isFinite(x)?fmt(x)+unit:'미확인';
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;};
let rows=[],contextRows=[],universe=[],filtered=[],shown=30,defaultCount=0,mode='filter';
const defaults={kind:'all',money:30,volume:1.3,rr:2,risk:5};
function matches(r,q){return [r.name,r.code].some(v=>String(v??'').toLowerCase().includes(q.toLowerCase()));}
function setFilters(f){Object.entries(f).forEach(([k,v])=>{$(k).value=v;});}
function search(){
 const f={kind:$('kind').value,money:Number($('money').value),volume:Number($('volume').value),rr:Number($('rr').value),risk:Number($('risk').value)};
 if(![f.money,f.volume,f.rr,f.risk].every(x=>Number.isFinite(x)&&x>=0)){$('count').textContent='검색 조건을 확인하세요.';$('results').replaceChildren();$('more').hidden=true;return;}
 shown=30;
 const q=$('query').value.trim();
 mode=q?'name':f.kind==='breakout'?'breakout':f.kind.startsWith('context_')?'context':'filter';
 if(q){
  const known=new Map(contextRows.map(x=>[x.r.code,x]));
  filtered=universe.filter(r=>matches(r,q)).map(r=>{const x=known.get(r.code);if(!x)return {r};const best=x.plans.find(y=>y.p.rr>=defaults.rr&&y.p.risk<=defaults.risk)||x.plans[0];return {...x,...best};});
 }else filtered=filterRows(mode==='context'?contextRows:rows,f);
 render();
}
function renderCandleContext(card,c){
 const pct=x=>typeof x==='number'&&Number.isFinite(x)?fmt(x)+'%':'미확인';
 const bar=x=>'윗꼬리 '+pct(x.upper_wick_pct)+' · 종가 위치 '+pct(x.close_position_pct)+' · 몸통 '+pct(x.body_pct)+' · 거래량 '+fmt(x.volume_ratio20)+'배';
 const loc={bottom:'60일 하락·저점권',top:'60일 상승·고점권',other:'기타 위치'};
 card.append(el('p','최신 일봉(잠정): '+bar(c.latest),'sub'));
 const events=[['최근 대량 거래',c.spike],['최근 대량 거래 긴 윗꼬리',c.wick]].filter(([,e],i)=>e&&(i===0||e.date!==c.spike?.date));
 if(!events.length){card.append(el('p','최근 10거래일 대량 거래(20일 평균 2배 이상) 없음','sub'));return;}
 for(const [label,e] of events){
  const long=e.upper_wick_pct>=50;
  card.append(el('p',label+(long?' · 긴 윗꼬리':'')+' '+e.date+' ('+e.age_sessions+'거래일 전) · '+loc[e.location]+' · '+bar(e),'reason'));
  for(const d of [1,3,5]){
   const f=e.followup[d];
   if(!f){card.append(el('p',d+'일 후: '+(e.age_sessions<d?'관찰 기간 미도래':'미확인'),'sub'));continue;}
   card.append(el('p',d+'일 후 · 거래량 '+pct(f.volume_vs_event_pct)+' (급증일 대비) · 종가 '+pct(f.close_change_pct)+' · 최저가 '+pct(f.min_low_vs_event_pct)+' · 최고가 '+pct(f.max_high_vs_event_pct)+' (급증일 각 가격 대비) · 고점 상승/하락 '+f.higher_high_days+'/'+f.lower_high_days+'일 · 저점 상승/하락 '+f.higher_low_days+'/'+f.lower_low_days+'일 · 종가 상승분 유지 '+pct(f.close_gain_retention_pct)+' · 장중 상승분 유지 '+pct(f.intraday_gain_retention_pct),'sub'));
  }
  if(long){
   const lastDays=[5,3,1].find(d=>e.followup[d]);const last=e.followup[lastDays];
   const hint=e.location==='top'?'고점권 대량 거래 긴 윗꼬리: 매도 압력 경계':e.location==='bottom'?'저점권 대량 거래 긴 윗꼬리: 매물 소화 가능성 관찰':'추세상 위치 불명확: 추가 확인';
   card.append(el('p',hint+(last?(' · '+lastDays+'일 관찰 구간'+(last.min_low_vs_event_pct<0?' · 급증일 저가 하회 관측':last.volume_vs_event_pct<=85?' · 저가 유지·거래량 완화 관측':' · 저가 유지 관측')):' · 후속 관찰 대기')+' · 실제 매집 확정 아님','warning'));
  }
 }
}
function render(){
 const host=$('results');host.replaceChildren();
 $('count').textContent=filtered.length+'종목 · '+(mode==='name'?'종목명/코드 직접 검색 (조건 무시)':(mode==='breakout'?'돌파 신호 전체 · ':mode==='context'?'연구 유형 전체 · ':'검색 결과 · ')+'현재 조건 충족 '+filtered.filter(x=>x.passes).length+'종목 / 자료 확인 대기 '+filtered.filter(x=>x.pending).length+'종목'+(mode==='breakout'||mode==='context'?' / 미충족 '+filtered.filter(x=>!x.passes&&!x.pending).length+'종목':''));
 if(!filtered.length)host.append(el('p',mode==='name'?'일치하는 종목이 없습니다.':mode==='breakout'?'게시 데이터에서 돌파 신호가 확인되지 않았습니다.':mode==='context'?'현재 자료에서 해당 잠정 유형 후보를 확인하지 못했습니다.':'가격·손익비 조건을 모두 충족하는 종목이 없습니다. 검색 조건을 조정하세요.'));
 for(const x of filtered.slice(0,shown)){
 const {r,p}=x,card=el('article',null,'item');
 const heading=el('div',null,'heading');const pricePending=r.short_term_price_available===false;const priceLabel='오전 게시본 종가';const acceptable=!pricePending&&p&&p.rr>=defaults.rr&&p.risk<=defaults.risk&&r.trading_eok>=defaults.money&&r.one_day_volume_ratio>=defaults.volume;const waiting=!!p&&p.rr>=defaults.rr&&p.risk<=defaults.risk&&(r.trading_eok==null||r.one_day_volume_ratio==null)&&!(r.trading_eok!=null&&r.trading_eok<defaults.money)&&!(r.one_day_volume_ratio!=null&&r.one_day_volume_ratio<defaults.volume);heading.append(el('h3',r.name+' ('+r.code+')'),el('strong',pricePending?'기준일 종가 미확인':waiting?'자료 확인 대기':!acceptable?'관망':x.entryBasis==='종가'?'매수 검토':'눌림목 대기','decision'));card.append(heading);

 const types=x.context?.kinds.map(k=>contextLabels[k]).filter(Boolean)||[];
 const reasons=x.reasons||[];
 const contextEvidence=x.context?.evidence||[];
 const summaryReasons=[...new Set([...(mode==='context'?types:[]),...reasons,...types,...contextEvidence].filter(Boolean))].slice(0,3);
 const brief=summaryReasons.join(' · ')||(p?'이동평균선 지지 후보':'추천 근거 미확인');
 card.append(el('p',brief,'reason-summary'));
 const priceInfo=[r.market,priceLabel+' '+(pos(r.price)?fmt(r.price)+'원':'미확인'),'거래대금 '+metric(r.trading_eok,'억'),'거래량 '+metric(r.one_day_volume_ratio,'배')].filter(Boolean).join(' · ');
 card.append(el('p',priceInfo,'sub'));
 const trade=el('div',null,'trade-grid'),prices=el('div',null,'price-grid'),metrics=el('div',null,'price-grid metrics');
 const secondCandidate=x.second?Math.round(x.second[1]):null;
 const second=p&&pos(secondCandidate)&&secondCandidate/p.e-1<=.25?secondCandidate:null;
 const priceItems=[['매수 진입가',p?.e,'entry'],['손절 참고가',p?.s,'loss'],['1차 목표가',p?.t,'gain'],['2차 목표가',second,'gain']];
 for(const [label,v,cls] of priceItems){
  const d=el('div',null,'price-value');
  d.append(el('span',label),el('strong',pos(v)?fmt(v)+'원':'산출 불가',pos(v)?cls:'unavailable-value'));
  if(label==='2차 목표가'&&pos(v))d.append(el('small','+'+((v/p.e-1)*100).toFixed(1)+'%'));
  prices.append(d);
 }
 for(const [label,v,cls] of [['예상 손실률',p?'-'+p.risk.toFixed(1)+'%':'미확인','loss'],['1차 목표 수익률',p?'+'+p.gain.toFixed(1)+'%':'미확인','gain'],['손익비',p?p.rr.toFixed(2)+' : 1':'미확인','ratio']]){
  const d=el('div');d.append(el('span',label),el('strong',v,p?cls:'unavailable-value'));metrics.append(d);
 }
 trade.append(prices,metrics);card.append(trade);
 if(!p)card.append(el('p','자동 가격 산출 불가 · 가격·지지/저항 또는 신호 조건 부족','critical-status'));
 else if(!acceptable)card.append(el('p',pricePending?'기준일 종가 미확인 · 조건 충족 제외':waiting?'거래대금 또는 거래량 미확인 · 가격 참고용':'기본 매수조건 미충족 · 가격 참고용','critical-status'));
 if(mode==='context'||mode==='breakout')card.append(el('p',x.passes?'현재 검색조건 충족':x.pending?'자료 확인 대기':'현재 검색조건 미충족 · 관찰용','sub'));
 const warnings=(r.risk_flags||[]).filter(s=>typeof s==='string'&&/추격|위험|주의/.test(s));
 if(warnings.length)card.append(el('p','위험·주의 '+warnings.length+'건 · 상세 확인 필요','critical-status'));
 const details=el('details',null,'stock-details');
 details.append(el('summary','상세 분석 · 산출 근거 · 관찰 내용'+(warnings.length?' · 위험 '+warnings.length+'건':'')));
 const detail=el('div',null,'detail-body');
 if(reasons.length)detail.append(el('p','추천 근거: '+reasons.join(' · '),'reason'));
 if(x.context){
  detail.append(el('p',types.length?types.join(' · '):'추세상 위치 유형 미확인','reason'));
  if(contextEvidence.length)detail.append(el('p',contextEvidence.join(' · '),'sub'));
  if(x.context.candles)renderCandleContext(detail,x.context.candles);
  detail.append(el('p',x.context.note,'warning'));
 }
 if(x.kinds?.includes('breakout'))detail.append(el('p','돌파 신호 · '+(mode==='breakout'?(x.passes?'현재 검색조건 충족':x.pending?'자료 확인 대기':'현재 검색조건 미충족'):'게시 데이터 기준'),'reason'));
 if(p)detail.append(el('p','자동 산출 근거: '+x.entryBasis+' / '+x.stopBasis+' / '+x.targetBasis+(second?' / 2차 '+x.second[0]:' / 단기 범위 내 추가 저항 미확인'),'sub'));
 else detail.append(el('p','자동 가격 산출 불가 · 기준일/가격/거래량/지지·저항 또는 신호 조건 부족','warning'));
 if(warnings.length)detail.append(el('p',warnings.join(' · '),'warning'));
 details.append(detail);card.append(details);host.append(card);
 }$('more').hidden=shown>=filtered.length;
}
$('search').onclick=search;$('more').onclick=()=>{shown+=30;render();};$('reset').onclick=()=>{$('query').value='';setFilters(defaults);search();};$('clear').onclick=()=>{$('query').value='';setFilters({kind:'all',money:0,volume:0,rr:0,risk:100});search();};$('query').addEventListener('keydown',e=>{if(e.key==='Enter')search();});
async function load(){
 const options={cache:'no-store'};
 const market=await fetch('short-term-data.json',options);
 if(!market.ok)throw Error('자료 오류');
 const data=await market.json();
 if(data.status!=='success'||!Array.isArray(data.stocks)||!data.date)throw Error('자료 형식 오류');
 universe=selectSearchPrices(data);
 const available=universe.filter(r=>r.short_term_price_available).length;
 rows=build({...data,stocks:universe});
 const known=new Map(rows.map(x=>[x.r.code,x]));
 contextRows=universe.map(r=>{const x=known.get(r.code)||{r,plans:[],kinds:[],reasons:[],score:0};const context=classifyContext(r,data.date,x.kinds);return {...x,context,kinds:[...x.kinds,...context.kinds]};});
 const contexts=new Map(contextRows.map(x=>[x.r.code,x.context]));rows=rows.map(x=>({...x,context:contexts.get(x.r.code)}));
 defaultCount=filterRows(rows,defaults).filter(x=>x.passes).length;
 const missingMoney=universe.filter(r=>r.trading_eok==null).length;
 const eligible=rows.filter(x=>x.plans.length).length;
 $('status').textContent=data.date+' 오전 게시본 종가 '+fmt(available)+'/'+fmt(universe.length)+'종목'+
  (data.price_regular_session_verified===true?' · 원천 정규장 검증 완료':' · 원천 정규장 여부 별도 미검증')+
  (available<universe.length?' · 기준일 종가 미확인 '+fmt(universe.length-available)+'종목':'')+
  (missingMoney?' · 거래대금 미확인 '+fmt(missingMoney)+'종목':'');
 $('total').textContent=fmt(universe.length)+'종목';
 $('eligible').textContent=fmt(eligible)+'종목';
 $('default-count').textContent=fmt(defaultCount)+'종목';
 $('unavailable').textContent=fmt(universe.length-eligible)+'종목';
 search();
}
load().catch(e=>{$('status').textContent='자료를 불러오지 못했습니다. '+e.message;});
