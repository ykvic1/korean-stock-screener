const assert=require('node:assert/strict');
const api=require('../docs/v3-rank-history.js');
const version='v3-stable-r1e-operational-research';
const data={schema:'v3-rank-history-1',version,days:[
 {asof:'2026-11-27',source_digest:'a'.repeat(64),ranks:{'000001':2,'000002':1}},
 {asof:'2026-11-30',source_digest:null,ranks:{}},
 {asof:'2026-12-01',source_digest:'b'.repeat(64),ranks:{'000001':1,'000002':2}}]};
assert.equal(api.validate(data),data);
api.configure(data,{version,asof:'2026-12-01'});
const row={code:'000001',v3_operational_version:version,v3_operational:{rank:1}};
const points=api.series(row);
assert.deepEqual(points.map(p=>p.rank),[2,null,1]);
const g=api.geometry(points);
assert.equal(g.delta,1);
assert.equal(g.path.split('M').length,3);
assert.ok(Number(g.dots[1].y)<Number(g.dots[0].y));
assert.equal(api.changes(points)[2].delta,null);
assert.ok(api.markup(row).includes('1개월'));
assert.ok(api.markup(row).includes('1주일'));
assert.ok(api.markup(row).includes('1일'));
assert.ok(api.detailMarkup(row).includes('2026-11-30'));
row.v3_operational.rank=3;
assert.deepEqual(api.series(row).map(p=>p.rank),[2,null,3]);
assert.equal(api.changes(api.series(row))[2].delta,null);
row.v3_operational.rank=null;
assert.equal(api.geometry(api.series(row)).delta,null);
assert.ok(api.markup(row).includes('순위 제외'));
assert.equal(api.series({...row,v3_operational_version:'other'}).length,0);
assert.equal(api.validate({...data,days:[...data.days,data.days[2]]}),null);
api.configure(null,{version,asof:'2026-12-01'});
row.v3_operational.rank=1;
assert.equal(api.series(row).length,1);
// 21 recorded sessions are needed for an exact 20-session lookback.
const horizonPoints=Array.from({length:21},(_,i)=>({asof:'2026-11-'+String(i+1).padStart(2,'0'),rank:100-i}));
assert.deepEqual(api.changes(horizonPoints).map(c=>c.delta),[20,5,1]);
assert.deepEqual(api.changes(horizonPoints.slice(-16)).map(c=>c.delta),[null,5,1]);
horizonPoints[15].rank=null;
assert.deepEqual(api.changes(horizonPoints).map(c=>c.delta),[20,null,1]);
horizonPoints[20].rank=null;
assert.deepEqual(api.changes(horizonPoints).map(c=>c.delta),[null,null,null]);
console.log('rank history JS tests passed');
