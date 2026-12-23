import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import station as s


def post(**changes):
    return dict(dict(person='Ann Example', role='Chair', body='Example Board', status='current',
                     sources=[dict(label='Tynwald · Example', url='https://tynwald.org.im/example')]), **changes)


class IslandFactsTest(unittest.TestCase):
    def read(self, document, day='2026-12-23'):
        with tempfile.TemporaryDirectory() as folder, patch('builtins.print') as log:
            Path(folder, 'island-facts.json').write_text(document if isinstance(document, str) else json.dumps(document))
            return s.island_facts(day, Path(folder)), log.call_count

    def test_current_posts_pass_and_ended_or_future_posts_do_not(self):
        rows = [post(), post(person='Ended', until='2026-12-23'), post(person='Later', since='2027-01-01'),
                post(person='This year', until='2026'), post(person='Last year', until='2025'), post(person='This month', until='2026-12'), post(person='Next month', until='2027-01')]
        facts, warnings = self.read(dict(reviewed='2026-12-23', source='Atlas', posts=rows))
        self.assertEqual([p['person'] for p in facts['posts']], ['Ann Example', 'This year', 'Next month'])
        self.assertEqual(warnings, 0)

    def test_an_old_review_or_a_broken_file_is_withheld_with_a_warning_and_never_raises(self):
        good = dict(reviewed='2026-12-23', source='Atlas', posts=[post()])
        for document in (dict(good, reviewed='2026-08-01'), dict(good, reviewed='2027-01-01'), '{', '[]',
                         dict(good, posts=[post(sources=[])]), dict(good, posts=[post(status='former')]),
                         dict(good, posts=[post(sources=[dict(label='x', url='http://example.org')])]),
                         dict(good, posts=[post(person=' ')])):
            self.assertEqual(self.read(document), (None, 1), document)

    def test_withheld_facts_also_withdraw_the_last_published_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            published = Path(folder, 'facts.json')
            with patch.object(s, 'RADIO', Path(folder)):
                with patch.object(s, 'island_facts', return_value=dict(posts=[post()])):
                    s.publish_facts('2026-12-23')
                self.assertTrue(published.exists())
                with patch.object(s, 'island_facts', return_value=None):
                    s.publish_facts('2026-12-23')
                self.assertFalse(published.exists())

    def test_a_missing_file_is_withheld(self):
        with patch('builtins.print'):
            self.assertIsNone(s.island_facts('2026-12-23', Path('no-such-folder')))

    def test_the_committed_export_is_usable(self):
        reviewed = json.loads(Path('radio-desk/island-facts.json').read_text('utf8'))['reviewed']
        facts = s.island_facts(reviewed)
        self.assertGreater(len(facts['posts']), 20)


if __name__ == '__main__':
    unittest.main()
