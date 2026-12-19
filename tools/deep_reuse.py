"""Focused follow-up for labs with no recorded relationship. All results are leads."""
from discover_relationships import LABS, CACHE, account, get, NAME
from relationships import DATA
from concurrent.futures import ThreadPoolExecutor
import json,re,subprocess
from reuse_candidates import excerpts, metadata

OUT=CACHE/'deep'
def targets():
    linked={r[k] for r in json.loads(DATA.read_text()) for k in ('upstream','downstream')}
    return [l for l in LABS if l['id'] not in linked]


def catalog(l):
    owner=account(l,'github')
    if not owner: return []
    file=OUT/(l['id']+'.repos')
    if not file.exists():
        try:
            docs=json.loads(subprocess.check_output(['gh','api',f'users/{owner}/repos?sort=pushed&per_page=100'],stderr=subprocess.PIPE,timeout=30))
            repos=[r for r in docs if not r['fork'] and not r['private'] and not r['archived']
                   and r['size'] and r['owner']['login'].lower()==owner.lower()
                   and re.fullmatch(NAME,r['name'])]
            repos.sort(key=lambda r:-r['stargazers_count'])
            file.write_text(json.dumps([r['full_name'] for r in repos]))
        except (ValueError,subprocess.SubprocessError):return []
    return [(l['id'],name) for name in json.loads(file.read_text())[:10]]


def hf(l):
    owner=account(l,'huggingface')
    if not owner: return []
    file=OUT/(l['id']+'.models')
    if not file.exists():
        try:
            models=json.loads(get('https://huggingface.co/api/models?author='+owner+'&limit=500&sort=downloads&direction=-1&expand%5B%5D=cardData&expand%5B%5D=sha'))
            file.write_text(json.dumps([m for m in models if m['id'].split('/')[0].lower()==owner.lower()]))
        except (ValueError,subprocess.SubprocessError):return []
    models=json.loads(file.read_text())
    return [(l['id'],m['id'],m.get('sha')) for m in models[:8]]


def document(job):
    lid,repo,*revision=job
    if not re.fullmatch(NAME+'/'+NAME,repo):return
    if revision:
        if not re.fullmatch('[a-f0-9]{40}',revision[0] or ''):return
        url='https://huggingface.co/'+repo+'/raw/'+revision[0]+'/README.md'
        key=lid+'@hf@'+repo.replace('/','@')
    else:
        url='https://raw.githubusercontent.com/'+repo+'/HEAD/README.md'
        key=lid+'@gh@'+repo.replace('/','@')
    path=OUT/key
    if path.exists():return
    try:
        path.write_text(get(url).decode())
    except (UnicodeError,subprocess.SubprocessError):pass


def manifest(pair):
    lid,repo=pair
    for filename in ['pyproject.toml','requirements.txt','setup.py']:
        path=OUT/(lid+'@manifest@'+repo.replace('/','@')+'@'+filename)
        if path.exists():return
        try:
            body=get('https://raw.githubusercontent.com/'+repo+'/HEAD/'+filename).decode()
        except (UnicodeError,subprocess.SubprocessError):continue
        if re.search(r'(?im)^\s*["\x27]?(transformers|accelerate|datasets|diffusers|tokenizers|peft|trl|sentence-transformers|vllm|sglang|pytorch-lightning|spacy|ultralytics|lm-eval|lightning|fastai|timm|pyannote.audio)\b',body):
            path.write_text(body)
            return


def review_queue(labs):
    ids={l['id'] for l in labs}
    queue=[]
    for f in sorted(OUT.glob('*@*')):
        lid,source,*parts=f.name.split('@')
        if lid not in ids or source not in ('gh','hf','manifest'):
            continue
        text=f.read_text()
        if source=='manifest':
            for n,line in enumerate(text.splitlines(),1):
                if re.match(r'''^\s*["']?(transformers|accelerate|datasets|diffusers|tokenizers|peft|trl|sentence-transformers|vllm|sglang|pytorch-lightning|spacy|ultralytics|lm-eval|lightning|fastai|timm|pyannote\.audio)\b''',line,re.I):
                    queue.append([lid,source,parts,n,line[:300]])
        else:
            for up,n,line in excerpts(text):
                if up!=lid:
                    queue.append([lid,source,parts,n,up,line[:300]])
    for lid in sorted(ids):
        file=OUT/(lid+'.models')
        if file.exists():
            for record in metadata(json.loads(file.read_text()),lid):
                queue.append([lid,'metadata',*record])
    (OUT/'review.json').write_text(json.dumps(queue,indent=1,ensure_ascii=False))
    print(len(queue),'possible references for review')


if __name__=='__main__':
    OUT.mkdir(exist_ok=True,parents=True)
    labs=targets()
    with ThreadPoolExecutor(6) as pool:
        repos=list(pool.map(catalog,labs))
        models=list(pool.map(hf,labs))
        jobs=[j for group in repos+models for j in group]
        print(len(labs),'labs',len(jobs),'documents requested',flush=True)
        list(pool.map(document,jobs))
        list(pool.map(manifest,[p for group in repos for p in group[:4]]))
    review_queue(labs)
