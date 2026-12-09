import datetime as dt
import hashlib
import json
import pathlib
import sys
import tempfile
import unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'tools'))
from audit_parking_v137c import Audit,decode,distance,time_ok
NOW=dt.datetime(2026,12,9,10,tzinfo=dt.timezone.utc)
def row(**kw):
    r=dict(id='1',name='테스트',address='서울 주소',region='서울',lat=37.5,lon=127.0,capacity=10,feeType='무료',baseFee=0,extraFee=0,dayPassFee=None,weekday=['22:00','06:00'],saturday=['00:00','24:00'],holiday=['00:00','24:00'],date='2026-12-01',notes='');r.update(kw);return r
class Test(unittest.TestCase):
    def fixture(self,rows,wrong_hash=False,count=None):
        raw=json.dumps(rows,ensure_ascii=False).encode();h=hashlib.sha256(raw).hexdigest()[:16] if not wrong_hash else '0'*16;f='part-'+h+'.json';m={'schema':1,'status':'ready','count':len(rows) if count is None else count,'shards':[{'region':'서울','file':f,'count':len(rows)}]};return {'data/manifest.json':json.dumps(m).encode(),'data/'+f:raw}.__getitem__
    def test_integrity(self):
        a=Audit(NOW);a.audit_db(self.fixture([row()]));self.assertEqual(len(a.rows),1);self.assertFalse(any(i['severity']=='error' for i in a.issues))
    def test_hash_count(self):
        a=Audit(NOW);a.audit_db(self.fixture([row()],True,3));self.assertIn('shard_hash_mismatch',a.checks);self.assertIn('manifest_count_mismatch',a.checks)
    def test_duplicate_identity(self):
        a=Audit(NOW);a.audit_db(self.fixture([row(),row()]));self.assertIn('duplicate_id',a.checks)
    def test_duplicate_candidate(self):
        a=Audit(NOW);a.audit_db(self.fixture([row(),row(id='2',lat=37.5001)]));self.assertIn('same_name_address_candidate',a.checks);self.assertIn('near_same_name_candidate',a.checks)
    def test_fee_and_access(self):
        a=Audit(NOW);a.inspect(row(baseFee=100,notes='관광버스 전용'), '서울');self.assertIn('free_positive_fee',a.checks);self.assertIn('restricted_access_candidate',a.checks)
    def test_bad_coordinates_and_date(self):
        a=Audit(NOW);a.inspect(row(lat=0,date='2020-01-01'),'서울');self.assertIn('invalid_coordinates',a.checks);self.assertIn('reference_date_over_365d',a.checks)
    def test_hours(self):
        self.assertTrue(time_ok('24:00'));self.assertFalse(time_ok('24:01'));a=Audit(NOW);a.inspect(row(),'서울');self.assertNotIn('hours_missing_or_malformed',a.checks)
    def test_live(self):
        a=Audit(NOW);a.inspect(row(id='1:abc'),'서울');obj={'status':'ok','displayAllowed':True,'matchedCount':1,'live':{'1:abc':{'providerId':'1','capacity':12,'available':0,'observedAt':'2026-12-09T09:59:00Z'}}};a.audit_live(lambda _:json.dumps(obj).encode());self.assertEqual(a.live['fresh_valid_count'],1);self.assertIn('live_capacity_difference',a.checks);self.assertEqual(a.live['base_matched_count'],1);self.assertEqual(a.live['base_missing_count'],0)
    def test_live_exact_id_not_prefix(self):
        a=Audit(NOW)
        a.inspect(row(id='100-2-000006:hashA'),'서울')
        a.inspect(row(id='100-2-000006:hashB',capacity=12),'서울')
        obj={'status':'ok','displayAllowed':True,'matchedCount':2,'live':{
            '100-2-000006:hashB':{'providerId':'1','capacity':12,'available':0,'observedAt':'2026-12-09T09:59:00Z'},
            '100-2-000006:hashC':{'providerId':'2','capacity':12,'available':5,'observedAt':'2026-12-09T09:59:00Z'}}}
        a.audit_live(lambda _:json.dumps(obj).encode())
        self.assertEqual(a.live['base_matched_count'],1)
        self.assertEqual(a.live['base_missing_count'],1)
        self.assertEqual(a.live['capacity_difference_count'],0)
        self.assertEqual(a.checks['live_base_id_missing'],1)
    def test_live_missing_legacy_prefix(self):
        a=Audit(NOW);a.inspect(row(id='1'),'서울')
        obj={'status':'ok','displayAllowed':True,'matchedCount':1,'live':{'1:abc':{'providerId':'1','capacity':10,'available':0,'observedAt':'2026-12-09T09:59:00Z'}}}
        a.audit_live(lambda _:json.dumps(obj).encode())
        self.assertEqual(a.live['base_missing_count'],1)
        self.assertEqual(a.live['base_matched_count'],0)
    def test_json_duplicate(self):
        with self.assertRaises(ValueError):decode(b'{"a":1,"a":2}')
    def test_report_and_exit(self):
        a=Audit(NOW);a.audit_db(self.fixture([row()],True));
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(a.report(pathlib.Path(t)),1);self.assertTrue((pathlib.Path(t)/'issues.csv').exists())
if __name__=='__main__':unittest.main()
