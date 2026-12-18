'use strict';
const fs=require('node:fs');
const core=require('./short-term-core.cjs');
// Only explicit scalar fields. Nested source records are never copied.
const fields=['code','name','market','price','price_date','trading_eok','one_day_volume_ratio','obv_rising','divergence','relative20','high52_gap','price20','reference_resistance','stop_line'];
function project(data,approval,destination){
 if(!destination||approval?.approved!==true||approval.destination!==destination||typeof approval.reference!=='string'||!approval.reference.trim()||!Array.isArray(approval.short_term_fields))throw Error('Short-term rights not confirmed');
 if(data.status!=='success'||!/^\d{4}-\d{2}-\d{2}$/.test(data.date)||!Array.isArray(data.stocks))throw Error('Invalid source');
 const allowed=new Set(approval.short_term_fields);
 if(!['code','name','market'].every(k=>allowed.has(k)))throw Error('Required identifiers not approved');
 const stocks=data.stocks.map(r=>Object.fromEntries(fields.filter(k=>allowed.has(k)&&Object.hasOwn(r,k)&&(r[k]===null||['string','number','boolean'].includes(typeof r[k]))).map(k=>[k,r[k]])));
 return {status:'success',date:data.date,price_regular_session_verified:approval.short_term_fields.includes('price_regular_session_verified')&&data.price_regular_session_verified===true,stocks};
}
module.exports={project};
if(require.main===module){
 const [source,rights,destination,out]=process.argv.slice(2);
 if(!source||!rights||!destination||!out)throw Error('source rights destination output required');
 const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
 fs.writeFileSync(out,JSON.stringify(project(read(source),read(rights),destination)),{flag:'wx',mode:0o600});
}
