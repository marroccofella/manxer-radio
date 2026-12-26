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
