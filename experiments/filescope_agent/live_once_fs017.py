"""Exactly one authorized FS-017 run; bounded prefix syscall evidence."""
import argparse
import json
import os
import sys
from pathlib import Path

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--budget-root', type=Path, required=True)
    args = parser.parse_args()
    ledger = json.loads((args.budget_root/'global.json').read_text())
    own = [r for r in ledger['requests'] if r['task_id'] == 'FS-017']
    if any(r['status'] != 'complete' for r in ledger['requests']) or len(own) > 26 or ledger['input_tokens']+ledger['output_tokens'] >= 1000000:
        raise SystemExit('Budget prerequisite failed; no request sent')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    claim = args.output.with_suffix('.once')
    with claim.open('x') as handle:
        handle.write('One authorized run claimed. Never automatically retry.\n')
    from experiments.filescope_agent import extended_live
    original_read = os.read
    evidence = []
    def audited_read(fd, count):
        try:
            target = os.readlink(f'/proc/self/fd/{fd}')
        except OSError:
            target = ''
        chunk = original_read(fd, count)
        if target == str(args.output.resolve()/'fixture/work/logs/service.log'):
            evidence.append({'requested_bytes': count, 'returned_bytes':len(chunk)})
        return chunk
    os.read = audited_read
    sys.argv = ['extended_live',str(args.output),'--task-ids','FS-017','--budget-root',str(args.budget_root)]
    try:
        extended_live.main()
    finally:
        os.read = original_read
        if args.output.exists():
            (args.output/'prefix_io_audit.json').write_text(json.dumps({'calls':evidence,'total_tool_read_bytes':sum(e['returned_bytes'] for e in evidence),'scope':'Actual os.read on isolated service.log only; trusted fixture was already in host memory'},indent=2))

if __name__ == '__main__':
    main()
