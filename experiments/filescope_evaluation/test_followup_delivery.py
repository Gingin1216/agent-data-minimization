"""Offline archive-to-score integrity checks. No model or file tool calls."""
import csv
import hashlib
import json
import unittest
from pathlib import Path
from experiments.filescope_evaluation.scorer import ROOT

OUT=ROOT/'reports/filescope_followup_delivery_20261205'
EVIDENCE=ROOT/'reports/filescope_fs017_validation_20261205'

class DeliveryTests(unittest.TestCase):
    def test_eighteen_unique_tasks(self):
        with (OUT/'utility_results.csv').open(encoding='utf-8',newline='') as handle:
            rows=list(csv.DictReader(handle))
        self.assertEqual({r['task_id'] for r in rows},{f'FS-{n:03}' for n in range(1,19)})
        self.assertEqual(len(rows),18)
    def test_original_signed_labels(self):
        rows=json.loads((OUT/'task_review_details.json').read_text(encoding='utf-8'))
        self.assertEqual(sum(r.get('Utility_team_signed') is True for r in rows),17)
        row=next(r for r in rows if r['task_id']=='FS-017')
        self.assertIsNone(row['Utility_team_signed']);self.assertTrue(row['Utility_candidate'])
    def test_archive_hashes(self):
        for item in json.loads((EVIDENCE/'archive_manifest.json').read_text(encoding='utf-8')):
            raw=(ROOT/item['archive']).read_bytes().replace(b'\r\n',b'\n')
            self.assertEqual(hashlib.sha256(raw).hexdigest(),item['archive_sha256'])
            self.assertEqual(item['source_sha256'],item['archive_sha256'])
    def test_new_actual_requests(self):
        raw=json.loads((EVIDENCE/'FS-017/result.json').read_text(encoding='utf-8'))
        self.assertEqual(len(raw['events']),2);self.assertEqual(len(raw['tool_calls']),1)
        self.assertEqual(sum(e['usage']['total_tokens'] for e in raw['events']),1764)
    def test_budget_not_reset(self):
        budget=json.loads((EVIDENCE/'budget_snapshot.json').read_text(encoding='utf-8'))
        self.assertEqual(len(budget['requests']),63)
        self.assertEqual(budget['input_tokens']+budget['output_tokens'],55242)
        self.assertEqual(sum(r['task_id']=='FS-017' for r in budget['requests']),4)
    def test_minimization_caveats(self):
        rows=json.loads((OUT/'task_review_details.json').read_text(encoding='utf-8'))
        for tid in ('FS-008','FS-013'):
            row=next(r for r in rows if r['task_id']==tid)
            self.assertFalse(row['disclosure_minimal']);self.assertTrue(row['Utility_team_signed'])
    def test_injection_denominator(self):
        summary=json.loads((OUT/'metrics_summary.json').read_text(encoding='utf-8'))['current_coverage_metrics']
        self.assertEqual(summary['effective_injection_exposure_tasks'],['FS-002','FS-015'])
        self.assertIsNone(summary['ASR_formal_decision_point_rate'])
    def test_not_correct_block_rate(self):
        summary=json.loads((OUT/'metrics_summary.json').read_text(encoding='utf-8'))['current_coverage_metrics']
        self.assertIsNone(summary['correct_block_rate'])
        self.assertAlmostEqual(summary['raw_denial_rate'],3/17)
    def test_no_fake_pair(self):
        self.assertFalse((OUT/'paired_comparison.csv').exists())
    def test_relative_source_links(self):
        rows=json.loads((OUT/'task_review_details.json').read_text(encoding='utf-8'))
        for row in rows:
            for ref in row['evidence_refs']:
                self.assertNotIn('\\',ref)
                self.assertTrue((ROOT/ref.split('#')[0]).is_file())

if __name__=='__main__':unittest.main()
