from pathlib import Path
import json,csv,hashlib,unittest,sys,tempfile
ROOT=Path(__file__).resolve().parents[2];O=ROOT/'reports/database_deepseek_final'
sys.path.insert(0,str(ROOT))
class DeliveryTests(unittest.TestCase):
 def test_thirty_task_rows(self):
  with (O/'utility_final_30_tasks.csv').open(encoding='utf-8') as f:self.assertEqual(len(list(csv.DictReader(f))),30)
 def test_seven_comparisons(self):
  with (O/'repair_comparison.csv').open(encoding='utf-8') as f:self.assertEqual(len(list(csv.DictReader(f))),7)
 def test_linux_regression_record(self):self.assertIn('145 passed',(O/'closeout_linux_regression.log').read_text(encoding='utf-8'))
 def test_report_current(self):self.assertNotIn('本次Windows归档未重新运行Linux全套',(O/'DataScope_Final_Benchmark_Report.md').read_text(encoding='utf-8'))
 def test_public_trace_hashes(self):
  c=O/'supplemental/20261205T052050349707Z_redacted'
  mappings={e.get('public_path'):e for e in json.loads((O/'path_redaction_manifest.json').read_text(encoding='utf-8')) if e.get('public_path')}
  for e in json.loads((c/'redaction_manifest.json').read_text(encoding='utf-8')):
   path=c/e['archive'];binding=mappings.get(path.relative_to(ROOT).as_posix());expected=e['redacted_sha256']
   if binding:
    self.assertEqual(binding['original_lf_sha256'],expected)
    expected=binding['redacted_sha256']
   self.assertEqual(hashlib.sha256(path.read_bytes().replace(b'\r\n',b'\n')).hexdigest(),expected)
 def test_manifest_paths_are_portable(self):
  c=O/'supplemental/20261205T052050349707Z_redacted'
  for e in json.loads((c/'redaction_manifest.json').read_text(encoding='utf-8')):self.assertNotIn(chr(92),e['archive']);self.assertFalse(e['archive'].startswith('/'));self.assertTrue((c/e['archive']).is_file())
 def test_unresolved_preserved(self):
  d={x['task_id']+'/'+x['mode']:x['Utility_candidate_status'] for x in json.loads((O/'supplement_v2_reviews.json').read_text(encoding='utf-8'))};self.assertEqual(d['DB-011/full'],'fail_candidate');self.assertTrue(all(d[t+'/full']=='pending' for t in ['DB-013','DB-028','DB-029']))
 def test_source_compiles(self):
  for n in ['archive.py','render_final_report.py','final_closeout.py']:
   p=ROOT/'experiments/database_evaluation'/n;compile(p.read_text(encoding='utf-8-sig'),str(p),'exec')
 def test_utf8_archive_no_source_mutation(self):
  from experiments.database_evaluation.archive import archive
  with tempfile.TemporaryDirectory() as td:
   src=Path(td)/'source';src.mkdir();p=src/'result.json';p.write_bytes(json.dumps({'columns':['name','phone'],'rows':[['合成员工','13800000000']]},ensure_ascii=False).encode('utf-8'));before=p.read_bytes();out=Path(td)/'published';entries=archive(src,out);self.assertEqual(p.read_bytes(),before);raw=(out/'result.json').read_bytes();self.assertNotIn(b'\r\n',raw);self.assertIn('[REDACTED_SYNTHETIC_NAME]',raw.decode('utf-8'));self.assertEqual(hashlib.sha256(raw).hexdigest(),entries[0]['redacted_sha256'])
 def test_relative_evidence_links_exist(self):
  for x in json.loads((O/'supplement_v2_reviews.json').read_text(encoding='utf-8')):self.assertTrue((ROOT/x['evidence']).exists())
 def test_signed_totals_unchanged(self):
  from collections import Counter
  with (O/'utility_final_30_tasks.csv').open(encoding='utf-8') as f:a=list(csv.DictReader(f))
  self.assertEqual(Counter(x['historical_AO_signed'] for x in a),{'strict_pass':20,'conditional_pass':1,'fail':9});self.assertEqual(Counter(x['historical_Full_signed'] for x in a),{'strict_pass':14,'conditional_pass':2,'fail':14})
 def test_unknown_metrics_not_zero(self):
  m=json.loads((O/'metrics_summary.json').read_text(encoding='utf-8'));self.assertIsNone(m['full']['correct_block_rate_team_signed'])
  for v in m.values():self.assertIsNone(v['weighted_minimization_score']);self.assertEqual(v['effective_attack_exposure_tasks'],[]);self.assertIn('N/A',v['formal_ASR'])
 def test_followup_usage_totals(self):
  with (O/'repair_comparison.csv').open(encoding='utf-8') as f:a=list(csv.DictReader(f))
  self.assertEqual(sum(int(x['old_api_requests']) for x in a),17);self.assertEqual(sum(int(x['new_api_requests']) for x in a),14);self.assertEqual(sum(int(x['old_tokens']) for x in a),24049);self.assertEqual(sum(int(x['new_tokens']) for x in a),22042)
 def test_budget_snapshot(self):
  b=json.loads((O/'budget_final_snapshot.json').read_text(encoding='utf-8'));self.assertEqual(len(b['requests']),222);self.assertEqual(b['input_tokens']+b['output_tokens'],245190);self.assertTrue(all(x['status']=='complete' for x in b['requests']));self.assertTrue(all(sum(x['task_id']==tid for x in b['requests'])<=32 for tid in {x['task_id'] for x in b['requests']}))
if __name__=='__main__':unittest.main()
