"""Generate separate versioned modules from existing V135. Fail if anchors drift."""
from pathlib import Path
root=Path(__file__).resolve().parents[1]; pub=root/'public'
def replace(s,a,b):
 if s.count(a)!=1: raise SystemExit('Expected exactly one anchor: '+a[:120])
 return s.replace(a,b,1)
core=(pub/'core-v135.mjs').read_text(encoding='utf-8')
core=replace(core,"import * as old from './core-v134.mjs';", "import * as old from './core-v134.mjs';\nimport {applyVerified,reviewAccess,reviewFee} from './quality-v137d.mjs';")
core=replace(core,'export function accessInfo(p){','function originalAccessInfo(p){')
core=replace(core,'export function feeInfo(p){','export function accessInfo(p){return reviewAccess(p,originalAccessInfo(p));}\nfunction originalFeeInfo(p){')
core=replace(core,'export function fee(p,minutes){','export function feeInfo(p){return reviewFee(p,originalFeeInfo(p));}\nexport function fee(p,minutes){')
core=replace(core,'  if(conditional)return',"  if(conflicting)return {kind:'unknown',label:'요금정보 상충 · 확인 필요'};\n  if(conditional)return")
# Remove original later redundant conflict branch, preserving other fee behavior.
core=replace(core,"  if(conflicting)return {kind:'unknown',label:'요금정보 상충 · 확인 필요'};\n  if(type==='무료'", "  if(type==='무료'")
core=replace(core,'const prepared=rows.map(normalize)', 'const prepared=rows.map(p=>applyVerified(p)).map(normalize)')
app=(pub/'app-v135.mjs').read_text(encoding='utf-8')
app=replace(app,"from './core-v135.mjs';", "from './core-v137d.mjs';\nimport {configureQuality} from './quality-v137d.mjs';")
app=replace(app,"throw Error('schema');$('data-state')", "throw Error('schema');configureQuality(S.manifest);$('data-state')")
(pub/'core-v137d.mjs').write_text(core,encoding='utf-8');(pub/'app-v137d.mjs').write_text(app,encoding='utf-8')
print('Generated separate V137D app/core; existing V135 unchanged.')
