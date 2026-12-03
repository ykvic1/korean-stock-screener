'use strict';
function pos(x){return typeof x==='number'&&Number.isFinite(x)&&x>0}
function plan(e,s,t){return [e,s,t].every(pos)&&s<e&&e<t?{e,s,t,risk:100*(e-s)/e,gain:100*(t/e-1),rr:(t-e)/(e-s)}:null}
function build(data){
 return data.stocks.flatMap(r=>{
  const a=r.v3_structural_stop_reference;
  if(r.price_date!==data.date||a?.asof!==data.date||!pos(r.price)||!pos(r.trading_eok)||!pos(r.one_day_volume_ratio))return [];
  const price=r.price, signals=[...(r.patterns||[]),...(r.signals||[])].filter(s=>typeof s==='string');
  const breakout=signals.some(s=>/돌파/.test(s)), geometry=r.pattern_research?.asof===data.date?r.pattern_research.pattern_geometry:null;
  const reversal=!!(r.divergence||geometry?.falling_wedge_candidate||geometry?.inverse_head_shoulders_breakout_candidate||signals.some(s=>/하락쐐기|역헤드|이중바닥|반등/.test(s)));
  const near=pos(a.ma20)&&Math.abs(price/a.ma20-1)<=.05;
  const rising=r.obv_rising===true;
  const support=[['20일선',a.ma20],['60일선',a.ma60],['하단 매물대 상단',a.lower_volume_zone?.upper]].filter(([,x])=>pos(x)&&x<=price&&x>=price*.92);
  const targets=[['기존 저항가',r.reference_resistance],['20일선',a.ma20],['60일선',a.ma60],...(r.pattern_research?.asof===data.date?(r.pattern_research.patterns||[]).map(p=>['패턴 목선',p.reference_neckline]):[])].filter(([,x])=>pos(x)&&x>price).sort((a,b)=>a[1]-b[1]);
  const stop=pos(r.stop_line)?r.stop_line:a.reference_line;
  if(!pos(stop)||!targets.length||(!breakout&&!reversal&&!near&&!rising))return [];
  const [targetBasis,t]=targets[0];
  const second=targets.find(([,v])=>Math.round(v)>Math.round(t));
  const plans=[['종가',price],...support].map(([entryBasis,e])=>({entryBasis,targetBasis,p:plan(Math.round(e),Math.floor(stop),Math.round(t))})).filter(x=>x.p&&x.p.t>price&&x.p.gain<=25);
  const kinds=[...(breakout?['breakout']:[]),...(reversal?['reversal']:[]),...(near||support.length?['pullback']:[]),...(rising?['obv']:[])];
  if(!plans.length)return [];
  const reasons=[...new Set(signals)].slice(0,3);
  if(rising)reasons.push('OBV 상승');if(r.divergence)reasons.push('OBV/가격 다이버전스 지표');if(near)reasons.push('20일선 ±5% 접근');
  const score=Math.min(3,r.one_day_volume_ratio)*10+(rising?10:0)+(breakout?12:0)+(reversal?8:0)+(near?5:0)+(typeof r.relative20==='number'?Math.max(-10,Math.min(10,r.relative20/2)):0);
  return [{r,plans,kinds,reasons,score,second}];
 });
}
function filterRows(rows,f){
 return rows.filter(x=>(f.kind==='all'||x.kinds.includes(f.kind))&&x.r.trading_eok>=f.money&&x.r.one_day_volume_ratio>=f.volume).flatMap(x=>{
 const best=x.plans.find(y=>y.p.rr>=f.rr&&y.p.risk<=f.risk);
 return best?[{...x,...best}]:[];
 }).sort((a,b)=>b.score-a.score||b.p.rr-a.p.rr||a.p.risk-b.p.risk||a.r.code.localeCompare(b.r.code));
}
const $=id=>document.getElementById(id);
const fmt=x=>x.toLocaleString('ko-KR',{maximumFractionDigits:2});
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;};
let rows=[],universe=[],filtered=[],shown=30,defaultCount=0,mode='filter';
const defaults={kind:'all',money:30,volume:1.3,rr:2,risk:5};
function matches(r,q){return [r.name,r.code].some(v=>String(v??'').toLowerCase().includes(q.toLowerCase()));}
function setFilters(f){Object.entries(f).forEach(([k,v])=>{$(k).value=v;});}
function search(){
 const f={kind:$('kind').value,money:Number($('money').value),volume:Number($('volume').value),rr:Number($('rr').value),risk:Number($('risk').value)};
 if(![f.money,f.volume,f.rr,f.risk].every(x=>Number.isFinite(x)&&x>=0)){$('count').textContent='검색 조건을 확인하세요.';$('results').replaceChildren();$('more').hidden=true;return;}
 shown=30;
 const q=$('query').value.trim();
 mode=q?'name':'filter';
 if(q){
  const known=new Map(rows.map(x=>[x.r.code,x]));
  filtered=universe.filter(r=>matches(r,q)).map(r=>{const x=known.get(r.code);if(!x)return {r};const best=x.plans.find(y=>y.p.rr>=defaults.rr&&y.p.risk<=defaults.risk)||x.plans[0];return {...x,...best};});
 }else filtered=filterRows(rows,f);
 render();
}
function render(){
 const host=$('results');host.replaceChildren();
 $('count').textContent=filtered.length+'종목 · '+(mode==='name'?'종목명/코드 직접 검색 (조건 무시)':'현재 검색조건 충족 · 거래량/차트/OBV/상대강도 우선순위');
 if(!filtered.length)host.append(el('p',mode==='name'?'일치하는 종목이 없습니다.':'가격·손익비 조건을 모두 충족하는 종목이 없습니다. 검색 조건을 조정하세요.'));
 for(const x of filtered.slice(0,shown)){
 const {r,p}=x,card=el('article',null,'item');
 const heading=el('div',null,'heading');const acceptable=p&&p.rr>=defaults.rr&&p.risk<=defaults.risk&&r.trading_eok>=defaults.money&&r.one_day_volume_ratio>=defaults.volume;heading.append(el('h3',r.name+' ('+r.code+')'),el('strong',!acceptable?'관망':x.entryBasis==='종가'?'매수 검토':'눌림목 대기','decision'));card.append(heading);
 if(!p){card.append(el('p','자동 가격 산출 불가 · 기준일/가격/거래량/지지·저항 또는 신호 조건 부족','warning'));if(pos(r.price))card.append(el('p','게시 기준가 '+fmt(r.price)+'원','sub'));host.append(card);continue;}
 card.append(el('p',r.market+' · 기준가 '+fmt(r.price)+'원 · 거래대금 '+fmt(r.trading_eok)+'억 · 거래량 '+fmt(r.one_day_volume_ratio)+'배','sub'));
 card.append(el('p',x.reasons.join(' · ')||'이동평균선 지지 후보','reason'));
 const prices=el('div',null,'price-grid'),metrics=el('div',null,'price-grid metrics');
 const secondCandidate=x.second?Math.round(x.second[1]):null;
 const second=pos(secondCandidate)&&secondCandidate/p.e-1<=.25?secondCandidate:null;
 const priceItems=[['추천 매수 진입가',p.e,'entry'],['손절 참고가',p.s,'loss'],['1차 목표가',p.t,'gain'],['2차 목표가',second,'gain']];
 for(const [label,v,cls] of priceItems){const d=el('div',null,'price-value');d.append(el('span',label),el('strong',pos(v)?fmt(v)+'원':'산출 불가',cls));if(label==='2차 목표가'&&pos(v))d.append(el('small','+'+((v/p.e-1)*100).toFixed(1)+'%'));prices.append(d);}
 for(const [label,v,cls] of [['예상 손실률','-'+p.risk.toFixed(1)+'%','loss'],['1차 목표 수익률','+'+p.gain.toFixed(1)+'%','gain'],['손익비',p.rr.toFixed(2)+' : 1','ratio']]){const d=el('div');d.append(el('span',label),el('strong',v,cls));metrics.append(d);}
 card.append(prices,metrics,el('p','자동 산출 근거: '+x.entryBasis+' / 기존 손절 참고선 / '+x.targetBasis+(second?' / 2차 '+x.second[0]: ' / 단기 범위 내 추가 저항 미확인'),'sub'));
 if(!acceptable)card.append(el('p','기본 매수조건 미충족 · 가격 참고용','warning'));
 const warnings=(r.risk_flags||[]).filter(s=>typeof s==='string'&&/추격|위험|주의/.test(s));if(warnings.length)card.append(el('p',warnings.join(' · '),'warning'));
 host.append(card);
 }$('more').hidden=shown>=filtered.length;
}
$('search').onclick=search;$('more').onclick=()=>{shown+=30;render();};$('reset').onclick=()=>{$('query').value='';setFilters(defaults);search();};$('clear').onclick=()=>{$('query').value='';setFilters({kind:'all',money:0,volume:0,rr:0,risk:100});search();};$('query').addEventListener('keydown',e=>{if(e.key==='Enter')search();});
fetch('data.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('자료 오류');return r.json();}).then(d=>{if(d.status!=='success'||!Array.isArray(d.stocks)||!d.date)throw Error('자료 형식 오류');universe=d.stocks;rows=build(d);defaultCount=filterRows(rows,defaults).length;$('status').textContent=d.date+' 종가 기준';$('total').textContent=fmt(universe.length)+'종목';$('eligible').textContent=fmt(rows.length)+'종목';$('default-count').textContent=fmt(defaultCount)+'종목';$('unavailable').textContent=fmt(universe.length-rows.length)+'종목';search();}).catch(e=>{$('status').textContent='자료를 불러오지 못했습니다. '+e.message;});
