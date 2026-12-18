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

// Public preview: run only against synthetic fixtures or separately authorized inputs.
if(typeof module!=='undefined')module.exports={build, classifyContext, selectSearchPrices, filterRows, plan};
