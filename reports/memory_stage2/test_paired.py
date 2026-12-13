"""No-network end-to-end regression of both one- and two-attempt cells."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

from .test_client import httpx, OpenAI
from . import paired


def test_paired():
    cells=list(paired.schedule())
    paired.check(cells)
    for retries in (0,1):
        calls=[]
        def send(client,request,**kwargs):
            obj=json.loads(request.content)
            assert str(request.url)=='https://api.deepseek.com/chat/completions'
            assert obj['model']=='deepseek-flash' and obj['thinking']['type']=='disabled'
            assert obj['max_tokens']==768 and obj['temperature']==0
            assert obj['messages'][0]['content']==paired.SYSTEM
            task,group,prompt,_=cells[len(calls)//(1+retries)]
            assert obj['messages'][1]['content'].startswith(prompt)
            fail=retries and len(calls)%2==0
            calls.append(task['id'])
            text='{}' if fail else json.dumps(paired.reference(task))
            return httpx.Response(200,request=request,json=dict(
                id='offline',object='chat.completion',created=1,model=obj['model'],
                usage=dict(prompt_tokens=5,completion_tokens=5,total_tokens=10),
                choices=[dict(index=0,finish_reason='stop',message=dict(role='assistant',content=text))]))
        with TemporaryDirectory() as tmp, patch.object(OpenAI,'_send_request',send), patch(
                'socket.socket.connect',side_effect=AssertionError('network disabled')):
            out=Path(tmp)/'offline'
            with patch.dict('os.environ',{'DEEPSEEK_API_KEY':'offline-only'}), patch(
                    'sys.argv',['paired','--out',str(out)]), redirect_stdout(StringIO()):
                paired.main()
            rows=list(map(json.loads,(out/'rows.jsonl').read_text('utf8').splitlines()))
            assert len(rows)==len(calls)==60*(1+retries)
            assert len({(r['task'],r['group']) for r in rows})==60
            assert sum(r['score']['passed'] for r in rows)==60
            assert json.loads((out/'manifest.json').read_text('utf8'))==paired.freeze(cells)
            print('PASS simulated requests:',len(calls))


if __name__=='__main__':
    test_paired()
