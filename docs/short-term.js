'use strict';
const $=id=>document.getElementById(id),num=x=>typeof x==='number'&&Number.isFinite(x),pos=x=>num(x)&&x>0;
const fmt=x=>num(x)?x.toLocaleString('ko-KR',{maximumFractionDigits:2}):'미확인';
const names={body_cross:'20일선 몸통 돌파',pullback:'돌파 후 눌림목 후보',box_breakout:'수렴 후 박스 돌파',near:'20일선 접근 · 몸통 미확인'};
let rows=[],shown=30,filtered=[],date='',journal=[];
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;};
function plan(e,s,t){return [e,s,t].every(pos)&&s<e&&e<t?{e,s,t,rr:(t-e)/(e-s),risk:100*(e-s)/e,gain:100*(t/e-1)}:null;}
function build(data){
 date=data.date;
 return data.stocks.flatMap(r=>{
 if(r.price_date!==date||!pos(r.price)||!pos(r.trading_eok))return [];
 const x=r.short_term_observation,fresh=x&&x.schema==='short-term-observation-v1'&&x.asof===date?x:null;
 const old=r.v3_structural_stop_reference,ma=fresh?.ma20??(old?.asof===date?old.ma20:null),ma60=fresh?.ma60??(old?.asof===date?old.ma60:null);
 const gap=pos(ma)?100*(r.price/ma-1):null,kind=fresh?.kind||(num(gap)&&Math.abs(gap)<=5?'near':null);
 if(!kind)return [];
 return [{r,fresh,ma,ma60,kind,p:fresh?plan(fresh.entry,fresh.stop,fresh.target):null,vr:fresh?.volume_day_ratio??r.one_day_volume_ratio}];
 });
}
function search(){
 shown=30;const m=Number($('money').value),v=Number($('volume').value),rr=Number($('rr').value),risk=Number($('risk').value);
 const good=x=>!!x.p&&x.p.rr>=rr&&x.p.risk<=risk;
 filtered=rows.filter(x=>($('kind').value==='all'||x.kind===$('kind').value)&&x.r.trading_eok>=m&&num(x.vr)&&x.vr>=v&&(!$('onlyPlan').checked||good(x))).sort((a,b)=>Number(good(b))-Number(good(a))||Number(b.kind!=='near')-Number(a.kind!=='near')||b.vr-a.vr);render();
}
function field(parent,label,value){const d=el('div');d.append(el('span',label),el('b',value));parent.append(d);}
function render(){
 const host=$('results');host.replaceChildren();$('count').textContent=filtered.length+'개 관찰 후보 · 가격 조건 충족 우선, 이후 거래량 증가율순';
 for(const x of filtered.slice(0,shown)){
 const {r,p,fresh}=x,card=el('article',null,'item');card.append(el('h3',r.name+' ('+r.code+')'),el('p',names[x.kind]+' · '+r.market+' · '+(r.sector||'업종 미확인'),'sub'));
 const f=el('div',null,'fields');for(const [label,value] of [['게시 참고가',fmt(r.price)],['게시 일 거래대금(억)',fmt(r.trading_eok)],['당일 거래량 배수',fmt(x.vr)],['20일선',fmt(x.ma)],['60일선',fmt(x.ma60)],['5일 OBV 방향',fmt(fresh?.obv5_signed_share)],['몸통 상단 비율',num(fresh?.body_ratio)?fmt(fresh.body_ratio*100)+'%':'미확인'],['20일 평균 거래대금(억)',fmt(fresh?.money?.avg20_eok)],['희망가(참고)',fmt(p?.e)],['손절 참고',fmt(p?.s)],['목표 참고',fmt(p?.t)],['손익비',fmt(p?.rr)],['손절폭 %',fmt(p?.risk)],['목표 수익 %',fmt(p?.gain)]])field(f,label,value);card.append(f,el('p','목표가 선도달률: 미검증 · '+(fresh?'일봉 기반 잠정 관측':'기존 자료만 사용, 몸통 및 가격 계획 미산출'),'sub'));
 if(Array.isArray(r.risk_flags)&&r.risk_flags.length)card.append(el('p','기존 경고: '+r.risk_flags.join(' / '),'sub'));
 const edit=el('div',null,'fields'),inputs=['희망 매수가','손절가','목표가'].map((label,i)=>{const l=el('label',label),v=el('input');v.type='number';v.min='1';v.value=p?[p.e,p.s,p.t][i]:'';l.append(v);edit.append(l);return v;});card.append(edit);
 const btn=el('button','검증 기록 등록');btn.onclick=()=>{const k=plan(...inputs.map(v=>Number(v.value)));if(!k){alert('손절가 < 매수가 < 목표가를 입력하세요.');return;}const id=date+'-'+r.code+'-'+k.e+'-'+k.s+'-'+k.t;if(!journal.some(y=>y.id===id))save([...journal,{id,date,code:r.code,name:r.name,kind:x.kind,entry:k.e,stop:k.s,target:k.t,state:'매수 대기',maxHoldingSessions:10}]);};card.append(btn);host.append(card);
 }$('more').hidden=shown>=filtered.length;
}
function save(next){try{localStorage.setItem('short-term-journal-v1',JSON.stringify(next));journal=next;renderJournal();}catch{alert('브라우저 저장 실패');}}
function renderJournal(){const h=$('journal');h.replaceChildren();if(!journal.length)h.append(el('p','등록된 기록 없음'));for(const x of journal){const d=el('div',x.date+' '+x.name+' · '+fmt(x.entry)+' / '+fmt(x.stop)+' / '+fmt(x.target),'journal-row'),s=el('select');for(const v of ['매수 대기','미체결 종료','가격 도달·순서 미확인','가상 매수','목표 선도달','손절 선도달','기간 만료']){const op=el('option',v);op.value=v;s.append(op);}s.value=x.state;s.onchange=()=>save(journal.map(y=>y.id===x.id?{...y,state:s.value}:y));d.append(s);h.append(d);}}
try{const j=JSON.parse(localStorage.getItem('short-term-journal-v1')||'[]');if(Array.isArray(j))journal=j.filter(x=>x&&typeof x.id==='string');}catch{}renderJournal();
$('export').onclick=()=>{const u=URL.createObjectURL(new Blob([JSON.stringify(journal,null,2)],{type:'application/json'})),a=el('a');a.href=u;a.download='short-term-journal.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);};
$('search').onclick=search;$('more').onclick=()=>{shown+=30;render();};
fetch('data.json',{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('자료 오류');return r.json();}).then(d=>{if(d.status!=='success'||!Array.isArray(d.stocks))throw Error('자료 형식 오류');rows=build(d);const n=d.stocks.filter(r=>r.short_term_observation?.asof===d.date).length;$('status').textContent=d.date+' 기준 · 가격 이력 '+d.stocks.length+'종목 · 단타 신규 관측 '+n+'종목'+(n===0?' · 다음 정상 갱신 후 신규 관측 제공':'');search();}).catch(e=>{$('status').textContent='자료를 불러오지 못했습니다. '+e.message;});
