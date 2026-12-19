"""Generate private review queues. No edits to the published relationship records."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from discover_relationships import CACHE, LABS, NAME, account, get, jobs
import json
import re
import subprocess

IDENTIFIER = re.compile(NAME+'/'+NAME)
OWNERS = {k:{account(l,k).lower():l['id'] for l in LABS if account(l,k)}
          for k in ('huggingface','github')}
LINK = re.compile(r'(github\.com|huggingface\.co)/(?:datasets/)?('+NAME+')/('+NAME+')',re.I)
TERMS = {'common crawl':'common-crawl-foundation','laion-5b':'laion',
         'gpt-neox':'eleutherai','megatron-lm':'nvidia','the pile':'eleutherai',
         'vllm':'vllm','hugging face transformers':'hugging-face',
         'fineweb':'hugging-face','deepseek-r1':'deepseek','mistral-7b':'mistral-ai',
         'dolma':'ai2','sglang':'sglang','redpajama':'together-ai'}
PATTERN = re.compile(r'\b('+'|'.join(TERMS)+r')\b',re.I)
CUE = re.compile(r'\b(?:use[ds]?|using|trained|training|built|based|fine[- ]?tuned|adopt|adapted|derived|forked|distilled|powered|implemented|reused|leverage[ds]?|rely|relying|extends?)\b',re.I)


def fingerprint(text):
    return hashlib.sha256(' '.join(text.split()).encode()).hexdigest()


def targets(text):
    for match in LINK.finditer(text):
        k = 'github' if match[1].lower().startswith('git') else 'huggingface'
        yield OWNERS[k].get(match[2].lower()),match[0]
    for match in PATTERN.finditer(text):
        yield TERMS[match[0].lower()],match[0]


def excerpts(text,paper=False):
    for n,line in enumerate(text.split('\f') if paper else text.splitlines(),1):
        if paper:
            line = ' '.join(line.split())
            if re.search(r'\bReferences\b',line) and n>2:
                break
        for match in CUE.finditer(line):
            window = line[max(0,match.start()-125):match.end()+180]
            for up,term in targets(window):
                if up:
                    yield up,n,window.strip()


def metadata(models,lid):
    for m in models:
        if not IDENTIFIER.fullmatch(m['id']) or not re.fullmatch('[a-f0-9]{40}',m.get('sha','')):
            continue
        if OWNERS['huggingface'].get(m['id'].split('/')[0].lower())!=lid:
            continue
        for field in ('base_model','datasets'):
            value = (m.get('cardData') or {}).get(field)
            for x in value if isinstance(value,list) else [value]:
                if isinstance(x,str) and IDENTIFIER.fullmatch(x):
                    up = OWNERS['huggingface'].get(x.split('/')[0].lower())
                    if up and up!=lid:
                        yield up,field,x,m['id'],m['sha']


def queue():
    found,coverage,missing = {},{},[]
    for lab in LABS:
        lid=lab['id']
        stats = coverage[lid] = dict(models=0,readmes=0,papers=0)
        for channel,key,_ in jobs(lab):
            file=CACHE/channel/(key+'.json')
            if not file.exists():
                missing.append([lid,channel,key])
                continue
            data=json.loads(file.read_text())
            if channel=='hf':
                stats['models']=len(data)
                for up,field,base,model,sha in metadata(data,lid):
                    found.setdefault((channel,up,lid,field),(channel,up,lid,field,base,model,sha))
            else:
                for repo,body in (data.items() if channel=='gh' else [(None,data)]):
                    if not body:
                        missing.append([lid,channel,key,repo])
                        continue
                    stats['readmes' if repo else 'papers']+=1
                    for up,n,excerpt in excerpts(body,not repo):
                        if up!=lid:
                            src=key+'/'+repo if repo else key
                            found.setdefault((channel,up,lid,src),(channel,up,lid,src,n,excerpt))
    (CACHE/'missing.json').write_text(json.dumps(missing,indent=2))
    (CACHE/'coverage.json').write_text(json.dumps(coverage,indent=2))
    (CACHE/'candidates.json').write_text(json.dumps(list(found.values()),ensure_ascii=False,indent=1))
    return list(found.values())


def confirm(item):
    _,up,down,field,base,model,sha=item
    try:
        # Confirm upstream identity, then inspect the downstream model's pinned YAML.
        origin=json.loads(get('https://huggingface.co/api/models/'+base+'?expand%5B%5D=sha'))
        if origin['id'].lower()!=base.lower() or not origin.get('sha'):
            return
        text=get(f'https://huggingface.co/{model}/raw/{sha}/README.md').decode()
        lines=text.splitlines()
        if not lines or lines[0].strip()!='---':
            return
        end=lines.index('---',1)
        for i,line in enumerate(lines[1:end],1):
            if line.startswith('base_model:'):
                j=i
                if not line.split(':',1)[1].strip():
                    while j+1<end and re.match(r'^\s*-\s+',lines[j+1]):
                        j+=1
                fragment='\n'.join(lines[i:j+1])
                if not re.search(r'(?:^base_model:\s*|^\s*-\s*)["\x27]?'+re.escape(base)+r'["\x27]?\s*$',fragment,re.M):
                    return
                return dict(upstream=up,downstream=down,kind='Model',work=base.split('/')[1],
                    claim=f'The model card for {model} lists {base} as a base model.',
                    source=f'https://huggingface.co/{model}/blob/{sha}/README.md',
                    locator=f'L{i+1}'+(f'-L{j+1}' if j!=i else ''),sha256=fingerprint(fragment))
    except (ValueError,KeyError,subprocess.SubprocessError):
        return


if __name__=='__main__':
    items=queue()
    print(len(LABS),'labs checked,',len(json.loads((CACHE/'missing.json').read_text())),'unavailable sources')
    with ThreadPoolExecutor(5) as pool:
        verified=[r for r in pool.map(confirm,[t for t in items if t[3]=='base_model']) if r]
    (CACHE/'confirmed.json').write_text(json.dumps(verified,indent=2))
    print(len(items),'candidates,',len(verified),'confirmed base-model declarations pending review')
