import unittest

import station as st


class GovernmentNewsCoverage(unittest.TestCase):
    def test_both_spellings_stay_out_of_speech(self):
        url='https://www.gov.im/news/2026/dec/30/lieutenant-governors-commendation'
        for desk,feed in [(url+'/',url),(url,url+'/')]:
            with self.subTest(desk=desk):
                item={'source':'https://example.org/report','citations':[{'url':desk}]}
                _,covered=st.merge_briefing([item],[])
                self.assertIn(feed,covered)
                self.assertIn(desk,covered)
                self.assertEqual(item['citations'][0]['url'],desk)
                rows=[{'url':feed,'title':'Lieutenant Governor’s Commendation'}]
                indexed,spoken=st.feed_lists(rows,set(),lambda row:row['url'] in covered)
                self.assertEqual(indexed,rows)
                self.assertEqual(spoken,[])

    def test_no_alias_for_other_resources(self):
        base='https://www.gov.im/news/2026/dec/30/award'
        for url in [base+'?item=1',base+'#part',base+'/other','https://example.org/news/2026/dec/30/award','https://www.gov.im/services/form']:
            _,covered=st.merge_briefing([{'source':url}],[])
            self.assertEqual(covered,{url})
        _,covered=st.merge_briefing([{'source':base}],[])
        self.assertNotIn(base+'s',covered)
