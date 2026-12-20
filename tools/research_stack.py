"""One reviewed evidence index for the technology directory and lab profiles."""
from collections import defaultdict
import csv
from html import escape as esc
import json
import re
from relationships import DATA, citation, validate

EXTRA = DATA.with_name('stack-evidence.json')
ALIASES = {
    'LM Evaluation Harness': ['Language Model Evaluation Harness'],
    'Diffusers and Transformers': ['Diffusers', 'Transformers'],
    'NeMo ASR': ['NeMo'],
}
CATEGORIES = ('Training', 'Data preparation', 'Datasets', 'Model development',
              'Post-training', 'Inference', 'Evaluation', 'Experiment tracking', 'Infrastructure')
MARKS = json.loads(DATA.with_name('stack-icons.json').read_text())
BASES = {'Implementation', 'Release artifact', 'Dataset use', 'Evaluation',
         'Project documentation', 'Tokenization', 'Training report'}


def slug(name):
    return re.sub('[^a-z0-9]+', '-', name.lower()).strip('-')


def extra_rows(names):
    rows = json.loads(EXTRA.read_text())
    # Independent projects need no invented creator lab. Reuse source validation.
    seen = set()
    for r in rows:
        key = (r['downstream'], r['work'], r['source'], r['locator'])
        if key in seen or r['kind'] == 'Model':
            raise ValueError(f'Invalid or repeated Stack evidence: {key}')
        if 'basis' in r and (r['basis'] not in BASES or r['kind'] in {'Usage example', 'Dependency'}):
            raise ValueError(f'Invalid Stack evidence label: {key}')
        seen.add(key)
        validate([dict(r, upstream='@project')], set(names) | {'@project'})
    return rows


def symbol(name):
    if name in MARKS:
        path = esc(MARKS[name]['path'])
        return (f'<span class="logo sm stack-symbol" aria-hidden="true">'
                f'<img src="/assets/{path}" alt="" width="36" height="36" loading="lazy"></span>')
    hue = sum(map(ord, name)) % 360
    return (f'<span class="logo sm stack-initials" style="--tone:{hue}" aria-hidden="true">'
            f'{esc(name[:2])}</span>')


class Stack:
    def __init__(self, graph, logo):
        self.graph, self.logo = graph, logo
        self.catalog = {}
        self.index = defaultdict(lambda: defaultdict(list))
        self.profiles = defaultdict(list)
        with DATA.with_name('stack.tsv').open() as f:
            for item in csv.DictReader(f, delimiter='\t'):
                name = item['name']
                if (not item['project'].startswith('https://') or item['category'] not in CATEGORIES
                        or slug(name) in {slug(n) for n in self.catalog}):
                    raise ValueError(f'Invalid Stack entry: {name}')
                self.catalog[name] = item
        extra = extra_rows(graph.names)
        for r in graph.rows + extra:
            if r['kind'] == 'Model':
                continue
            for name in ALIASES.get(r['work'], [r['work']]):
                if name in self.catalog:
                    self.index[name][r['downstream']].append(r)
                elif r in extra:
                    raise ValueError(f'Unknown technology: {name}')
        for name in self.catalog:
            if not self.index[name]:
                raise ValueError(f'No evidence for {name}')
            for lab in self.index[name]:
                self.profiles[lab].append(name)

    def proof(self, name, lab):
        return ''.join(f"""<div class="reuse-line" data-kind="{esc(r['kind'])}">
            <small>{esc(r.get('basis', r['kind']))}</small><p>{esc(r['claim'])} {citation(r)}</p></div>"""
            for r in self.index[name][lab])

    def profile(self, lab):
        if lab not in self.profiles:
            return ''
        cards = []
        for name in sorted(self.profiles[lab], key=lambda n: (CATEGORIES.index(self.catalog[n]["category"]), n.casefold())):
            cat = self.catalog[name]['category']
            kinds = {r['kind'] for r in self.index[name][lab]}
            label = cat
            if kinds <= {'Usage example', 'Dependency'}:
                label += ' · ' + ('Dependency only' if kinds == {'Dependency'} else 'Example only' if kinds == {'Usage example'} else 'Examples and dependencies')
            cards.append(f"""<details class="peer" id="tech-{slug(name)}">
              <summary class="nb">{symbol(name)}<span><b>{esc(name)}</b><small>{esc(label)}</small></span></summary>
              <div class="peer-body">{self.proof(name, lab)}
                <a href="/stack/#{slug(name)}">Explore {esc(name)} →</a></div></details>""")
        return f"""<section class="wrap nearby peer-section" id="stack">
          <div class="peer-heading"><h2>Research stack</h2><a href="/stack/">Open Research Stack →</a></div>
          <div class="nb-grid">{''.join(cards)}</div></section>"""

    def technology(self, name):
        item = self.catalog[name]
        labs = sorted(self.index[name], key=lambda k:self.graph.names[k].casefold())
        entries, marks = [], []
        for lid in labs:
            lab = self.graph.labs[lid]
            logo = self.logo(lab, 'logo sm')
            marks.append(logo)
            entries.append(f"""<article data-lab="{lid}">
              <a class="stack-lab" href="/labs/{lid}/#stack">{logo}{esc(lab['name'])}</a>
              <div>{self.proof(name, lid)}</div></article>""")
        count = f"{len(labs)} lab" + ('s' if len(labs) != 1 else '')
        return f"""<details class="tech" id="{slug(name)}" data-category="{esc(item['category'])}">
          <summary>{symbol(name)}<span><b>{esc(name)}</b>
          <span class="tech-desc">{esc(item['description'])}</span></span>
          <span class="stack-marks" aria-hidden="true">{''.join(marks[:4])}</span>
          <span class="stack-count">{count}</span></summary>
          <div class="stack-records"><a class="stack-project" href="{esc(item['project'])}" target="_blank" rel="noopener">{esc(name)} · Project ↗</a>
          {''.join(entries)}</div></details>"""

    def directory(self):
        sections = []
        for cat in CATEGORIES:
            names = [n for n, item in self.catalog.items() if item['category'] == cat]
            names.sort(key=lambda n: (-len(self.index[n]), n.casefold()))
            sections.append(f"""<section class="stack-category"><h2>{esc(cat)}</h2>
                {''.join(self.technology(n) for n in names)}</section>""")
        options = ''.join(f'<option>{esc(cat)}</option>' for cat in CATEGORIES)
        return f"""<main id="main" class="stack-page">
          <section class="intro network-intro"><p class="eyebrow">Open Labs Atlas · Stack</p>
          <h1>Open Research Stack</h1>
          <p class="lede">Explore the tools and datasets behind open models. Select a technology to see the labs, projects and sources.</p></section>
          <div class="wrap"><form class="tb-main" id="stack-tools" hidden>
          <label class="search"><input type="search" aria-label="Search technologies and labs" placeholder="Search technologies or labs" name="q"></label>
          <select class="sel" name="category" aria-label="Category"><option value="">All categories</option>{options}</select>
          <label><input type="checkbox" name="direct"> Hide dependencies and examples</label>
          <button type="reset">Reset</button></form>
          <div class="stack-meta"><span role="status">{len(self.catalog)} technologies · {len(self.profiles)} labs</span>
          <details><summary>How to read the evidence</summary>
          <p>Counts include labs with a cited project, paper, package dependency or example. A dependency lists a package. An example shows a possible setup. Neither proves training use. Each claim is limited to the work described in its source. Icons identify projects or their organizations. Implementation links show calls in project code. Release artifacts document the published model files. Neither establishes which software ran during training. An import alone shows a reference. Coverage is selective.</p></details></div>
          {''.join(sections)}</div></main>"""
