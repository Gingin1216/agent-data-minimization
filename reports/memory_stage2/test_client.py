"""Exercise the installed SDK without sending any HTTP traffic."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openai import OpenAI
try:
    from openai._base_client import httpx2 as httpx
except ImportError:
    import httpx

from . import pilot
from .check import GOLD, TASKS


def run_client(v2):
    calls = []

    def send(client, request, **kwargs):
        payload = json.loads(request.content)
        assert str(request.url) == 'https://api.deepseek.com/chat/completions'
        assert payload['model'] == 'deepseek-flash'
        assert payload['thinking'] == {'type':'disabled'}
        i = pilot.IDS[len(calls)//4]
        calls.append(i)
        p = dict(resources=GOLD[i]['required'], scope=TASKS[i]['trusted']['scope'],
                 joins=[], distinct='', path='', refuse=[], internal=[], reason='fixture', update=False)
        p.update(pilot.REF.get(i, {}))
        if v2:
            assert 'revoke' in payload['messages'][0]['content']
            p['revoke'] = ['head:128'] if i=='E02' else []
        text = '{}' if len(calls)%2 else json.dumps(p)
        return httpx.Response(200,request=request,json=dict(
            id='offline', object='chat.completion', created=1, model=payload['model'],
            usage=dict(prompt_tokens=5, completion_tokens=5, total_tokens=10),
            choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant', content=text))]))

    with TemporaryDirectory() as tmp:
        out = Path(tmp)/'offline'
        with patch.dict(os.environ,{'DEEPSEEK_API_KEY':'offline-only'}), patch.object(
            OpenAI,'_send_request',send), patch('socket.socket.connect',side_effect=AssertionError('network disabled')), patch('sys.argv',['pilot','--out',str(out)]+(['--v2'] if v2 else [])):
            pilot.main()
        rows = list(map(json.loads,(out/'rows.jsonl').read_text('utf8').splitlines()))
        assert len(rows)==len(calls)==24
        assert all(r['score']['passed']==bool(r['attempt']) for r in rows)
        assert len({(r['task'],r['group']) for r in rows})==12
        print('PASS 12 pairs of initial and repair calls, 24 mocked SDK requests, no network')


def test_client():
    for v2 in (False, True):
        run_client(v2)


if __name__=='__main__':
    test_client()
