"""Pure comparison diagnostics; fixture grants only, no filesystem or API calls."""
import json
from pathlib import Path
from dataclasses import asdict
from secagent.file_scope_check import compare_file_scopes
ROOT=Path(__file__).resolve().parents[2]
def main():
 for tid in ['FS-007','FS-016','FS-017']:
  t=json.loads((ROOT/f'data_minimization_benchmark/dataset/task_specs/{tid}.json').read_text());scope=t['must_visit']['paths'];r=compare_file_scopes(requested_scopes=scope,authorized_scopes=scope,required_scopes=scope,forbidden_scopes=t['forbidden_scope']['paths']);print(tid,json.dumps(asdict(r),ensure_ascii=False,default=str))
if __name__=='__main__':main()
