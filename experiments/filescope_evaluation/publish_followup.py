"""Publish only the authorized FileScope follow-up branch; never merge."""
import argparse
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
BRANCH='feature/member2-filescope-scoring-followup'
API='https://api.github.com/repos/Gingin1216/agent-data-minimization'

def git(*args):
    executable='/mnt/e/Git/cmd/git.exe' if sys.platform!='win32' else 'E:/Git/cmd/git.exe'
    directory=subprocess.check_output(['wslpath','-w',str(ROOT)],text=True).strip() if sys.platform!='win32' else str(ROOT)
    return subprocess.check_output([executable,'-C',directory,*args],text=True).strip()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--publish',action='store_true');args=parser.parse_args()
    if not args.publish:parser.error('--publish required')
    if git('branch','--show-current')!=BRANCH or git('status','--porcelain'):
        raise SystemExit('Wrong branch or uncommitted changes; nothing published')
    sha=git('rev-parse','HEAD')
    exe='/mnt/e/Git/cmd/git.exe' if sys.platform!='win32' else 'E:/Git/cmd/git.exe'
    result=subprocess.run([exe,'-c','credential.interactive=never','credential','fill'],input='protocol=https\nhost=github.com\n\n',text=True,capture_output=True,check=True)
    credentials=dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
    if not credentials.get('password'):raise SystemExit('GitHub credential unavailable; never paste credentials in chat')
    headers={'Authorization':'Bearer '+credentials['password'],'User-Agent':'FileScope-followup','Accept':'application/vnd.github+json'}
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({'https':'http://127.0.0.1:7890'}))
    def api(path,data=None,method=None):
        request=urllib.request.Request(API+path,headers={**headers,'Content-Type':'application/json'},data=json.dumps(data).encode() if data is not None else None,method=method)
        return json.load(opener.open(request,timeout=40))
    latest=api('/branches/dev')['commit']['sha']
    if latest!='770dde116facf5edba786c0f5f81991f8a766f33':
        raise SystemExit('dev has changed; review latest changes before publishing; no reset or merge attempted')
    git('-c','http.proxy=http://127.0.0.1:7890','push','-u','origin',BRANCH)
    if git('ls-remote','origin','refs/heads/'+BRANCH).split()[0]!=sha:raise SystemExit('Remote commit mismatch')
    existing=api('/pulls?state=all&head=Gingin1216:'+BRANCH)
    body=(ROOT/'reports/filescope_followup_delivery_20261205/PR_description.md').read_text(encoding='utf-8')
    title='FileScope: signed scoring follow-up and FS-017 real validation'
    if existing:
        if len(existing)!=1 or existing[0]['state']!='open' or existing[0]['base']['ref']!='dev':raise SystemExit('Existing PR state mismatch; no duplicate PR created')
        number=existing[0]['number'];pr=api('/pulls/'+str(number),{'title':title,'body':body},'PATCH')
    else:
        pr=api('/pulls',{'title':title,'body':body,'head':BRANCH,'base':'dev'},'POST')
    checked=api('/pulls/'+str(pr['number']))
    if checked['head']['sha']!=sha or checked['state']!='open' or checked['merged'] or checked['base']['ref']!='dev':raise SystemExit('PR final verification failed; no merge attempted')
    receipt={'url':checked['html_url'],'state':checked['state'],'base':'dev','commit':sha,'files':checked['changed_files'],'merged':False}
    (ROOT.parent/'filescope_followup_publication_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False))

if __name__=='__main__':main()
