import unittest
from unittest.mock import patch

import station as st


class VacancyClockTests(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.data = dict(day='2026-12-28', news={'url':'https://example.org/market'},
                         jobs=[dict(url=f'https://example.org/{i}', title=f'Officer {i}',
                                    employer=f'Employer {i}', deadline='2027-01-19',
                                    pay='£35,000 a year') for i in range(12)])

    def read(self, offset, delay=0):
        instant = 1798416000 + offset
        with patch.object(st.time, 'time', return_value=instant+delay):
            sheet, _ = st.select(self.data, [], self.state, instant)
        return [j['url'] for j in sheet['jobs']], bool(sheet['news'])

    def test_fifty_minute_refresh_and_retries(self):
        first, news = self.read(37)
        self.assertTrue(news)
        self.assertEqual(self.read(3036), (first, True))
        second, news = self.read(37+st.VACANCY_REFRESH_SECONDS)
        self.assertEqual(len(second), 4)
        self.assertTrue(set(first).isdisjoint(second))
        self.assertFalse(news)
        self.assertEqual(self.read(3080), (second, False))
        third, news = self.read(6600)
        self.assertTrue(set(first+second).isdisjoint(third))
        self.assertFalse(news)

    def test_legacy_cache_and_real_build_times(self):
        first, _ = self.read(7237)
        self.state['vacancies'].pop('selectedAt', None)
        self.state['vacancies'].pop('includesNews', None)
        self.assertEqual(self.read(8437), (first, True))
        second, news = self.read(10777)
        self.assertTrue(set(first).isdisjoint(second))
        self.assertFalse(news)

    def test_variable_fetch_latency(self):
        first, _ = self.read(37, delay=300)
        second, _ = self.read(3037, delay=100)
        self.assertTrue(set(first).isdisjoint(second))

    def test_hour_change_under_fifty_minutes(self):
        first, _ = self.read(3580)
        second, news = self.read(3601)
        self.assertTrue(set(first).isdisjoint(second))
        self.assertFalse(news)

    def test_changed_report_same_hour(self):
        first, _ = self.read(37)
        self.data['news']['url'] = 'https://example.org/new'
        second, news = self.read(3037)
        self.assertTrue(set(first).isdisjoint(second))
        self.assertTrue(news)
