"""Reviewed, directed reuse claims. No network access during a site build."""
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlparse

DATA = Path(__file__).resolve().parents[1] / 'data/relationships.json'
KINDS = ('Code', 'Data', 'Evaluation', 'Model', 'Tokenizer', 'Hardware', 'Dependency', 'Usage example')
HOSTS = {'github.com': 'GitHub', 'huggingface.co': 'Hugging Face', 'arxiv.org': 'Paper'}


def validate(rows, ids):
    seen = set()
    for r in rows:
        a, b = r['upstream'], r['downstream']
        key = (a, b, r['work'], r['kind'])
        if a not in ids or b not in ids or a == b or key in seen:
            raise ValueError(f'Invalid or repeated connection {key}')
        seen.add(key)
        if r['kind'] not in KINDS or not r['claim'].strip() or not r['work'].strip():
            raise ValueError(f'Missing claim or category for {key}')
        paper = re.fullmatch(r'https://arxiv\.org/pdf/\d{4}\.\d{4,5}v[1-9]\d*', r['source'])
        repo = re.fullmatch(r'https://(github\.com|huggingface\.co)/[\w.-]+/[\w.-]+/blob/[0-9a-f]{40}/(.+)', r['source'])
        if repo:
            host, path = repo.groups()
            if host == 'huggingface.co':
                if path != 'README.md' and not (r['kind'] == 'Code' and re.fullmatch(
                        r'modeling_[\w-]+\.py|modules\.json|config_sentence_transformers\.json', path)):
                    raise ValueError(f'Unsupported Hugging Face file for {key}')
            elif not re.fullmatch(r'(?:[\w-]+/)*README\.md|docs/[\w-]+\.md|pyproject\.toml|requirements\.txt|setup\.py|(?:[\w-]+/)*[\w-]+\.py', path):
                raise ValueError(f'Unsupported GitHub file for {key}')
        if r['kind']=='Dependency' and (not repo or repo[1]!='github.com' or r['source'].endswith('.md')):
            raise ValueError(f'Expected a pinned GitHub dependency file for {key}')
        if repo and host == 'github.com' and not path.endswith('.md'):
            manifest = r['source'].endswith(('/requirements.txt','/pyproject.toml','/setup.py'))
            if r['kind'] != ('Dependency' if manifest else 'Code'):
                raise ValueError(f'File type does not support claim for {key}')
        loc = re.fullmatch(r'L([1-9]\d*)(?:-L([1-9]\d*))?', r['locator'])
        if not ((paper and re.fullmatch(r'page=[1-9]\d*', r['locator'])) or
                (repo and loc and int(loc[2] or loc[1]) >= int(loc[1]))):
            raise ValueError(f'Expected a pinned source and precise location for {key}')
        if not re.fullmatch('[0-9a-f]{64}', r['sha256']):
            raise ValueError(f'Missing evidence fingerprint for {key}')


def provider(r):
    return HOSTS[urlparse(r['source']).netloc]


def citation(r):
    host = provider(r)
    where = r['locator']
    ref = where.replace('page=', 'p. ').replace('-L', '–')
    plain = '?plain=1' if host == 'GitHub' else ''
    url = escape(r['source'] + plain + '#' + where)
    return f'<a class="evidence" target="_blank" rel="noopener" href="{url}">{host} · {ref} ↗</a>'


class Relationships:
    def __init__(self, labs):
        self.labs = {lab["id"]: lab for lab in labs}
        self.names = {lab['id']: lab['name'] for lab in labs}
        self.coverage = json.loads((DATA.parent / 'reuse-coverage.json').read_text())
        self.logos = {lab['id'] for lab in labs if (DATA.parents[1]/'assets/logos'/(lab['id']+'.png')).is_file()}
        self.rows = json.loads(DATA.read_text(encoding='utf-8'))
        validate(self.rows, self.names)
        self.groups = defaultdict(list)
        self.peers = set()
        for row in self.rows:
            self.groups[row['upstream'], row['work']].append(row)
            self.peers.update([row['upstream'], row['downstream']])

    def lab(self, lid):
        return f'<a href="/labs/{lid}/#relationships">{escape(self.names[lid])}</a>'

    def profile(self, lid, logo=None):
        if lid not in self.peers:
            return ''
        grouped = defaultdict(list)
        for row in self.rows:
            if row['downstream'] == lid:
                grouped[row['upstream']].append(('Builds on', row))
            elif row['upstream'] == lid:
                grouped[row['downstream']].append(('Used by', row))

        cards = []
        for peer, entries in sorted(grouped.items(), key=lambda item: (-len(item[1]), self.names[item[0]].casefold())):
            icon = logo(self.labs[peer], 'logo sm') if logo else ''
            direction = entries[0][0] if len({d for d, _ in entries}) == 1 else 'Both directions'
            count = f' · {len(entries)} connections' if len(entries) > 1 else ''
            lines = ''.join(f"""<div class="reuse-line">
                <small>{label} · {escape(row['kind'])}</small>
                <strong>{escape(row['work'])}</strong>
                <p>{escape(row['claim'])} {citation(row)}</p></div>""" for label, row in entries)
            cards.append(f"""<details class="peer"><summary class="nb">{icon}
                <span><b>{escape(self.names[peer])}</b><small>{direction}{count}</small></span></summary>
                <div class="peer-body">{lines}View {self.lab(peer)} →</div></details>""")

        more = ''
        if len(cards) > 8:
            more = f"""<details class="more-peers"><summary>{len(cards)-8} more labs</summary>
                <div class="nb-grid">{''.join(cards[8:])}</div></details>"""
        return f"""<section class="wrap nearby peer-section" id="relationships">
          <div class="peer-heading"><h2>Research connections</h2>
          <a href="/connections/?lab={lid}">Explore graph →</a></div>
          <div class="nb-grid">{''.join(cards[:8])}</div>{more}</section>"""

    def directory(self):
        sections = []
        order = sorted(self.groups, key=lambda k: (-len(self.groups[k]), k[1]))
        for a, work in order:
            items = []
            for r in self.groups[a, work]:
                b = r['downstream']
                items.append(f"""<li data-to="{b}" data-kind="{r['kind']}" data-source="{provider(r)}">
                    <div>Used by <strong>{self.lab(b)}</strong> <span class="eyebrow">{r['kind']}</span></div>
                    <p>{escape(r['claim'])} {citation(r)}</p></li>""")
            sections.append(f"""<section class="reuse-group" data-from="{a}">
              <div><h2>{escape(work)}</h2>From {self.lab(a)}</div>
              <ul>{''.join(items)}</ul></section>""")
        def option(i):
            counts = self.coverage.get(i)
            coverage = 'No scan recorded yet.'
            if counts:
                details = []
                for key, label in [('models','model record'), ('readmes','README'), ('papers','paper')]:
                    n = counts[key]
                    if n:
                        details.append(f"{n} {label}" + ('s' if n != 1 else ''))
                coverage = ('The initial scan covered ' + ', '.join(details) + '.') if details else 'The listed accounts returned no usable sources.'
                if counts.get('follow_up'):
                    extra=counts['follow_up']
                    coverage += (f" Follow-up scan covered {extra['model_cards']} model cards "
                                 f"and {extra['project_readmes']} project READMEs.")
            return (f'<option value="{i}" data-logo="{int(i in self.logos)}" '
                    f'data-linked="{int(i in self.peers)}" data-coverage="{escape(coverage)}">{escape(self.names[i])}</option>')

        labs = ''.join(option(i)
                       for i in sorted(self.names, key=lambda i:self.names[i].casefold()))
        kinds = ''.join(f'<option>{k}</option>' for k in KINDS)
        return f"""<main id="main">
        <section class="intro network-intro">
          <p class="eyebrow">Open Labs Atlas · Connections</p>
          <h1>How labs build on each other</h1>
          <p class="lede">Follow a model, dataset or tool from its source to the teams that used it.</p>
        </section>
        <div class="wrap reuse">
          <details><summary>How we check connections</summary>
          <p>The Atlas checked {len(self.coverage)} lab profiles and found evidence for {len(self.peers)}. The initial scan covered up to 100 models and three repositories per account, plus linked arXiv papers. A second pass checked up to 500 models and ten repositories for each of the 119 initially unconnected labs. A manual review of the remaining 17 included downstream projects and individual code changes. Hardware identifies equipment used for training. Evaluation includes published model predictions used for scoring. A dependency identifies a declared package. A usage example identifies a documented way to run a tool. Neither establishes that the lab trained a model with it. Model cards establish declared ancestry. They do not independently establish a training method. Each entry describes a specific use documented in a model card, repository or paper. Links point to the reviewed revision and lines or page. A release under a lab’s account can include work credited to another team.</p>
          <p>Shared topics, citations alone and comparisons that only quote published scores are excluded. Reuse does not imply a partnership. Missing entries mean we haven’t documented a connection here.</p>
          <a href="/data/reuse-coverage.json">Scan coverage (JSON)</a> · <a href="/data/relationships.json">Download evidence records (JSON)</a></details>
        </div>
        <div class="toolbar" hidden id="connection-tools"><div class="wrap">
          <form class="tb-main" role="search" id="connection-search">
            <div class="search"><input type="search" name="q" placeholder="Search labs or work" aria-label="Search labs or work"></div>
            <select class="sel" name="lab" aria-label="Lab"><option value="">All labs</option>{labs}</select>
            <select class="sel" name="direction" aria-label="Direction for selected lab" disabled>
              <option value="">Both directions</option><option value="to">Builds on</option><option value="from">Used by</option>
            </select>
            <select class="sel" name="kind" aria-label="Type of reuse"><option value="">All uses</option>{kinds}</select>
            <select class="sel" name="source" aria-label="Evidence source"><option value="">All sources</option><option>Hugging Face</option><option>GitHub</option><option>Paper</option></select>
            <a href="/connections/">Clear filters</a>
          </form>
        </div></div>
        <div class="wrap reuse network-wrap">
        <section id="network" hidden aria-label="Interactive graph of documented reuse">
          <div class="graph-bar">
            <span class="graph-stats"></span>
            <label class="graph-switch"><input type="checkbox" name="support" form="connection-search" checked> Include dependencies &amp; examples</label>
            <button type="button" class="graph-expand" aria-pressed="false">Expand ⤢</button>
            <button type="button" class="graph-all" hidden>All labs</button>
            <button type="button" data-zoom="out" aria-label="Zoom out">−</button>
            <button type="button" data-zoom="in" aria-label="Zoom in">+</button>
            <button type="button" data-zoom="fit">Fit</button>
            <a href="#matches">List ↓</a>
          </div>
          <div class="graph-canvas">
          <div class="graph-tooltip" hidden></div>
          <svg role="img" aria-label="Lab network. Use the filters above or the equivalent list below.">
            <defs></defs>
          </svg>
          <div class="graph-key"><span>Models &amp; data</span><span>Tools &amp; evaluation</span><span>Dependencies &amp; examples</span></div>
          </div>
          <div class="graph-proof" aria-live="polite"></div>
        </section></div><div class="wrap reuse"><p id="matches" role="status">{len(self.rows)} documented connections</p>
        {''.join(sections)}</div></main>"""
