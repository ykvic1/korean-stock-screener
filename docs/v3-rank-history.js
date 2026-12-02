(function(root){
'use strict';
const VERSION='v3-stable-r1e-operational-research';
const SCHEMA='v3-rank-history-1';
const validDay=d=>typeof d==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(d);
const validRank=n=>Number.isInteger(n)&&n>0&&n<=10000;
const validCode=c=>typeof c==='string'&&/^[0-9A-Z]{6}$/.test(c);
let history=null, current=null;
function validate(data){
 if(data?.schema!==SCHEMA||data.version!==VERSION||!Array.isArray(data.days)||data.days.length>21)return null;
 let prev='';
 for(const d of data.days){
  if(!validDay(d.asof)||d.asof<=prev||!d.ranks||typeof d.ranks!=='object'||Array.isArray(d.ranks))return null;
  prev=d.asof;
  const values=Object.entries(d.ranks);
  if(d.source_digest===null){if(values.length)return null;continue;}
  if(typeof d.source_digest!=='string'||!/^[a-f0-9]{64}$/.test(d.source_digest)||
   !values.length||values.length>10000||values.some(([c,n])=>!validCode(c)||!validRank(n))||
   new Set(values.map(x=>x[1])).size!==values.length||Math.max(...values.map(x=>x[1]))!==values.length)return null;
 }
 return data;
}
async function load(){
 try{
  const c=new AbortController(),timer=setTimeout(()=>c.abort(),3500);
  try{
   const res=await root.fetch('v3-rank-history.json',{cache:'no-store',signal:c.signal});
   return res.ok?validate(await res.json()):null;
  }finally{clearTimeout(timer);}
 }catch(_){return null;}
}
function configure(data,report){
 history=validate(data);
 current=report?.version===VERSION&&validDay(report.asof)?{asof:report.asof,version:report.version}:null;
}
function series(r,data=history,now=current){
 if(!now||now.version!==VERSION||!validDay(now.asof)||!validCode(r?.code)||r.v3_operational_version!==VERSION||!r.v3_operational)return [];
 const map=new Map((data?.days||[]).filter(d=>d.asof<=now.asof).map(d=>[d.asof,d.ranks[r.code]??null]));
 // Exact same-date live report wins, including the case that the issuer is now unranked.
 map.set(now.asof,validRank(r.v3_operational.rank)?r.v3_operational.rank:null);
 return [...map.entries()].sort((a,b)=>a[0].localeCompare(b[0])).slice(-21).map(([asof,rank])=>({asof,rank}));
}
function geometry(points){
 const valid=points.filter(p=>validRank(p.rank));
 if(!valid.length)return {path:'',dots:[],delta:null};
 const lo=Math.min(...valid.map(p=>p.rank)),hi=Math.max(...valid.map(p=>p.rank)),span=hi-lo;
 const dots=[];let path='',connected=false;
 points.forEach((p,i)=>{
  if(!validRank(p.rank)){connected=false;return;}
  const x=points.length===1?110:4+i*106/(points.length-1);
  const y=span?4+28*(p.rank-lo)/span:18;
  const coord=x.toFixed(2)+' '+y.toFixed(2);
  path+=(connected?' L':' M')+coord;
  dots.push({x:x.toFixed(2),y:y.toFixed(2),asof:p.asof,rank:p.rank});
  connected=true;
 });
 const delta=valid.length>=2&&validRank(points[points.length-1].rank)?valid[0].rank-points[points.length-1].rank:null;
 return {path,dots,delta};
}
function safe(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function describe(points){
 const actual=points.filter(p=>validRank(p.rank));
 const g=geometry(points);
 const last=points.at(-1);
 const state=g.delta===null||g.delta===0?'flat':g.delta>0?'up':'down';
 const delta=g.delta===null?'비교 대기':g.delta===0?'— 유지':(g.delta>0?'▲ ':'▼ ')+Math.abs(g.delta)+'위';
 return {actual,g,last,state,delta};
}
// Use the exact archived session position, never the closest available issuer rank.
function changes(points){
 const last=points.at(-1);
 return [{label:'1개월',offset:20},{label:'1주일',offset:5},{label:'1일',offset:1}].map(({label,offset})=>{
  const base=points[points.length-1-offset];
  const delta=validRank(last?.rank)&&validRank(base?.rank)?base.rank-last.rank:null;
  return {label,offset,asof:base?.asof??null,delta};
 });
}
function changeMarkup(points){
 return '<div class="u-rank-changes" aria-label="저장 거래일 기준 순위 변동">'+changes(points).map(c=>{
  const state=c.delta===null||c.delta===0?'flat':c.delta>0?'up':'down';
  const value=c.delta===null?'—':c.delta===0?'0위':(c.delta>0?'▲ ':'▼ ')+Math.abs(c.delta)+'위';
  const tip=c.offset+'개 저장 거래일 전'+(c.asof?' · '+c.asof:' · 이력 부족')+(c.delta===null?' · 비교 순위 미확보':'');
  return '<span class="u-rank-change u-rank-history-'+state+'" title="'+safe(tip)+'"><small>'+c.label+'</small><b>'+value+'</b></span>';
 }).join('')+'</div>';
}
function markup(r){
 const points=series(r),{g,last,state}=describe(points);
 const tip=points.map(p=>p.asof+' '+(validRank(p.rank)?p.rank+'위':'순위 미확보')).join('\n');
 const chart=g.dots.length?'<svg class="u-rank-spark" viewBox="0 0 114 36" role="img" aria-label="'+safe(tip)+'"><title>'+safe(tip)+'</title><path class="u-rank-grid" d="M4 18 H110"/><path class="u-rank-line" d="'+g.path+'"/>'+
  g.dots.map((p,i)=>'<circle class="u-rank-dot" cx="'+p.x+'" cy="'+p.y+'" r="'+(i===g.dots.length-1?'2.6':'1.4')+'"><title>'+p.asof+' '+p.rank+'위</title></circle>').join('')+'</svg>':'';
 return '<div class="u-rank-history u-rank-history-'+state+'"><div class="u-rank-overview" title="'+safe(tip)+'"><span class="u-rank-history-label">전체 종합순위<small>'+
  (validRank(last?.rank)?last.rank+'위':points.length?'순위 제외':'자료 대기')+'</small></span>'+chart+'</div>'+changeMarkup(points)+'</div>';
}
function detailMarkup(r){
 const points=series(r);
 if(!points.length)return '<section class="u-rank-detail"><h3>최근 20거래일 전체 종합순위</h3><p>순위 자료 대기</p></section>';
 return '<details class="u-rank-detail"><summary>최근 20거래일 변동 · 날짜별 보기</summary>'+markup(r)+
 '<p>순위 기록 '+points.filter(p=>validRank(p.rank)).length+'/'+points.length+'일 (최대 21개 기준점) · 1개월/1주일/1일은 저장 거래일 기준 20/5/1개 전과 비교 · 비교일 순위 미확보 시 — · 보간하지 않음</p><table><thead><tr><th>거래일</th><th>전체 순위</th></tr></thead><tbody>'+
 points.slice().reverse().map(p=>'<tr><td>'+p.asof+'</td><td>'+(validRank(p.rank)?p.rank+'위':'미확보 / 순위 제외')+'</td></tr>').join('')+'</tbody></table></details>';
}
const api={validate,load,configure,series,geometry,changes,markup,detailMarkup};
if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.V3RankHistory=api;
})(typeof window!=='undefined'?window:globalThis);
