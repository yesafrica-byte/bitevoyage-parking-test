#!/usr/bin/env python3
"""Read-only audit of published schema-1 parking shards. Standard library only."""
import argparse
import collections
import csv
import datetime as dt
import hashlib
import json
import math
import pathlib
import re
import sys
import unicodedata
import urllib.request

BASE = 'https://bitevoyage-parking.yesafrica.workers.dev'
REGIONS = set('서울 부산 대구 인천 광주 대전 울산 세종 경기 강원 충북 충남 전북 전남 경북 경남 제주'.split())
UTC = dt.timezone.utc
MAX_BYTES = 32 * 1024 * 1024
SHARD = re.compile(r'part-([a-f0-9]{16})\.json\Z')
RESTRICT = re.compile(r'관광버스|버스\s*전용|화물차\s*전용|대형차\s*전용|거주자\s*우선|거주자\s*전용|관계자\s*전용|직원\s*전용|고객\s*전용|입주민\s*전용|장애인\s*전용\s*주차장')
CONDITIONAL = re.compile(r'무료\s*(?:시간|이용|개방)|(?:평일|주말|공휴일|야간|이후|이전|이내|구매|고객|할인|분간)\s*무료|무료\s*\d+\s*(?:분|시간)|\d+\s*(?:분|시간)\s*(?:까지\s*)?무료')

def unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f'duplicate JSON key: {key}')
        out[key] = value
    return out

def decode(raw):
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON: '+x)))

def read_bytes(rel, local=None):
    if local is not None:
        data = (local / rel).read_bytes()
    else:
        req = urllib.request.Request(BASE + '/' + rel, headers={'User-Agent':'BiteVoyage-Quality-Audit/1.3.7-C.1','Accept':'application/json','Cache-Control':'no-cache','Accept-Encoding':'identity'})
        with urllib.request.urlopen(req, timeout=30) as resp:
            if not resp.geturl().startswith(BASE + '/'):
                raise ValueError('unexpected redirect')
            data = resp.read(MAX_BYTES+1)
    if len(data) > MAX_BYTES:
        raise ValueError('response exceeds audit size limit')
    return data

def number(v):
    return isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v)

def norm(v):
    return re.sub(r'[^0-9a-z가-힣]', '', unicodedata.normalize('NFKC', str(v or '')).lower())

def stamp(v):
    try:
        t=dt.datetime.fromisoformat(str(v).replace('Z','+00:00'))
        return t.astimezone(UTC) if t.tzinfo else None
    except (ValueError,TypeError,OverflowError):
        return None

def time_ok(s):
    return isinstance(s,str) and bool(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?|24:00(?::00)?',s.strip()))

def distance(a,b):
    la,lo,lb,lob = map(math.radians,(a[0],a[1],b[0],b[1]))
    h=math.sin((la-lb)/2)**2+math.cos(la)*math.cos(lb)*math.sin((lo-lob)/2)**2
    return 12742000*math.asin(math.sqrt(min(1,h)))

class Audit:
    def __init__(self,now=None):
        self.fixed_now=now; self.now=now or dt.datetime.now(UTC)
        self.issues=[]; self.rows=[]; self.ids={}; self.regions=collections.Counter(); self.bad_rows=set(); self.checks=collections.Counter(); self.manifest=None; self.live={}
    def issue(self,code,level,rec=None,detail='',region=''):
        rec=rec or {}; row={'severity':level,'code':code,'region':rec.get('region',region),'id':rec.get('id',''),'name':rec.get('name',''),'address':rec.get('address',''),'detail':str(detail)}
        self.issues.append(row); self.checks[code]+=1
        if rec.get('id'): self.bad_rows.add(str(rec['id']))
    def inspect(self,r,region):
        if not isinstance(r,dict):
            self.issue('row_not_object','error',region=region);return
        self.rows.append(r);self.regions[region]+=1
        def flag(code,detail='',level='review'):self.issue(code,level,r,detail,region)
        ident=r.get('id'); name=r.get('name')
        if not isinstance(ident,str) or not ident.strip() or not isinstance(name,str) or not name.strip(): flag('missing_identity',level='error')
        elif ident in self.ids: flag('duplicate_id',f'ID also in {self.ids[ident].get("region")}', 'error')
        else: self.ids[ident]=r
        if r.get('region')!=region: flag('region_mismatch',f'manifest={region}', 'error')
        if not str(r.get('address') or '').strip():flag('missing_address')
        lat,lon=r.get('lat'),r.get('lon')
        if lat is None and lon is None:flag('missing_coordinates')
        elif not (number(lat) and number(lon) and 32<lat<40 and 123<lon<133):flag('invalid_coordinates',f'{lat}, {lon}')
        capacity=r.get('capacity')
        if not number(capacity) or capacity<=0 or int(capacity)!=capacity:flag('capacity_unconfirmed',capacity)
        fee=str(r.get('feeType') or '').strip(); notes=str(r.get('notes') or ''); text=str(name or '')+' '+notes
        vals={k:r.get(k) for k in ('baseFee','extraFee','dayPassFee','baseMinutes','extraMinutes','dayPassMinutes')}
        for k,v in vals.items():
            if v is not None and (not number(v) or v<0):flag('invalid_tariff_value',f'{k}={v}')
        if fee not in ('무료','유료','혼합'):flag('fee_type_unconfirmed',fee)
        if fee=='무료' and any(number(vals[k]) and vals[k]>0 for k in ('baseFee','extraFee','dayPassFee')):flag('free_positive_fee','무료 + 양수 요금')
        if fee=='무료' and CONDITIONAL.search(notes):flag('free_condition_candidate','특기사항에 무료 조건 가능성')
        if fee in ('유료','혼합'):
            if not any(number(vals[k]) and vals[k]>0 for k in ('baseFee','extraFee','dayPassFee')):flag('paid_fee_unconfirmed','양수 요금 없음')
            for fee_key,min_key in [('baseFee','baseMinutes'),('extraFee','extraMinutes')]:
                if number(vals[fee_key]) and vals[fee_key]>0 and not (number(vals[min_key]) and vals[min_key]>0):flag('paid_time_unit_unconfirmed',fee_key)
        m=RESTRICT.search(text)
        if m:flag('restricted_access_candidate',m.group())
        for key in ('weekday','saturday','holiday'):
            pair=r.get(key)
            if not isinstance(pair,list) or len(pair)!=2:flag('hours_missing_or_malformed',key)
            elif not all(time_ok(x) for x in pair):flag('hours_missing_or_malformed',f'{key}: {pair}')
            # Equal times and overnight intervals are not automatically errors.
        try:
            day=dt.date.fromisoformat(str(r.get('date') or '')); age=(self.now.date()-day).days
            if age<0:flag('future_reference_date',day)
            elif age>365:flag('reference_date_over_365d',f'{age} days')
        except (ValueError,TypeError):flag('reference_date_unconfirmed',r.get('date'))
    def duplicates(self):
        exact={}; spatial=collections.defaultdict(list)
        for r in self.rows:
            n,a=norm(r.get('name')),norm(r.get('address')); ident=r.get('id'); reg=r.get('region'); key=(reg,n,a)
            if n and a:
                if key in exact and exact[key]!=ident:self.issue('same_name_address_candidate','review',r,f'other ID={exact[key]}')
                else:exact[key]=ident
            lat,lon=r.get('lat'),r.get('lon')
            if not (n and number(lat) and number(lon) and 32<lat<40 and 123<lon<133):continue
            x,y=math.floor(lat/.001),math.floor(lon/.001)
            found=None
            for dx in (-1,0,1):
                for dy in (-1,0,1):
                    for prev in spatial.get((n,x+dx,y+dy),[]):
                        if prev.get('id')!=ident and distance((lat,lon),(prev['lat'],prev['lon']))<=40:
                            found=prev;break
                    if found:break
                if found:break
            if found:self.issue('near_same_name_candidate','review',r,f'other ID={found.get("id")}; distance={distance((lat,lon),(found["lat"],found["lon"])):.1f}m')
            spatial[(n,x,y)].append(r)
    def audit_db(self,fetch):
        try:self.manifest=decode(fetch('data/manifest.json'))
        except Exception as e:self.issue('manifest_unavailable','error',detail=e);return
        m=self.manifest
        if not isinstance(m,dict) or m.get('schema')!=1 or m.get('status')!='ready' or not isinstance(m.get('shards'),list) or not m['shards']:
            self.issue('manifest_not_ready','error');return
        seen_regions=set();seen_files=set()
        for s in m['shards']:
            if not isinstance(s,dict):self.issue('invalid_shard_entry','error');continue
            region=s.get('region'); filename=s.get('file'); match=SHARD.fullmatch(filename) if isinstance(filename,str) else None
            if not isinstance(region,str) or not match:self.issue('invalid_shard_entry','error',detail=s);continue
            if region in seen_regions or filename in seen_files:self.issue('duplicate_shard_entry','error',region=region);continue
            seen_regions.add(region);seen_files.add(filename)
            try:
                raw=fetch('data/'+filename)
                if hashlib.sha256(raw).hexdigest()[:16]!=match.group(1):self.issue('shard_hash_mismatch','error',region=region,detail=filename)
                rows=decode(raw)
                if not isinstance(rows,list):raise ValueError('expected JSON array')
            except Exception as e:self.issue('shard_unavailable','error',region=region,detail=e);continue
            if len(rows)!=s.get('count'):self.issue('shard_count_mismatch','error',region=region,detail=f'{len(rows)} vs {s.get("count")}')
            coords=[(r['lat'],r['lon']) for r in rows if isinstance(r,dict) and number(r.get('lat')) and number(r.get('lon'))]
            expected=[min(x[0] for x in coords),min(x[1] for x in coords),max(x[0] for x in coords),max(x[1] for x in coords)] if coords else None
            if 'bounds' in s and s['bounds']!=expected:self.issue('shard_bounds_mismatch','error',region=region,detail=filename)
            for row in rows:self.inspect(row,region)
        if len(self.rows)!=m.get('count'):self.issue('manifest_count_mismatch','error',detail=f'{len(self.rows)} vs {m.get("count")}')
        if REGIONS-seen_regions:self.issue('region_coverage_gap','review',detail=', '.join(sorted(REGIONS-seen_regions)))
        self.duplicates()
        try:
            # A manifest swap during the audit invalidates the snapshot comparison.
            if decode(fetch('data/manifest.json'))!=m:self.issue('manifest_changed_during_audit','error')
        except Exception as e:self.issue('manifest_recheck_failed','error',detail=e)
    def audit_live(self,fetch):
        try:
            obj=decode(fetch('api/live/seoul-batch2'))
            if not isinstance(obj,dict) or obj.get('status')!='ok' or obj.get('displayAllowed') is not True or not isinstance(obj.get('live'),dict):raise ValueError('public Batch2 response not available')
            rows=obj['live']; providers=set(); fresh=0; mismatches=0; base_matched=0; base_missing=0; live_now=self.fixed_now or dt.datetime.now(UTC)
            for key,r in rows.items():
                if not isinstance(r,dict):self.issue('live_invalid_row','review',detail=key);continue
                rec=self.ids.get(key); p=r.get('providerId'); cap=r.get('capacity'); avail=r.get('available'); observed=stamp(r.get('observedAt'))
                if not isinstance(p,str) or not p or p in providers:self.issue('live_provider_id_unconfirmed_or_duplicate','review',rec,detail=key)
                if isinstance(p,str):providers.add(p)
                valid=number(cap) and number(avail) and 0<=avail<=cap and cap>0 and int(cap)==cap and int(avail)==avail
                if not valid:self.issue('live_invalid_counts','review',rec,detail=key)
                age=(live_now-observed).total_seconds() if observed else None
                if valid and age is not None and -60<=age<1200:fresh+=1
                else:self.issue('live_not_fresh_or_invalid','review',rec,detail=key)
                if rec is None:
                    base_missing+=1;self.issue('live_base_id_missing','review',detail=key)
                else:
                    base_matched+=1
                    if rec.get('capacity')!=cap:
                        mismatches+=1;self.issue('live_capacity_difference','review',rec,detail=f'base={rec.get("capacity")}; live={cap}')
            if obj.get('matchedCount')!=len(rows):self.issue('live_reported_count_mismatch','review')
            self.live={'status':'checked','received':len(rows),'fresh_valid_count':fresh,'unique_provider_ids':len(providers),'base_matched_count':base_matched,'base_missing_count':base_missing,'capacity_difference_count':mismatches,'retrievedAt':obj.get('retrievedAt'),'providerRows':obj.get('providerRows')}
        except Exception as e:
            self.live={'status':'unavailable','reason':str(e)};self.issue('live_check_unavailable','review',detail=e)
    def report(self,out):
        out.mkdir(parents=True,exist_ok=True)
        levels=collections.Counter(x['severity'] for x in self.issues)
        region_issues=collections.Counter(x['region'] for x in self.issues if x['region'])
        m=self.manifest if isinstance(self.manifest,dict) else {}
        summary={'auditVersion':'1.3.7-C.1','auditedAt':self.now.isoformat(),'manifestGeneratedAt':m.get('generatedAt'),'manifestCount':m.get('count'),'readRows':len(self.rows),'uniqueIds':len(self.ids),'integrityErrors':levels['error'],'reviewFlags':levels['review'],'flaggedUniqueIds':len(self.bad_rows),'checks':dict(self.checks),'regions':{r:{'rows':n,'flags':region_issues[r]} for r,n in sorted(self.regions.items())},'seoulLive':self.live,'note':'Review flags are candidates, not verified errors. No data has been changed. Published rows cannot reveal source duplicates already discarded by the builder.'}
        (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        def safe(x):
            s=str(x if x is not None else '');return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s
        with (out/'issues.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=['severity','code','region','id','name','address','detail']);w.writeheader();w.writerows({k:safe(v) for k,v in row.items()} for row in self.issues)
        lines=['# Parking data quality audit 1.3.7-C.1','',f'- Manifest rows: {summary["manifestCount"]}',f'- Read rows / unique IDs: {len(self.rows)} / {len(self.ids)}',f'- Integrity errors: {levels["error"]}',f'- Review flags: {levels["review"]} (not verified errors)',f'- Seoul live check: {self.live.get("status","skipped")}','','## Flag counts','']
        lines.extend(f'- {k}: {v}' for k,v in sorted(self.checks.items()));(out/'summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
        print(json.dumps(summary,ensure_ascii=False,indent=2));return 1 if levels['error'] else 0

def main():
    p=argparse.ArgumentParser();p.add_argument('--local-public',type=pathlib.Path,help='optional local public directory instead of production');p.add_argument('--out',type=pathlib.Path,default=pathlib.Path('quality-report'));p.add_argument('--skip-live',action='store_true');args=p.parse_args()
    audit=Audit();fetch=lambda rel:read_bytes(rel,args.local_public);audit.audit_db(fetch)
    if not args.skip_live and args.local_public is None:audit.audit_live(fetch)
    return audit.report(args.out)

if __name__=='__main__':sys.exit(main())
