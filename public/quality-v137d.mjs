import {manifestGeneratedAt,candidatesById,verifiedOverrides} from './quality-review-v137d.mjs';
let active=false;
export function configureQuality(m){active=m?.schema===1&&m?.status==='ready'&&m.generatedAt===manifestGeneratedAt;return active;}
export function flagsFor(p){if(!active||!p||!Object.hasOwn(candidatesById,p.id))return [];const r=candidatesById[p.id];return p.name===r.name&&p.address===r.address?r.flags:[];}
const allowed=new Set(['feeType','baseFee','extraFee','baseMinutes','extraMinutes','dayPassFee','dayPassMinutes','lat','lon','weekday','saturday','holiday']);
const money=new Set(['baseFee','extraFee','baseMinutes','extraMinutes','dayPassFee','dayPassMinutes']);
const hours=new Set(['weekday','saturday','holiday']);
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const date=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$/.test(s)&&Number.isFinite(Date.parse(s));
function validValue(k,v){if(v===null)return true;if(k==='feeType')return ['무료','유료','혼합'].includes(v);if(money.has(k))return Number.isSafeInteger(v)&&v>=0;if(hours.has(k))return Array.isArray(v)&&v.length===2&&v.every(x=>typeof x==='string'&&/^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$|^24:00(?::00)?$/.test(x));if(k==='lat')return typeof v==='number'&&v>32&&v<40;if(k==='lon')return typeof v==='number'&&v>123&&v<133;return false;}
export function applyVerifiedEntry(p,e,now=Date.now()){
 if(!p||!e||e.approved!==true||p.id!==e.id||p.name!==e.name||p.address!==e.address||!date(e.verifiedAt)||!date(e.expiresAt)||!Number.isFinite(now)||Date.parse(e.verifiedAt)>now||Date.parse(e.expiresAt)<=now||Date.parse(e.expiresAt)<=Date.parse(e.verifiedAt)||typeof e.source!=='string'||!e.source.startsWith('https://')||typeof e.reason!=='string'||!e.reason.trim())return p;
 const changes=e.changes,expected=e.expected;if(!changes||!expected||typeof changes!=='object'||typeof expected!=='object'||Array.isArray(changes)||Array.isArray(expected))return p;
 const ks=Object.keys(changes);if(!ks.length||Object.keys(expected).length!==ks.length||ks.some(k=>!allowed.has(k)||!Object.hasOwn(expected,k)||!same(p[k],expected[k])||!validValue(k,changes[k])))return p;
 if(ks.includes('lat')!==ks.includes('lon'))return p;
 if(ks.includes('lat')&&((changes.lat===null)!==(changes.lon===null)))return p;
 const out={...p,...changes};if(out.feeType==='무료'&&[out.baseFee,out.extraFee,out.dayPassFee].some(v=>typeof v==='number'&&v>0))return p;
 return out;
}
export function applyVerified(p,now=Date.now()){if(!active)return p;const matches=verifiedOverrides.filter(e=>e.id===p?.id);// Coordinates need rebuilt manifest bounds before production activation.
 if(matches.length!==1||Object.hasOwn(matches[0].changes??{},'lat')||Object.hasOwn(matches[0].changes??{},'lon'))return p;
 return applyVerifiedEntry(p,matches[0],now);}
export function reviewAccess(p,base){return base.kind==='general'&&flagsFor(p).includes('restricted_access_candidate')?{kind:'caution',label:'이용 조건 확인 · 검토 대상'}:base;}
export function reviewFee(p,base){const f=flagsFor(p);if(p.feeType==='무료'&&f.includes('free_positive_fee'))return {kind:'unknown',label:'요금정보 상충 · 확인 필요'};if(p.feeType==='무료'&&f.includes('free_condition_candidate')&&base.kind==='free')return {kind:'conditional',label:'무료 적용 조건 확인 필요'};if(base.kind==='paid'&&(f.includes('paid_fee_unconfirmed')||f.includes('paid_time_unit_unconfirmed')))return {kind:'paid',label:'유료 · 세부요금 확인 필요'};return base;}
