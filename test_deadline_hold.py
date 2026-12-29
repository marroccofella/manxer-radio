import unittest
import station as s


class DeadlineHoldTest(unittest.TestCase):
    def test_only_superseded_pair_is_held(self):
        base = dict(verified='2026-12-23', title='Health and Safety Compliance Officer',
                    organisation='Infrastructure', status='open', sector='Transport',
                    pay=dict(text='Paid'), applicationUrl='https://example.org/36079')
        def listed(role_id, closing):
            data = dict(roles=[dict(base, id=role_id, deadline=closing)])
            return [r['deadline'] for r in s.pool(data, '2026-12-23')['jobs']]
        from unittest.mock import patch
        deadlines = {
            'ifgl-group-legal-counsel-dec-26': ('2027-01-04', '2027-01-31'),
            'ifgl-head-customer-services-dec-26': ('2027-01-04', '2027-01-31'),
            'jobtrain-36079': ('2027-01-03', '2027-01-10'),
            'jobtrain-36132': ('2027-01-03', '2027-01-10'),
            'standard-bank-regulatory-compliance-744000168554648': ('2027-01-20', '2027-01-27'),
        }
        expected = {key: dates[0] for key, dates in deadlines.items()}
        self.assertEqual(s.SUPERSEDED_DEADLINES, expected)
        with patch('builtins.print') as log:
            for role_id, (old, current) in deadlines.items():
                with self.subTest(role_id=role_id):
                    self.assertEqual(listed(role_id, old), [])
                    self.assertEqual(listed(role_id, current), [current])
            log.reset_mock()
            stale = [dict(base, id=key, deadline=value) for key, value in expected.items()]
            self.assertFalse(s.pool(dict(roles=stale), '2026-12-23')['jobs'])
            log.assert_called_once_with('Superseded vacancy dates held:', len(expected))
        self.assertEqual(listed('standard-bank-other', '2027-01-20'), ['2027-01-20'])
        self.assertEqual(listed('jobtrain-36079', '2027-01-10'), ['2027-01-10'])
        self.assertEqual(listed('jobtrain-36073', '2027-01-03'), ['2027-01-03'])

        self.assertEqual(listed('ifgl-group-legal-counsel-dec-26', '2027-01-04'), [])
        self.assertEqual(listed('ifgl-group-legal-counsel-dec-26', '2027-01-31'), ['2027-01-31'])
        self.assertEqual(listed('ifgl-other', '2027-01-04'), ['2027-01-04'])


class SupplementalCitationsTest(unittest.TestCase):
    def read_brief(self, urls):
        import tempfile
        import json
        import hashlib
        from pathlib import Path
        day = '2026-12-23'
        refs = [url if isinstance(url, dict) else dict(label='Advert', url=url) for url in urls]
        row = dict(headline='Closing dates', summary='Dates.', publisher='Company',
                   url='https://example.org/careers', citations=refs)
        raw = json.dumps([row]).encode()
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / ('briefing-' + day + '.json')).write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            (folder / 'broadcast-releases.json').write_text(json.dumps({day: digest}))
            return s.released_briefing(day, folder)

    def test_only_one_host(self):
        self.assertFalse(self.read_brief(['https://example.org/ad1', 'https://example.org/ad2']))

    def test_mixed_host_links(self):
        urls = ['https://example.org/ad', 'https://example.net/ad']
        row, = self.read_brief(urls)
        self.assertEqual([x['url'] for x in row['citations']], urls)

    def test_malformed_supplement_fails_closed(self):
        self.assertFalse(self.read_brief(['https://example.net/ad', 'http://example.org/ad']))

    def test_unlabelled_citation(self):
        for bad in [{'url': 'http://example.org/ad'}, {'label': ' ', 'url': 'https://example.org/ad'}]:
            self.assertFalse(self.read_brief(['https://example.net/ad', bad]))
