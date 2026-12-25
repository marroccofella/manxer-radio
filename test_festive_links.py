import unittest
from unittest.mock import patch

import station as st


class FestiveLinks(unittest.TestCase):
    def intro(self, title, headline):
        song = dict(theme='christmas', artist='Artist', song=title,
                    cueKind='story', cueHeadline=headline)
        with patch.object(st, 'render', side_effect=lambda meta, script: (meta['lines'],script)):
            lines, script = st.record_intro(song, dict(title=headline), 16)
        self.assertEqual(script[0][1], lines[0])
        self.assertIn(title, lines[1])
        self.assertIn('Artist', lines[1])
        self.assertEqual([x[0] for x in script], ['Ellie', 'Kit'])
        return lines[0]

    def test_main_and_reserve_do_not_repeat_the_same_lead(self):
        titles = [s['song'] for key, _, _, songs in st.MUSIC if key=='christmas' for s in songs]
        leads = []
        for title in titles:
            for headline in ('A Mild Christmas Day Could Break Records',
                             'Lieutenant Governor delivers final festive message'):
                leads.append(self.intro(title, headline))
        self.assertGreaterEqual(len(titles), 4)
        self.assertEqual(len(set(leads)), len(leads))
        self.assertNotIn('tinsel', ' '.join(leads))
        self.assertNotIn('broke the record', ' '.join(leads))

    def test_exact_weather_headline_selects_conditional_link(self):
        mild = 'A Mild Christmas Day Could Break Records'
        for title, (ordinary, forecast) in st.CHRISTMAS_LINKS.items():
            self.assertTrue(forecast.startswith(('If ', 'Suppose ', 'Could ', 'What if ')))
            self.assertEqual(self.intro(title, mild), forecast)
            self.assertEqual(self.intro(title, ' '+mild+' '), forecast)
            self.assertEqual(self.intro(title, mild+' elsewhere'), ordinary)
            self.assertEqual(self.intro(title, None), ordinary)
        self.assertEqual(self.intro('Unknown record', mild), st.THEME_LINES['christmas'])

    def test_job_and_special_links_take_priority(self):
        song = dict(artist='Artist', theme='christmas', song='Wonderful Christmastime', cueKind='story')
        with patch.object(st, 'render', side_effect=lambda meta, script: script[0][1]), patch.dict(
                st.SPECIAL_LINES, {('test', 'christmas'): 'Special', ('test', 'sea'): 'Sea special',
                                   ('blank', 'christmas'): ''}):
            self.assertEqual(st.record_intro(song, dict(finalEvent='test'), 15), 'Special')
            self.assertEqual(st.record_intro(song, dict(finalEvent='blank'), 15),
                             st.CHRISTMAS_LINKS[song['song']][0])
            self.assertEqual(st.record_intro(dict(song, cueKind='feature'), {}, 15),
                             st.THEME_LINES['christmas'])
            sea = dict(song, theme='sea')
            self.assertEqual(st.record_intro(sea, {}, 15), st.THEME_LINES['sea'])
            self.assertEqual(st.record_intro(sea, dict(finalEvent='test', bulletinHash='digest'), 15),
                             st.JOB_LINES['sea'])
