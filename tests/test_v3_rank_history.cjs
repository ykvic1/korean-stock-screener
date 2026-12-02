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
assert.ok(api.markup(row).includes('▲ 1위'));
assert.ok(api.detailMarkup(row).includes('2026-11-30'));
row.v3_operational.rank=3;
assert.deepEqual(api.series(row).map(p=>p.rank),[2,null,3]);
assert.ok(api.markup(row).includes('▼ 1위'));
row.v3_operational.rank=null;
assert.equal(api.geometry(api.series(row)).delta,null);
assert.ok(api.markup(row).includes('순위 제외'));
assert.equal(api.series({...row,v3_operational_version:'other'}).length,0);
assert.equal(api.validate({...data,days:[...data.days,data.days[2]]}),null);
api.configure(null,{version,asof:'2026-12-01'});
row.v3_operational.rank=1;
assert.equal(api.series(row).length,1);
console.log('rank history JS tests passed');
