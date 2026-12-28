import unittest
from datetime import datetime
from email.utils import format_datetime
from unittest.mock import patch

import station as st


class ForecastAge(unittest.TestCase):
    def collect(self, stamp, now, category, title='Cloud Cover but Mostly Dry', publisher='Manx News'):
        url = st.FEEDS[publisher]
        host = 'https://' + st.urlsplit(url).netloc
        def item(slug, headline, when, tags):
            return (f'<item><title>{headline}</title><link>{host}/{slug}/</link>'
                    f'<pubDate>{format_datetime(when)}</pubDate>{tags}</item>')
        rss = ('<rss><channel>' + item('weather', title, stamp, category)
               + item('clubs', 'Local clubs open their doors for the weekend', now, '')
               + '</channel></rss>').encode()
        with patch.dict(st.FEEDS, {publisher: url}, clear=True), patch.object(st, 'read_feed', return_value=rss):
            entries, feeds = st.news(now.timestamp())
        self.assertEqual(feeds, [publisher])
        self.assertIn(host + '/clubs/', [r['url'] for r in entries])
        return any(r['url'] == host + '/weather/' for r in entries)

    def test_category_without_forecast_keyword(self):
        sunday = datetime.fromisoformat('2026-12-27T06:01:00+00:00')
        for tags in ('<category>Manx Weather</category>',
                     '<category>News</category><category> ISLE of  Man Weather </category>'):
            with self.subTest(tags=tags):
                self.assertTrue(self.collect(sunday, sunday.replace(hour=9), tags))
                self.assertFalse(self.collect(sunday, sunday.replace(hour=9, second=1), tags))
                self.assertFalse(self.collect(sunday, datetime.fromisoformat('2026-12-28T00:12:00+00:00'), tags))

    def test_day_change_inside_three_hours(self):
        late = datetime.fromisoformat('2026-12-27T23:55:00+00:00')
        after = datetime.fromisoformat('2026-12-28T00:05:00+00:00')
        self.assertFalse(self.collect(late, after, '<category>Manx Weather</category>'))
        self.assertFalse(self.collect(late, after, '', title='Weather warning for coastal roads'))
        self.assertTrue(self.collect(late, after, '<category>Manx Weather Society</category>'))
        self.assertTrue(self.collect(late, after, '<category>Manx Weather</category>', publisher='Manx Radio'))

    def test_old_tagged_weather_same_day(self):
        morning = datetime.fromisoformat('2026-12-27T06:01:00+00:00')
        midday = morning.replace(hour=12)
        for headline in ('Heavy Rain to Give Way to Bright Afternoon', 'Cloud Cover but Mostly Dry'):
            with self.subTest(headline=headline):
                self.assertFalse(self.collect(morning, midday, '<category>Manx Weather</category>', title=headline))
                self.assertTrue(self.collect(morning, midday, '<category>News</category>', title=headline))
