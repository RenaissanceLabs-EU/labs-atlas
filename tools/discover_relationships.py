"""Public-source discovery. Cache and candidate records stay outside the published data."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, re, subprocess, sys
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT/'data/cache/reuse'
LABS = json.loads((ROOT/'data/labs.json').read_text())['labs']
REFRESH = '--refresh' in sys.argv
NAME = r'[a-zA-Z0-9][a-zA-Z0-9._-]*'


def get(url):
    return subprocess.check_output(['curl','-fsSL','--max-time','35','--max-filesize','95000000',
                                    '--retry','1','--proto','=https',url], stderr=subprocess.PIPE)


def account(lab, key):
    u = urlparse(lab.get(key) or '')
    host = 'github.com' if key == 'github' else 'huggingface.co'
    owner = u.path.strip('/').split('/')[0]
    return owner if u.hostname == host and re.fullmatch(NAME, owner) else None


def github(owner, projects):
    if not projects:
        repos = json.loads(subprocess.check_output(['gh','api',f'users/{owner}/repos?sort=pushed&per_page=20'],stderr=subprocess.PIPE))
        projects = [r['name'] for r in repos if not r['fork'] and not r['private']][:3]
    results = {}
    for repo in projects:
        try:
            body = get(f'https://raw.githubusercontent.com/{owner}/{repo}/HEAD/README.md').decode()
            results[repo] = body
        except (UnicodeError,subprocess.SubprocessError):
            results[repo] = None
    return results


def collect(job):
    kind, key, args = job
    file = CACHE/kind/(key+'.json')
    if file.exists() and not REFRESH:
        return
    try:
        if kind == 'hf':
            result = json.loads(get(f'https://huggingface.co/api/models?author={key}&limit=100&sort=downloads&direction=-1&expand%5B%5D=cardData&expand%5B%5D=sha'))
            if not isinstance(result,list):
                raise ValueError('unexpected model response')
        elif kind == 'gh':
            result = github(key,args)
        else:
            pdf = get('https://arxiv.org/pdf/'+key)
            result = subprocess.run(['pdftotext','-','-'],input=pdf,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=40,check=True).stdout.decode()
        file.with_suffix('.tmp').write_text(json.dumps(result,ensure_ascii=False))
        file.with_suffix('.tmp').replace(file)
    except Exception as exc:
        if REFRESH and file.exists():
            file.rename(file.with_suffix('.stale'))
        print(kind,key,type(exc).__name__,flush=True)


def jobs(l):
    if owner := account(l,'huggingface'):
        yield 'hf',owner,None
    if owner := account(l,'github'):
        projects = []
        for h in l['github_highlights']:
            match = re.fullmatch('https://github.com/'+re.escape(owner)+'/('+NAME+')/?',h['url'],re.I)
            if match:
                projects.append(match[1])
        yield 'gh',owner,projects[:3]
    for p in l['papers']:
        m = re.fullmatch(r'https?://arxiv.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?',p['url'])
        if m:
            yield 'papers',m[1],None


def scan(kind):
    (CACHE/kind).mkdir(exist_ok=True,parents=True)
    queue = {k:(s,k,a) for lab in LABS for s,k,a in jobs(lab) if s==kind}
    print(kind,len(queue),'sources',flush=True)
    with ThreadPoolExecutor(3 if kind=='papers' else 5) as pool:
        list(pool.map(collect,queue.values()))


if __name__ == '__main__':
    with ThreadPoolExecutor(3) as pool:
        kinds = [s for s in sys.argv[1:] if s!='--refresh'] or ['papers','hf','gh']
        if not set(kinds) <= {'papers','hf','gh'}:
            raise SystemExit('Expected papers, hf or gh')
        list(pool.map(scan,kinds))
