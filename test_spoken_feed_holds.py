import unittest
import station as s


class SpokenFeedHolds(unittest.TestCase):
    def test_single_announcement_stays_indexed_only(self):
        urls = ['https://www.manx.news/strand-street-chocolatier-closes-doors-for-good/', 'https://www.iomtoday.co.im/news/douglas-city-centre-shop-announces-permanent-closure-1337599']
        def item(url, stamp):
            return dict(url=url, stamp=stamp, date='2026-12-23', title='Edited heading',
                        publisher='Example', detail='Detail')
        articles = [item(urls[0], 4), item(urls[1], 3),
                    item('https://www.manx.news/other/', 2),
                    item('https://www.iomtoday.co.im/news/other-123', 1)]
        for date in ('2026-12-23', '2026-12-24'):
            with self.subTest(date=date):
                articles[0]['date'] = articles[1]['date'] = date
                indexed, pool = s.feed_lists(articles, set(), lambda a: False)
                self.assertEqual(indexed, articles)
                self.assertEqual([a['url'] for a in pool], [a['url'] for a in articles[2:]])
                chosen = s.choose_news(pool, {}, 1)
                remaining = s.choose_news([a for a in pool if a not in chosen], {}, 30)
                self.assertEqual((len(chosen), len(remaining)), (1, 1))
                self.assertTrue(set(urls).isdisjoint(a['url'] for a in chosen + remaining))

        indexed, pool = s.feed_lists(articles, {articles[2]['url']}, lambda a: a == articles[3])
        self.assertEqual(indexed, [articles[0], articles[1], articles[3]])
        self.assertEqual(pool, [])


if __name__ == '__main__':
    unittest.main()
