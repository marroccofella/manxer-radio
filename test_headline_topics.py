import unittest
import station as s


class HeadlineTopics(unittest.TestCase):
    def test_fundraising_after_sport(self):
        titles = ['Boxing Day football scores',
                  'Young Farmers Christmas Tractor Run Raises Nearly £25,000 for Local Charities']
        items = [dict(title=title, publisher='Manx News', category=s.category(title),
                      date=day, url='https://example.com/' + day)
                 for title, day in zip(titles, ['2026-12-26', '2026-12-25'])]
        segment, = s.headline_segments(items, '2026-12-26')
        self.assertEqual(segment['category'], 'community')
        self.assertEqual(segment['script'][-1][1], 'On 25 December. ' + titles[1] + '.')
        self.assertEqual(segment['lastHeadline'], titles[1])
        self.assertEqual(segment['storyUrls'], [i['url'] for i in items])

    def test_actor_as_word(self):
        for title in ['Actor returns', 'Manx actors return', 'An actor’s role']:
            self.assertEqual(s.category(title), 'entertainment')
        self.assertNotEqual(s.category('Contractor selected'), 'entertainment')
        self.assertEqual(s.category('Farmers prepare tractors'), 'environment')
        self.assertEqual(s.category('Young Farmers tractor run road closures'), 'travel')
        self.assertEqual(s.category('Young Farmers Christmas Tractor Run', source='Manx Radio Sport'), 'sport')

    def test_club_spelling_and_summary(self):
        for title in ["Young Farmer's Christmas Tractor Run", "Young Farmer’s Christmas Tractor Run",
                      "Young Farmers’ Christmas Tractor Run", "Young Farmers' Christmas Tractor Run"]:
            self.assertEqual(s.category(title), 'community')
        self.assertEqual(s.category('Tractor run', summary='Local farmers take part'), 'environment')

    def test_hospitality_is_not_a_health_match(self):
        title = 'Restaurant Owner Demands Govt Action on Hospitality'
        self.assertEqual(s.category(title), 'business')
        self.assertNotIn('health', s.topics(title))
        self.assertNotIn('health', s.topics('Island hospitalities praised'))
        for word in ('hospital', 'hospitals', 'hospitalisation', 'hospitalized'):
            self.assertEqual(s.category(word), 'health')
            self.assertIn('health', s.topics(word))
        self.assertIn('health', s.topics('Hospitality team at the hospital'))

    def test_sport_result_discussion_skips_previews(self):
        def debate(title):
            return s.debate_topic(dict(source='https://example.com/sport', kind='headlines',
                                       title='Earlier football team wins', lastHeadline=title))
        for title in ('FA Cup fires into life this weekend', 'League fixtures announced',
                      'Could the football squad repeat last year’s wins?', 'Cup preview after league wins',
                      'Can the football squad beat them again?', 'Rovers won’t defend league title',
                      "Rovers won't defend league title", 'Football team has not won since 2019',
                      'League trophy already won?', 'Football club has never won this cup'):
            self.assertIsNone(debate(title))
        self.assertIsNone(debate('Coastal footpath reopens'))
        for title in ('Rovers chase more cup wins this weekend', 'Peel wins home draw in FA Cup',
                      'Football squad retained for cup final', 'Spirits lifted before the cup',
                      'Football squad wins the cup'):
            self.assertIsNone(debate(title))
        self.assertIsNone(debate('New census starts'))
        self.assertIsNone(debate('Almost £15,000 spent on Census doorstep visits, with no evidence of results'))
        from unittest.mock import patch
        item = dict(title='Football squad wins the cup', source='https://example.com/report',
                    briefingHash='a'*64, copyDigest='b'*64)
        key = (item['title'], item['source'], item['copyDigest'])
        with patch.dict(s.BRIEF_DISCUSSIONS, {key: 'sport'}, clear=True):
            self.assertEqual(s.debate_topic(item), 'sport')
            self.assertIsNone(s.debate_topic(dict(item, copyDigest='c'*64)))
        self.assertIsNone(debate('Football squad wins despite injury'))


class CensusStatus(unittest.TestCase):
    def test_headline_does_not_imply_unanswered_question(self):
        from unittest.mock import patch
        last='Census doorstep visit costs published'
        source='https://example.org/answer'
        block=dict(kind='headlines', title='Two headlines', lastHeadline=last,
                   source=source, citations=[dict(label=last, url=source)])
        self.assertIsNone(s.debate_topic(block))
        with patch.object(s,'render',side_effect=AssertionError('unexpected voice request')):
            s.add_discussions([block],{},500)
        self.assertNotIn('discussion',block)
        self.assertEqual(block['lastHeadline'],last)

    def test_only_an_exact_desk_match_can_select_a_census_exchange(self):
        from unittest.mock import patch
        item=dict(title='Census question',source='https://example.org/question',
                  briefingHash='1'*64,copyDigest='2'*64)
        key=(item['title'],item['source'],item['copyDigest'])
        with patch.dict(s.BRIEF_DISCUSSIONS,{key:'census'}):
            self.assertEqual(s.debate_topic(item),'census')
            self.assertIsNone(s.debate_topic(dict(item,copyDigest='3'*64)))
            self.assertIsNone(s.debate_topic(dict(item,source='https://example.org/other')))

    def test_held_first_topic_does_not_fall_through_to_unrelated_commentary(self):
        def topic(title):
            return s.debate_topic(dict(title=title,source='https://example.org/report'))
        self.assertIsNone(topic('Census counts Manx language speakers'))
        self.assertEqual(topic('Manx language speakers'),'language')
        self.assertIsNone(topic('Football museum opens'))
        self.assertEqual(topic('Museum opens'),'culture')
