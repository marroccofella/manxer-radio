import unittest

import station as st


class DecemberCoverage(unittest.TestCase):
    def test_residency_claim_indexed_only(self):
        url='https://www.iomtoday.co.im/news/three-isle-of-man-residents-named-in-kings-new-year-honours-1792522'
        for variant in (url, url+'/', url+'?tracking=1'):
            rows=[dict(url=variant,title='Three Isle of Man residents named in honours')]
            self.assertEqual(st.feed_lists(rows,set(),lambda row:False),(rows,[]))

    def test_one_spoken_lead_per_pair_in_either_order(self):
        pairs=[
            ('https://www.iomtoday.co.im/news/met-office-issue-16-hour-weather-alert-as-icy-conditions-set-to-arrive-1840422',
             'https://www.manxradio.com/news/isle-of-man-news/yellow-warning-for-ice-and-wintry-showers/'),
            ('https://www.manxradio.com/news/isle-of-man-news/washing-machine-and-dishwasher-abandoned-in-colden-plantation/',
             'https://www.iomtoday.co.im/news/washer-dryer-and-dishwasher-dumped-at-isle-of-man-beauty-spot-1840973'),
            ('https://www.gov.im/news/2026/dec/30/lieutenant-governors-commendation',
             'https://www.iomtoday.co.im/news/woman-honoured-for-more-than-40-years-of-fair-trade-work-on-the-isle-of-man-1793779'),
        ]
        for secondary,preferred in pairs:
            a=dict(url=secondary+'?from=feed',title='Secondary account')
            b=dict(url=preferred,title='Primary account')
            for rows in ([a,b],[b,a],[a],[b]):
                with self.subTest(rows=rows):
                    indexed,spoken=st.feed_lists(rows,set(),lambda row:False)
                    self.assertEqual(indexed,rows)
                    self.assertEqual(spoken,[b] if b in rows else [a])
            self.assertEqual(st.feed_lists([a,b],set(),lambda row:row==b),([a,b],[a]))
