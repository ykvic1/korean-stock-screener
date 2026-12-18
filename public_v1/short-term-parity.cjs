'use strict';
const fs=require('node:fs');
const assert=require('node:assert/strict');
const vm=require('node:vm');
function loadCore(path){
 const source=fs.readFileSync(path,'utf8'),cut=source.indexOf('const $=id=>');
 if(cut<0)throw Error('Private calculation boundary changed');
 const ctx={module:{exports:{}}};
 vm.runInNewContext(source.slice(0,cut)+'\nmodule.exports={build,classifyContext,selectSearchPrices,filterRows};',ctx,{timeout:5000});
 return ctx.module.exports;
}
function normalizeCandles(c){
 if(!c)return c;
 const bar=x=>x?Object.fromEntries(['upper_wick_pct','close_position_pct','body_pct','volume_ratio20'].map(k=>[k,x[k]])):null;
 const event=x=>x?{...bar(x),date:x.date,age_sessions:x.age_sessions,location:x.location,followup:Object.fromEntries([1,3,5].map(d=>[d,x.followup[d]?Object.fromEntries(['volume_vs_event_pct','close_change_pct','min_low_vs_event_pct','max_high_vs_event_pct','higher_high_days','higher_low_days','lower_high_days','lower_low_days','close_gain_retention_pct','intraday_gain_retention_pct'].map(k=>[k,x.followup[d][k]])):null]))}:null;
 return {latest:bar(c.latest),spike:event(c.spike),wick:event(c.wick)};
}
function canonical(x){if(Array.isArray(x))return x.map(canonical);if(x&&typeof x==='object')return Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])]));return x;}
function snapshot(core,data){
 const universe=core.selectSearchPrices(data),rows=core.build({...data,stocks:universe});
 const known=new Map(rows.map(x=>[x.r.code,x]));
 const contexts=universe.map(r=>{const x=known.get(r.code)||{r,plans:[],kinds:[],reasons:[],score:0};const context=core.classifyContext(r,data.date,x.kinds);return {...x,context,kinds:[...x.kinds,...context.kinds]};});
 const clean=x=>({code:x.r.code,plans:x.plans,kinds:x.kinds,reasons:x.reasons,score:x.score,second:x.second,context:x.context?{kinds:x.context.kinds,evidence:x.context.evidence,note:x.context.note,candles:normalizeCandles(x.context.candles)}:undefined,passes:x.passes,pending:x.pending,p:x.p});
 const filters=['all','breakout','pullback','reversal','obv','context_a','context_b','context_c','context_d','context_e','context_f','context_wick'];
 return JSON.parse(JSON.stringify({universe:universe.map(r=>[r.code,r.name,r.market,r.price,r.short_term_price_available,r.trading_eok,r.one_day_volume_ratio,r.risk_flags]),rows:rows.map(clean),contexts:contexts.map(clean),filters:filters.flatMap(kind=>[false,true].map(clear=>core.filterRows(kind.startsWith('context_')?contexts:rows,{kind,money:clear?0:30,volume:clear?0:1.3,rr:clear?0:2,risk:clear?100:5}).map(clean)))}));
}
function verify(source,projected,privateCore,publicCore){
 const a=snapshot(privateCore,source),b=snapshot(publicCore,projected);
 // Avoid printing source values to workflow logs.
 for(const key of Object.keys(a))if(JSON.stringify(canonical(a[key]))!==JSON.stringify(canonical(b[key])))throw Error('Short-term parity failed: '+key);
 return a.universe.length;
}
module.exports={verify,snapshot,loadCore};
if(require.main===module){
 const [source,projected]=process.argv.slice(2);
 const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
 const n=verify(read(source),read(projected),loadCore('docs/short-term.js'),loadCore('public_v1/short-term.js'));
 console.log('Short-term parity passed: '+n+' stocks');
}
