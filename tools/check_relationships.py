"""Re-fetch the precise public evidence referred to by each reviewed claim."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
import re
import subprocess
from relationships import DATA, validate
from research_stack import extra_rows


@lru_cache(None)
def fetch(url):
    raw = url.replace('github.com/', 'raw.githubusercontent.com/').replace('/blob/', '/raw/' if 'huggingface.co/' in url else '/')
    data = subprocess.check_output(['curl', '--max-filesize', '95000000', '--proto', '=https', '--max-time', '45', '--retry', '2', '-fsSL', raw])
    if 'arxiv.org/' in url:
        return subprocess.check_output(['pdftotext', '-', '-'], input=data, timeout=40).decode().split('\f')
    return data.decode().splitlines()


def check(row):
    lines = fetch(row['source'])
    numbers = list(map(int, re.findall(r'\d+', row['locator'])))
    if numbers[-1] > len(lines):
        raise ValueError('Evidence location is beyond end of source')
    passage = ' '.join(lines[numbers[0]-1:numbers[-1]])
    if hashlib.sha256(' '.join(passage.split()).encode()).hexdigest() != row['sha256']:
        raise ValueError('Evidence changed. Review manually.')


if __name__ == '__main__':
    rows = json.loads(DATA.read_text())
    names = {r['id'] for r in json.loads((DATA.parent/'labs.json').read_text())['labs']}
    validate(rows, names)
    rows.extend(extra_rows(names))
    failures = 0
    with ThreadPoolExecutor(5) as pool:
        jobs = [(r, pool.submit(check, r)) for r in rows]
        for r, job in jobs:
            if job.exception():
                failures += 1
                print(r['source'], r['locator'], job.exception())
    print(f'{len(rows)-failures}/{len(rows)} evidence passages matched')
    raise SystemExit(bool(failures))
