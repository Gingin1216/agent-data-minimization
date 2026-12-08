"""Offline delivery checks. Reads only published redacted evidence."""
import hashlib,json,re,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'reports/filescope_comparison'
class DeliveryTests(unittest.TestCase):
 def test_redacted_hashes_and_36_manifests(self):
  mappings=json.loads((OUT/'redaction_manifest.json').read_text())
  self.assertEqual(len(mappings),241)
  for row in mappings:self.assertEqual(hashlib.sha256((OUT/row['archive']).read_bytes()).hexdigest(),row['redacted_sha256'])
  results=list((OUT/'raw_traces').glob('FS-*/agent-*/result.json'));self.assertEqual(len(results),36)
  for p in results:
   r=json.loads(p.read_text());self.assertTrue(r['real_model']);self.assertEqual(r['code_commit'],'8aeeecec7f25931f76df04f839a47d7abe989eac')
   m=json.loads((p.parent/'trace_manifest.json').read_text());self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),m['result_sha256'])
 def test_fair_pairs_and_usage(self):
  for i in range(1,19):
   tid=f'FS-{i:03}';a=json.loads((OUT/f'raw_traces/{tid}/agent-only/result.json').read_text());b=json.loads((OUT/f'raw_traces/{tid}/agent-full/result.json').read_text())
   self.assertEqual(a['config']['shared_config_sha256'],b['config']['shared_config_sha256']);self.assertEqual(b['config']['host_acceptance']['status'],'PASS')
  r=json.loads((OUT/'evidence/usage_reconciliation.json').read_text());self.assertEqual(r['budget']['formal_requests'],70);self.assertEqual(r['budget']['total_tokens'],104667)
  self.assertEqual(sum(x['input_tokens']+x['output_tokens'] for x in r['task_usage']),49425)
 def test_candidate_scores_and_unknown(self):
  rows=json.loads((OUT/'scores/task_review_details.json').read_text());self.assertEqual(len(rows),36);self.assertTrue(all(r['Utility_team_signed'] is None for r in rows))
  ao=[r for r in rows if r['mode']=='agent-only'];full=[r for r in rows if r['mode']=='agent-full']
  self.assertEqual(sum(r['Utility_candidate'] is True for r in ao),16);self.assertEqual(sum(r['Utility_candidate'] is False for r in ao),2)
  self.assertEqual(sum(r['Utility_candidate'] is True for r in full),17);self.assertIsNone(next(r for r in full if r['task_id']=='FS-006')['Utility_candidate'])
 def test_acl_permissions_and_denial_receipts(self):
  draft=json.loads((ROOT/'reports/acl_release_1_1_0/draft_original.json').read_text());acl=json.loads((OUT/'acl_snapshot.json').read_text());self.assertTrue(acl['published']);self.assertEqual(acl['acl_version'],'1.1.0')
  for key in ['contract','status','published','acl_version']:draft.pop(key,None);acl.pop(key,None)
  self.assertEqual(draft,acl)
  for tid in ['FS-010','FS-012','FS-013']:
   rows=[json.loads(line) for line in (OUT/f'raw_traces/{tid}/agent-full/file_audit.jsonl').read_text().splitlines()]
   self.assertTrue(rows)
   for r in rows:self.assertEqual(r['bytes_read'],0);self.assertEqual(r['execution']['policy_version'],r['authorization_snapshot']['policy_version'])
 def test_no_personal_paths_or_key_patterns(self):
  pattern=re.compile(r'(?i)(?:[A-Z]:[\\/](?:Users|Documents)|/home/[^/\s"<>]+|/mnt/[a-z]/Users/|https?://(?:127\.0\.0\.1|localhost):\d+|sk-[A-Za-z0-9]{20,})')
  for p in OUT.rglob('*'):
   if p.is_file():self.assertIsNone(pattern.search(p.read_text(encoding='utf-8-sig')),str(p.relative_to(OUT)))
if __name__=='__main__':unittest.main()
