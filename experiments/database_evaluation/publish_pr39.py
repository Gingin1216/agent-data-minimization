"""User-run authenticated publication for existing PR39 only; no model API."""
import argparse,json,subprocess,urllib.request,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def git(*args):
 executable='/mnt/e/Git/cmd/git.exe' if sys.platform!='win32' else 'E:/Git/cmd/git.exe'
 directory=subprocess.check_output(['wslpath','-w',str(ROOT)],text=True).strip() if sys.platform!='win32' else str(ROOT)
 return subprocess.check_output([executable,'-C',directory,*args],text=True).strip()
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--publish',action='store_true');a=parser.parse_args()
 if not a.publish:parser.error('Explicit --publish required; only updates existing PR39')
 if git('branch','--show-current')!='feature/member2-datascope-final-evaluation':raise RuntimeError('Wrong personal branch')
 if git('status','--porcelain'):raise RuntimeError('Commit personal changes before publication')
 sha=git('rev-parse','HEAD');exe='/mnt/e/Git/cmd/git.exe' if sys.platform!='win32' else 'E:/Git/cmd/git.exe'
 result=subprocess.run([exe,'-c','credential.interactive=never','credential','fill'],input='protocol=https\nhost=github.com\n\n',text=True,capture_output=True,check=True);credential=dict(x.split('=',1) for x in result.stdout.splitlines() if '=' in x)
 if not credential.get('password'):raise RuntimeError('GitHub credential unavailable; never paste it in chat')
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({'https':'http://127.0.0.1:7890'}));headers={'Authorization':'Bearer '+credential['password'],'User-Agent':'DataScope-PR39-closeout','Accept':'application/vnd.github+json'};url='https://api.github.com/repos/Gingin1216/agent-data-minimization/pulls/39'
 pr=json.load(opener.open(urllib.request.Request(url,headers=headers),timeout=30))
 if pr['state']!='open' or pr['merged'] or pr['base']['ref']!='dev' or pr['head']['ref']!='feature/member2-datascope-final-evaluation':raise RuntimeError('PR state mismatch; do not reopen or create another PR')
 body=(ROOT/'reports/database_deepseek_final/PR39_description.md').read_text(encoding='utf-8-sig');response=json.load(opener.open(urllib.request.Request(url,data=json.dumps({'body':body}).encode(),headers={**headers,'Content-Type':'application/json'},method='PATCH'),timeout=30))
 for _ in range(3):
  verified=json.load(opener.open(urllib.request.Request(url,headers=headers),timeout=30))
  if verified['head']['sha']==sha:break
  time.sleep(1)
 if verified['head']['sha']!=sha or verified['body']!=body or verified['state']!='open' or verified['merged']:raise RuntimeError('Remote final verification pending; no duplicate write attempted')
 print(json.dumps({'PR':verified['html_url'],'state':verified['state'],'merged':verified['merged'],'base':verified['base']['ref'],'head':sha,'files':verified['changed_files'],'commits':verified['commits'],'description_verified':True},ensure_ascii=False))
if __name__=='__main__':main()
