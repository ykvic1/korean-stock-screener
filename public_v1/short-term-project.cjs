'use strict';
const fs=require('node:fs');
const core=require('./short-term-core.cjs');
// Only explicit scalar fields. Nested source records are never copied.
const fields=['code','name','market','price','price_date','trading_eok','one_day_volume_ratio','obv_rising','divergence','relative20','high52_gap','price20','reference_resistance','stop_line'];

// Explicit leaf paths only; unknown nested properties are discarded.
const nested={
 v3_structural_stop_reference:['asof','ma20','ma60','low60','confirmed_swing_low','reference_line','lower_volume_zone.upper'],
 v3_unscored_path_observations:['asof','recent60_close_change_pct','prior60_close_change_pct','post_spike_price_hold_with_volume_easing_events'],
 pattern_research:['asof','rsi14','rsi_bullish_divergence_recent','pattern_geometry.falling_wedge_candidate','pattern_geometry.inverse_head_shoulders_breakout_candidate','pattern_geometry.post_rise_consolidation_candidate'],
 short_term_observation:['asof','volume5_vs_prior15','candle_context.asof','candle_context.schema',...['latest','latest_spike','latest_long_upper_wick_spike'].flatMap(k=>['date','age_sessions','location','volume_ratio20','upper_wick_pct','close_position_pct','body_pct',...[1,3,5].flatMap(d=>['volume_vs_event_pct','close_change_pct','min_low_vs_event_pct','max_high_vs_event_pct','higher_high_days','higher_low_days','lower_high_days','lower_low_days','close_gain_retention_pct','intraday_gain_retention_pct'].map(f=>'followup.'+d+'.'+f))].map(f=>'candle_context.'+k+'.'+f))]
};
const scalar=v=>v===null||typeof v==='boolean'||typeof v==='string'||(typeof v==='number'&&Number.isFinite(v));
function copyLeaf(src,dst,path){
 const parts=path.split('.');let v=src;
 for(const k of parts){if(!v||!Object.hasOwn(v,k))return;v=v[k];}
 if(!scalar(v))return;
 let o=dst;for(const k of parts.slice(0,-1))o=o[k]??={};o[parts.at(-1)]=v;
}
function enrich(r,out,allowed){
 for(const [root,paths] of Object.entries(nested))for(const p of paths)if(allowed.has(root+'.'+p))copyLeaf(r,out,root+'.'+p);
 for(const k of ['patterns','signals','risk_flags'])if(allowed.has(k)&&Array.isArray(r[k]))out[k]=r[k].filter(v=>typeof v==='string');
 if(allowed.has('pattern_research.patterns.stage')&&allowed.has('pattern_research.patterns.reference_neckline')&&Array.isArray(r.pattern_research?.patterns)){
  out.pattern_research??={};out.pattern_research.patterns=r.pattern_research.patterns.map(p=>({stage:typeof p?.stage==='string'?p.stage:null,reference_neckline:Number.isFinite(p?.reference_neckline)?p.reference_neckline:null}));
 }
 // Preserve the existence of the follow-up container even when all windows
 // are immature. Never copy unapproved values or arbitrary keys.
 for(const event of ['latest_spike','latest_long_upper_wick_spike']){
  const prefix='short_term_observation.candle_context.'+event+'.followup.';
  const src=r.short_term_observation?.candle_context?.[event];
  const dst=out.short_term_observation?.candle_context?.[event];
  if(dst&&src?.followup&&Object.keys(nested).length&&[...allowed].some(k=>k.startsWith(prefix)))dst.followup??={};
 }
 return out;
}

function project(data,approval,destination){
 if(!destination||approval?.approved!==true||approval.destination!==destination||typeof approval.reference!=='string'||!approval.reference.trim()||!Array.isArray(approval.short_term_fields))throw Error('Short-term rights not confirmed');
 if(data.status!=='success'||!/^\d{4}-\d{2}-\d{2}$/.test(data.date)||!Array.isArray(data.stocks))throw Error('Invalid source');
 const allowed=new Set(approval.short_term_fields);
 if(!['code','name','market'].every(k=>allowed.has(k)))throw Error('Required identifiers not approved');
 const stocks=data.stocks.map(r=>enrich(r,Object.fromEntries(fields.filter(k=>allowed.has(k)&&Object.hasOwn(r,k)&&(r[k]===null||['string','number','boolean'].includes(typeof r[k]))).map(k=>[k,r[k]])),allowed));
 return {status:'success',date:data.date,price_regular_session_verified:approval.short_term_fields.includes('price_regular_session_verified')&&data.price_regular_session_verified===true,stocks};
}
module.exports={project,fields,nested};
if(require.main===module){
 const [source,rights,destination,out]=process.argv.slice(2);
 if(!source||!rights||!destination||!out)throw Error('source rights destination output required');
 const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
 fs.writeFileSync(out,JSON.stringify(project(read(source),read(rights),destination)),{flag:'wx',mode:0o600});
}
