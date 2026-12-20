import json
import unittest
from research_stack import Stack, slug, MARKS
from unittest.mock import patch
from reuse_candidates import metadata, confirm, fingerprint
from check_relationships import check
from relationships import DATA, Relationships, citation, validate


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        labs = json.loads((DATA.parent / 'labs.json').read_text())['labs']
        cls.graph = Relationships(labs)

    def test_invalid_claims_fail_closed(self):
        row = self.graph.rows[0]
        for patch in [{'upstream': row['downstream']}, {'downstream':'missing'},
                      {'source':'https://github.com/random/repo'}, {'locator':'L12-L4'},
                      {'sha256':''}, {'claim':' '}, {'source':'javascript:void(0)'}]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate([{**row, **patch}], self.graph.names)
        with self.assertRaises(ValueError):
            validate([row, row], self.graph.names)

    def test_every_claim_is_cited_on_both_profiles_and_in_index(self):
        directory = self.graph.directory()
        self.assertEqual(directory.count('class="evidence"'), len(self.graph.rows))
        for row in self.graph.rows:
            src, dst = row['upstream'], row['downstream']
            for page in [directory, self.graph.profile(src), self.graph.profile(dst)]:
                self.assertIn(citation(row), page)
            self.assertIn(self.graph.lab(dst), self.graph.profile(src))
            self.assertIn(self.graph.lab(src), self.graph.profile(dst))
        self.assertFalse(self.graph.profile('unlisted'))

    def test_model_requires_exact_upstream_and_pinned_declaration(self):
        item = ['hf', 'deepseek', 'unsloth', 'base_model', 'deepseek-ai/R1', 'unsloth/R1', 'a'*40]
        api = b'{"id":"deepseek-ai/R1","sha":"abc"}'
        with patch('reuse_candidates.get', side_effect=[api,b'---\nbase_model: deepseek-ai/R1-extra\n---']):
            self.assertIsNone(confirm(item))
        with patch('reuse_candidates.get', side_effect=[api,b'---\nbase_model:\n- deepseek-ai/R1\n---']):
            self.assertEqual(confirm(item)['locator'],'L2-L3')
        with patch('reuse_candidates.get', return_value=b'{"id":"other/R1","sha":"abc"}'):
            self.assertIsNone(confirm(item))

    def test_namespace_and_self_links(self):
        model = dict(id='unsloth/model',sha='a'*40,cardData={'base_model':'unsloth/other'})
        self.assertFalse(list(metadata([model],'unsloth')))
        self.assertFalse(list(metadata([model],'deepseek')))
        model['cardData']['base_model']='deepseek-ai/lookalike'
        self.assertEqual(len(list(metadata([model],'unsloth'))),1)

    def test_source_drift(self):
        row = dict(source='mock',locator='L2',sha256=fingerprint('before'))
        with patch('check_relationships.fetch',return_value=['','after']):
            with self.assertRaises(ValueError):
                check(row)

    def test_lab_coverage(self):
        page = self.graph.directory()
        self.assertEqual(page.count('data-logo="'),len(self.graph.names))
        self.assertIn('id="network"',page)

    def test_dependency_has_separate_evidence_class(self):
        row = next(r for r in self.graph.rows if r['kind']=='Dependency')
        with self.assertRaises(ValueError):
            validate([{**row, 'kind':'Code'}], self.graph.names)
        with self.assertRaises(ValueError):
            validate([{**row, 'source':row['source'].rsplit('/',1)[0]+'/README.md'}], self.graph.names)
        self.assertIn('name="support"', self.graph.directory())

    def test_python_locations_stay_inside_repo(self):
        row = next(r for r in self.graph.rows if r['source'].endswith('.py') and r['kind']=='Code')
        unsafe=row['source'].rsplit('/',1)[0]+'/../file.py'
        with self.assertRaises(ValueError):
            validate([{**row,'source':unsafe}],self.graph.names)

    def test_nested_evidence_is_limited_to_github(self):
        row = dict(self.graph.rows[0], kind='Evaluation')
        for host, path in [('github.com', 'docs/evaluation.md'), ('github.com', 'pretrain/README.md'),
                           ('huggingface.co', 'docs/evaluation.md'), ('huggingface.co', 'v0/README.md'),
                           ('github.com', '../README.md')]:
            row['source'] = f'https://{host}/team/model/blob/' + 'a'*40 + '/' + path
            with self.subTest(source=row['source']):
                if host == 'github.com' and '..' not in path:
                    validate([row], self.graph.names)
                else:
                    with self.assertRaises(ValueError):
                        validate([row], self.graph.names)

    def test_stack_evidence_on_both_surfaces(self):
        stack = Stack(self.graph, lambda lab, cls: '')
        page = stack.directory()
        for name, labs in stack.index.items():
            self.assertTrue(labs)
            self.assertIn(f'id="{slug(name)}"', page)
            for lab, records in labs.items():
                profile = stack.profile(lab)
                self.assertIn(f'/stack/#{slug(name)}', profile)
                for record in records:
                    self.assertEqual(lab, record['downstream'])
                    self.assertIn(citation(record), profile)
                    self.assertIn(citation(record), page)

    def test_stack_supporting_evidence_is_visible_before_expansion(self):
        stack = Stack(self.graph, lambda lab, cls: '')
        self.assertIn('Example only</small>', stack.profile('bioptimus'))
        self.assertIn('Dependency only</small>', stack.profile('flowers'))
        self.assertIn('Implementation</small>', stack.profile('sprakbanken-text'))
        self.assertNotIn('Dependency only</small>', stack.profile('sprakbanken-text'))
        self.assertIn('href="/stack/#mlx"', stack.profile('naiss'))
        self.assertNotIn('href="/stack/#mlx"', stack.profile('renaissance-labs'))

    def test_model_release_paths(self):
        row = dict(self.graph.rows[0], kind='Code')
        base = 'https://huggingface.co/lab/release/blob/' + 'a'*40 + '/'
        for path in ('modeling_test.py', 'modules.json', 'config_sentence_transformers.json'):
            validate([dict(row, source=base+path)], self.graph.names)
            with self.assertRaises(ValueError):
                validate([dict(row, kind='Dependency', source=base+path)], self.graph.names)
        for path in ('../modules.json', 'train.py', 'other.json', 'models/modeling_test.py'):
            with self.assertRaises(ValueError):
                validate([dict(row, source=base+path)], self.graph.names)

    def test_stack_icons_are_local(self):
        stack = Stack(self.graph, lambda lab, cls: '')
        for name, icon in MARKS.items():
            self.assertIn(name, stack.catalog)
            self.assertRegex(icon['path'], r'^(logos|stack)/[\w-]+\.(svg|png|ico|webp|jpg)$')
            self.assertTrue((DATA.parents[1] / 'assets' / icon['path']).is_file())
            self.assertTrue(icon['source'])

    def test_stack_does_not_infer_adoption(self):
        stack = Stack(self.graph, lambda lab, cls: '')
        self.assertNotIn('letta', stack.index['vLLM'])
        self.assertFalse(stack.profile('unlisted'))
        self.assertIn('marin', stack.index['Language Model Evaluation Harness'])
        self.assertIn('mila-quebec-ai-institute', stack.index['Diffusers'])

    def test_directions(self):
        self.assertIn('Builds on', self.graph.profile('naiss'))
        self.assertIn('Used by', self.graph.profile('openeurollm'))


if __name__ == '__main__':
    unittest.main()
