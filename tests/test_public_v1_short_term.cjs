const test=require('node:test');
const assert=require('node:assert/strict');
const core=require('../public_v1/short-term-core.cjs');
test('risk and reward use existing formula',()=>{
 const p=core.plan(100,95,110);
 assert.equal(p.rr,2);assert.equal(p.risk,5);
 assert.equal(core.plan(100,101,110),null);
});
test('stale price excluded',()=>{
 const data={date:'2026-12-17',stocks:[{code:'000001',price:100,price_date:'2026-12-16'}]};
 assert.equal(core.selectSearchPrices(data)[0].price,null);
 assert.deepEqual(core.build(data),[]);
});
test('missing money remains pending rather than passing',()=>{
 const rows=[{r:{code:'000001',one_day_volume_ratio:2,trading_eok:null},kinds:[],plans:[{p:core.plan(100,95,110)}],score:1}];
 const out=core.filterRows(rows,{kind:'all',money:30,volume:1.3,rr:2,risk:5});
 assert.equal(out.length,1);assert.equal(out[0].passes,false);assert.equal(out[0].pending,true);
});

const {project}=require('../public_v1/short-term-project.cjs');
test('projection requires destination and explicit rights',()=>{
 const data={status:'success',date:'2026-12-17',stocks:[]};
 assert.throws(()=>project(data,{},'owner/public'));
 assert.throws(()=>project(data,{approved:true,destination:'other/public',reference:'fixture',short_term_fields:['code','name','market']},'owner/public'));
});
test('nested source fields never leak through approved leaf',()=>{
 const data={status:'success',date:'2026-12-17',stocks:[{code:'000001',name:'Fixture',market:'KOSPI',price:100,raw:'SECRET',v3_structural_stop_reference:{ma20:95,raw:'SECRET'}}]};
 const rights={approved:true,destination:'owner/public',reference:'synthetic fixture',short_term_fields:['code','name','market','v3_structural_stop_reference.ma20','raw']};
 const out=project(data,rights,'owner/public');
 assert.deepEqual(out.stocks,[{code:'000001',name:'Fixture',market:'KOSPI',v3_structural_stop_reference:{ma20:95}}]);
 assert.equal(JSON.stringify(out).includes('SECRET'),false);
});
