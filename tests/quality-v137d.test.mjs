import test from 'node:test';
import assert from 'node:assert/strict';
import {configureQuality,flagsFor,reviewFee,reviewAccess,applyVerifiedEntry} from '../public/quality-v137d.mjs';
import {manifestGeneratedAt,candidatesById,verifiedOverrides} from '../public/quality-review-v137d.mjs';
const manifest={schema:1,status:'ready',generatedAt:manifestGeneratedAt};
function row(code){const [id,x]=Object.entries(candidatesById).find(([,x])=>x.flags.includes(code));return {id,name:x.name,address:x.address,feeType:'무료'};}
const now=Date.parse('2026-12-09T10:00:00Z');
const p={id:'sample',name:'sample',address:'sample',feeType:'유료',lat:null,lon:null,baseFee:1000};
const e={id:p.id,name:p.name,address:p.address,approved:true,verifiedAt:'2026-12-08T10:00:00Z',expiresAt:'2027-01-01T10:00:00Z',source:'https://example.invalid/fixture',reason:'test fixture only',expected:{lat:null,lon:null},changes:{lat:37.5,lon:127}};
test('819 unique audit candidates; no approved factual changes',()=>{assert.equal(Object.keys(candidatesById).length,819);assert.equal(verifiedOverrides.length,0);});
test('free conflicting candidate is not free',()=>{configureQuality(manifest);assert.equal(reviewFee(row('free_positive_fee'),{kind:'free'}).kind,'unknown');});
test('conditional candidate only warns',()=>{configureQuality(manifest);assert.equal(reviewFee(row('free_condition_candidate'),{kind:'free'}).kind,'conditional');});
test('restricted candidate does not become an asserted restriction',()=>{configureQuality(manifest);assert.equal(reviewAccess(row('restricted_access_candidate'),{kind:'general'}).kind,'caution');assert.equal(reviewAccess(row('restricted_access_candidate'),{kind:'restricted'}).kind,'restricted');});
test('paid candidate stays paid with uncertainty label',()=>{configureQuality(manifest);assert.match(reviewFee({...row('paid_fee_unconfirmed'),feeType:'유료'},{kind:'paid'}).label,/확인/);});
test('new manifest disables snapshot-specific flags',()=>{configureQuality({...manifest,generatedAt:'later'});assert.deepEqual(flagsFor(row('free_positive_fee')),[]);});
test('identity mismatch disables flag',()=>{configureQuality(manifest);assert.deepEqual(flagsFor({...row('free_positive_fee'),name:'other'}),[]);});
test('verified paired coordinates apply without mutating original',()=>{assert.equal(applyVerifiedEntry(p,e,now).lat,37.5);assert.equal(p.lat,null);});
test('expired, unapproved, or changed original are rejected',()=>{assert.equal(applyVerifiedEntry(p,{...e,expiresAt:'2026-12-09T09:00:00Z'},now),p);assert.equal(applyVerifiedEntry(p,{...e,approved:false},now),p);const changed={...p,lat:37};assert.equal(applyVerifiedEntry(changed,e,now),changed);});
test('partial coordinates and forbidden identity changes rejected',()=>{assert.equal(applyVerifiedEntry(p,{...e,expected:{lat:null},changes:{lat:37}},now),p);assert.equal(applyVerifiedEntry(p,{...e,expected:{id:'sample'},changes:{id:'changed'}},now),p);});
test('contradictory verified free correction rejected',()=>{assert.equal(applyVerifiedEntry(p,{...e,expected:{feeType:'유료'},changes:{feeType:'무료'}},now),p);});
// Real V134/V135 dependency integration is run by the GitHub workflow after generation.
if(process.env.PARKING_INTEGRATION==='1'){
 const core=await import('../public/core-v137d.mjs');
 const prev=await import('../public/core-v135.mjs');
 const base={id:'synthetic',name:'일반 공영주차장',address:'서울 중구',region:'서울',lat:37.5,lon:127,kind:'공영',feeType:'무료',baseFee:0,extraFee:0,notes:'',weekday:['09:00','18:00'],saturday:['09:00','18:00'],holiday:['09:00','18:00']};
 test('ordinary search result unchanged',()=>{configureQuality(manifest);assert.deepEqual(core.search([base],{free:true}),prev.search([base],{free:true}));});
 test('actual search excludes conflict and conditional audit candidates from free filter',()=>{configureQuality(manifest);for(const code of ['free_positive_fee','free_condition_candidate']){const r={...base,...row(code)};assert.equal(core.search([r],{free:true}).length,0);assert.equal(core.search([r]).length,1);assert.equal(core.fee(r,120),null);}});
 test('updated manifest falls back to baseline',()=>{configureQuality({...manifest,generatedAt:'later'});const r={...base,...row('free_condition_candidate')};assert.deepEqual(core.search([r],{free:true}),prev.search([r],{free:true}));});
 test('explicit restriction remains excluded by default and opt-in remains available',()=>{configureQuality(manifest);const r={...base,name:'대형버스 전용 주차장'};assert.equal(core.search([r]).length,0);assert.equal(core.search([r],{includeRestricted:true}).length,1);});
}
