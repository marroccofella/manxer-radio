import unittest
from urllib.parse import urlsplit
import station as s


class SpokenFeedHolds(unittest.TestCase):
    def test_legislative_programme_recap_is_index_only(self):
        recap = dict(url='https://www.iomtoday.co.im/news/isle-of-man-government-plans-17-new-laws-for-2027-1790766',
                     title='Isle of Man Government plans 17 new laws for 2027', date='2026-12-30')
        update = dict(url='https://www.iomtoday.co.im/news/new-bill-tabled-1234567',
                      title='New bill tabled for consideration')
        rows = [recap, update]
        self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [update]))

    def test_accident_stays_in_index_without_a_spoken_closure_or_banter(self):
        title = 'Part of Mountain Road Closed Following Accident'
        article = dict(url='https://www.manx.news/part-of-mountain-road-closed-following-accident/',
                       title=title, date='2026-12-30')
        ordinary = dict(url='https://www.manx.news/road-plans/', title='Changes proposed to bus timetables')
        rows = [article, ordinary]
        self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [ordinary]))
        alert = dict(ordinary, detail='The road is closed after an oil spillage.')
        self.assertEqual(s.feed_lists([alert], set(), lambda _: False), ([alert], []))
        for heading in (title, 'Two accidents on the coast road', 'Mountain Road closed after oil spill'):
            with self.subTest(heading=heading):
                self.assertEqual(s.programme_copy([dict(article, title=heading)]), [])
                for last in (heading, 'Changes proposed to bus timetables'):
                    group = dict(kind='headlines', title=last, lastHeadline=last, source=article['url'],
                                 citations=[dict(label=heading), dict(label=last)])
                    self.assertIsNone(s.debate_topic(group))
                    self.assertIsNone(s.cue_topic(group))

    def test_incident_guard_checks_each_field_without_blocking_ordinary_groups(self):
        ordinary = 'Changes proposed to bus timetables'
        normal = dict(title=ordinary, lastHeadline=ordinary, source='https://www.manx.news/road-plans/',
                      citations=[dict(label='Accidental discovery at Laxey')])
        self.assertFalse(s.accident_hold(normal))
        self.assertEqual(s.debate_topic(normal), 'transport')
        self.assertFalse(s.accident_hold(dict(title=None, citations=None)))
        self.assertFalse(s.accident_hold(dict(title=ordinary, citations=[dict(label=None)])))
        for field in ('title', 'lastHeadline', 'detail'):
            self.assertTrue(s.accident_hold(dict(normal, **{field: 'Industrial accident inquiry'})))
        self.assertTrue(s.accident_hold(dict(normal, citations=[dict(label='Oil-spill clean-up')])))

    def test_spill_language_and_mixed_music_cues(self):
        hotel = dict(title='Hotel', featureTheme='holiday')
        self.assertEqual(s.cue_topic(hotel), 'holiday')
        for title in ('Oil spilled on Mountain Road', 'Oil spilt near quay', 'Oil spilling onto road',
                      'Oil spills', 'Oil-spill response', 'Oil spillages', 'Oil spillage', 'Road accident'):
            with self.subTest(title=title):
                self.assertTrue(s.accident_hold(dict(title=title)))
                self.assertIsNone(s.cue_topic(dict(hotel, citations=[dict(label=title)])))

    def test_context_cannot_sneak_in_an_incident(self):
        from unittest.mock import patch
        row = dict(url='https://www.manx.news/road-plans/', title='Road plans', date='2026-12-30')
        key = row['url'], row['date'], row['title']
        for line, label in [('Oil spillage', 'Road plans'), ('Road plans', 'Road accident')]:
            context = ('test', [line], [(label, row['url'])])
            with patch.dict(s.CONTEXT, {key: context}):
                self.assertEqual(s.feed_lists([row], set(), lambda _: False), ([row], []))

    def test_december_training_squad_recap_and_unconfirmed_motion_are_index_only(self):
        recap = dict(url='https://www.manxradio.com/news/isle-of-man-sport/football-wayne-brown-names-first-iom-womens-training-squad/',
                     title="Football: Wayne Brown names first Isle of Man women's training squad")
        motion = dict(url='https://www.manx.news/mhk-wants-monthly-treasury-updates-on-fuel-prices/',
                      title='MHK Wants Monthly Treasury Updates on Fuel Prices')
        update = dict(url='https://www.manx.news/fuel-prices-decision/', title='Tynwald votes on fuel prices')
        selection = dict(url='https://www.manxradio.com/news/isle-of-man-sport/final-games-team/',
                         title='Final team selected for the Island Games')
        rows = [recap, motion, update, selection]
        self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [update, selection]))

    def test_recaps_of_census_and_road_answers_remain_searchable(self):
        census = dict(url='https://www.manx.news/census-callers-had-significant-impact-on-returns/',
                      title='Census callers had significant impact on returns')
        roads = dict(url='https://www.iomtoday.co.im/news/planned-roadworks-at-12-douglas-locations-delayed-after-coal-tar-found-1833002',
                     title='Planned roadworks at 12 Douglas locations delayed after coal tar found')
        fresh = dict(url='https://www.manx.news/next-census-update/', title='Census update')
        rows = [census, roads, fresh]
        self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [fresh]))

    def test_coal_tar_recap_is_index_only(self):
        recap = dict(url='https://www.manx.news/coal-tar-is-affecting-douglas-road-improvements/',
                     title='Minister Reveals Where Coal Tar is Affecting Road Works', date='2026-12-30')
        update = dict(url='https://www.manx.news/douglas-road-schedule/',
                      title='Douglas road resurfacing timetable published', date='2026-12-30')
        self.assertIn(recap["url"], s.SPOKEN_FEED_HOLDS)
        rows = [recap, update]
        self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [update]))

    def test_expired_st_johns_entry_reminder_is_index_only(self):
        url = 'https://www.iomtoday.co.im/sport/athletics/last-chance-for-new-years-day-fell-race-entries-1789938'
        self.assertIn(url, s.SPOKEN_FEED_HOLDS)
        reminder = dict(url=url, title='Last chance for New Year’s Day fell race entries', date='2026-12-29')
        result = dict(url='https://www.iomtoday.co.im/sport/athletics/new-race-result',
                      title='New Year’s Day fell race results', date='2027-01-01')
        self.assertEqual(s.feed_lists([reminder, result], set(), lambda _: False),
                         ([reminder, result], [result]))

    def test_hockey_challenge_reprint_is_index_only(self):
        url = 'https://www.iomtoday.co.im/sport/hockey/challenge-matches-deliver-festive-feast-of-hockey-1795553'
        self.assertIn(url, s.SPOKEN_FEED_HOLDS)
        recap = dict(url=url, title='Annual challenge matches deliver festive feast of hockey')
        control = dict(url='https://www.iomtoday.co.im/sport/hockey/new-season', title='New season')
        self.assertEqual(s.feed_lists([recap, control], set(), lambda _: False),
                         ([recap, control], [control]))

    def test_association_reports_are_local_links_never_automatic_notices(self):
        from unittest.mock import patch
        name = 'Manx Hockey Association'
        self.assertEqual(s.ISLAND_DESK[name], 'https://mha.org.im/feed/')
        # Synthetic title would normally qualify for a civic announcement.
        xml = b'''<rss><channel>
          <item><title>Club opening hours</title><pubDate>Mon, 28 Dec 2026 13:00:00 GMT</pubDate>
            <link>https://mha.org.im/2026/12/28/club-hours/</link></item>
          <item><title>External report</title><pubDate>Mon, 28 Dec 2026 13:00:00 GMT</pubDate>
            <link>https://other.example/club-hours/</link></item>
          <item><title>Old report</title><pubDate>Tue, 15 Dec 2026 13:00:00 GMT</pubDate>
            <link>https://mha.org.im/archive/</link></item>
        </channel></rss>'''
        now = s.datetime(2026, 12, 29, 19, tzinfo=s.ISLAND).timestamp()
        rows = list(s.island_rows(name, xml, now))
        self.assertEqual(rows, [dict(title='Club opening hours', publisher=name,
                                      url='https://mha.org.im/2026/12/28/club-hours/',
                                      date='2026-12-28', method='Association report')])
        with patch.object(s, 'render') as render:
            self.assertIsNone(s.island_notice(rows, {}, 200, '2026-12-29'))
            render.assert_not_called()
            self.assertEqual(s.island_notice([dict(rows[0], method='Announcement')],
                                             {}, 200, '2026-12-29'), render.return_value)
            render.assert_called_once()

    def test_enduro_result_recap_is_index_only(self):
        url = 'https://www.manx.news/keenan-and-moyer-claim-crown-at-boxing-day-enduro/'
        self.assertIn(url, s.SPOKEN_FEED_HOLDS)
        update = dict(url='https://www.manx.news/enduro-calendar-update/',
                      title='New enduro calendar')
        rows = [update, dict(url=url, title='Keenan and Moyer Claim Crown at Boxing Day Enduro')]
        expected = [dict(item) for item in rows]
        self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (expected, [expected[0]]))

    def test_post_office_tribute_recap_is_index_only(self):
        url = 'https://www.manx.news/stamp-of-approval-for-maxines-45-years/'
        self.assertIn(url, s.SPOKEN_FEED_HOLDS)
        update = dict(url='https://www.manx.news/post-office-confirms-new-appointment/',
                      title='New Post Office announcement')
        for suffix in ('', '?utm_source=rss', '#top', '/?utm_source=rss#top'):
            with self.subTest(suffix=suffix):
                rows = [update, dict(url=url.rstrip('/')+suffix, title='Post Office tribute')]
                self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [update]))

    def test_each_held_host_ignores_case_in_feed_and_key(self):
        for url in s.SPOKEN_FEED_HOLDS:
            parsed = urlsplit(url)
            upper = parsed._replace(netloc=parsed.netloc.upper()).geturl()
            with self.subTest(url=url):
                self.assertEqual(s._spoken_hold_key(upper), s._spoken_hold_key(url))
                for suffix in ('', '/?utm_source=rss#top'):
                    rows = [dict(url=upper.rstrip('/')+suffix, title='Held report')]
                    self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, []))

    def test_douglas_rates_syndication_stays_indexed(self):
        # The 29 December follow-up repeats the council response aired on 28 December.
        url = 'https://www.iomtoday.co.im/news/douglas-council-says-housing-measures-dont-go-far-enough-1794350'
        self.assertIn(url, s.SPOKEN_FEED_HOLDS)
        new_report = dict(url=url+'-followup', title='Council votes on new housing plans')
        for suffix in ('', '/', '?utm_source=rss', '/?utm_source=rss#top'):
            with self.subTest(suffix=suffix):
                rows = [dict(url=url+suffix, title='Council response'), new_report]
                self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [new_report]))

    def test_december_29_duplicate_question_and_pending_nomination(self):
        held = [
            'https://www.manx.news/thomas-quizzed-on-tv-licence-changes/',
            'https://www.manx.news/new-member-lined-up-for-office-of-fair-trading-board/',
        ]
        other = dict(url='https://www.manxradio.com/news/isle-of-man-news/new-council-meeting/',
                     title='New council meeting')
        self.assertTrue(set(held) <= s.SPOKEN_FEED_HOLDS)
        held += [u.replace('www.manx.news', 'WWW.MANX.NEWS') for u in held]
        for slash in ('', '/'):
            for suffix in ('', '?utm_source=rss', '#top', '?utm_source=rss#top'):
                with self.subTest(slash=slash, suffix=suffix):
                    rows = [dict(url=url.rstrip('/')+slash+suffix, title='Feed report') for url in held] + [other]
                    self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [other]))

    def test_december_29_partnership_unverified_update_and_repeats(self):
        held = [
            'https://www.iomtoday.co.im/news/business/topcare-training-isle-of-man-health-social-care-1337730',
            'https://www.manx.news/more-disruption-to-doorstep-milk-deliveries/',
            'https://www.manxradio.com/news/isle-of-man-news/schools-earn-manx-language-award/',
            'https://www.iomtoday.co.im/sport/football/higgins-strikes-late-to-seal-ravens-victory-1789396',
        ]
        other = dict(url='https://www.manxradio.com/news/isle-of-man-news/new-council-meeting/',
                     title='New council meeting')
        self.assertTrue(set(held) <= s.SPOKEN_FEED_HOLDS)
        for slash in ('', '/'):
            for suffix in ('', '?utm_source=rss', '#top', '?utm_source=rss#top'):
                with self.subTest(slash=slash, suffix=suffix):
                    rows = [dict(url=url.rstrip('/')+slash+suffix, title='Feed report') for url in held] + [other]
                    self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [other]))

    def test_overnight_reports_preserve_links_and_fallback(self):
        preview=dict(url='https://www.manxradio.com/news/isle-of-man-sport/post-christmas-prestwich-heys-test-awaits-ravens/',title='Prestwich match preview')
        pairs=[
            ('https://www.iomtoday.co.im/news/douglas-eatery-closes-due-to-rising-costs-1739685',
             'https://www.manx.news/au-revoir-to-douglas-cafe/'),
            ('https://www.iomtoday.co.im/sport/football/new-fa-womens-manager-names-first-squad-1743724',
             'https://www.manx.news/national-womens-football-training-squad-announced/'),
        ]
        other=dict(url=preview['url'].rstrip('/')+'-result/',title='Match result')
        for primary,secondary in pairs:
            for suffix in ('','/?via=rss#top'):
                first=dict(url=primary.rstrip('/')+suffix,title='First report')
                second=dict(url=secondary.rstrip('/')+suffix,title='Different headline')
                for pair in ([first,second],[second,first]):
                    entries=[*pair,preview,other]
                    index,spoken=s.feed_lists(entries,set(),lambda _:False)
                    self.assertEqual(index,entries)
                    self.assertEqual(spoken,[first,other])
                    self.assertEqual(s.feed_lists(entries,set(),lambda a:a==first)[1],[second,other])
                    self.assertEqual(s.feed_lists(entries,{first['url']},lambda _:False)[1],[second,other])
                self.assertEqual(s.programme_copy([second]),[second])
                self.assertEqual(s.programme_copy([first]),[first])
    def test_boxing_day_turnback_updates_are_index_only(self):
        ferry = ['https://www.iomtoday.co.im/news/manxman-returns-to-douglas-after-liverpool-bar-closure-1580489',
                 'https://www.manxradio.com/news/isle-of-man-news/manxman-turns-back-midway-through-crossing-to-liverpool/']
        other = dict(url='https://www.manxradio.com/news/isle-of-man-news/dandara-seeking-planning-in-principle-for-new-housing-estate-in-union-mills/',
                     title='New housing proposed in Union Mills')
        titles = ['Manxman returns to Douglas after Liverpool Bar closure',
                  'Manxman turns back midway through crossing to Liverpool']
        for url in ferry:
            self.assertIn(url, s.SPOKEN_FEED_HOLDS)
        for suffix in ('', '?utm_source=feed', '#top'):
            with self.subTest(suffix=suffix):
                reports = [dict(url=u+suffix, title=title) for u, title in zip(ferry, titles, strict=True)]
                entries = [reports[0], other, reports[1]]
                indexed, spoken = s.feed_lists(entries, set(), lambda _: False)
                self.assertEqual(indexed, entries)
                self.assertEqual(spoken, [other])

    def test_three_december_29_holds_stay_indexed(self):
        urls = [
            'https://www.iomtoday.co.im/weather-forecasts/douglas-weather-forecast-tuesday-december-2026-1782069',
            'https://www.iomtoday.co.im/news/freedom-of-information-victory-over-isle-of-man-school-report-1083928',
            'https://www.iomtoday.co.im/news/courts/willaston-man-fined-for-stealing-aftershave-from-boots-1755067',
        ]
        self.assertTrue(set(urls) <= s.SPOKEN_FEED_HOLDS)
        held = [dict(url=u, title='Report from the island') for u in urls]
        allowed = dict(url='https://www.iomtoday.co.im/news/tennis-courts-3456789',
                       title='Tennis facilities open this week')
        rows = [*held, allowed]
        self.assertEqual(s.feed_lists(rows, set(), lambda _: False), (rows, [allowed]))
        self.assertEqual(s.category('Freedom of Information victory over school report'), 'government')
        self.assertEqual(s.category('Opening victory for the football squad'), 'sport')

    def test_existing_keyword_gate_precedes_index(self):
        from unittest.mock import patch
        # Same time for all entries, within the feed age window.
        raw = b"""<rss><channel>
            <item><title>Court hears drink-driving case</title>
            <link>https://www.iomtoday.co.im/news/hearing-1234567</link><pubDate>Tue, 29 Dec 2026 05:00:00 GMT</pubDate></item>
            <item><title>Willaston man fined for stealing aftershave from Boots</title>
            <link>https://www.iomtoday.co.im/news/courts/willaston-man-fined-for-stealing-aftershave-from-boots-1755067</link>
            <pubDate>Tue, 29 Dec 2026 05:00:00 GMT</pubDate></item>
            <item><title>New footpath opens on the coast</title>
            <link>https://www.iomtoday.co.im/news/path-3456789</link><pubDate>Tue, 29 Dec 2026 05:00:00 GMT</pubDate></item>
            </channel></rss>"""
        with patch.object(s, 'FEEDS', {'Isle of Man Today': s.FEEDS['Isle of Man Today']}), patch.object(
                s, 'read_feed', return_value=raw):
            items, _ = s.news(s.sitemap_timestamp('2026-12-29T05:00:00Z'))
        indexed, spoken = s.feed_lists(items, set(), lambda _: False)
        self.assertEqual({a['title'] for a in indexed}, {
            'Willaston man fined for stealing aftershave from Boots', 'New footpath opens on the coast'})
        self.assertEqual([a['title'] for a in spoken], ['New footpath opens on the coast'])

    def test_all_hold_keys(self):
        keys=set()
        for url in s.SPOKEN_FEED_HOLDS:
            with self.subTest(url=url):
                parts=urlsplit(url)
                self.assertEqual(parts.scheme,'https')
                self.assertEqual(parts.netloc,parts.hostname)
                self.assertFalse(parts.query or parts.fragment)
                self.assertTrue(parts.path.strip('/'))
                key=s._spoken_hold_key(url)
                self.assertNotIn(key,keys)
                keys.add(key)
                variant=url.rstrip('/')+'/?utm_source=review#top'
                self.assertEqual(s._spoken_hold_key(variant),key)
                record=dict(url=variant,title='Headline',publisher='Example')
                self.assertEqual(s.feed_lists([record],set(),lambda _:False),([record],[]))
        self.assertEqual(keys,s._SPOKEN_HOLD_KEYS)

    def test_laxey_hope_is_not_a_confirmed_reopening(self):
        headline = dict(url='https://www.manx.news/christmas-cheer-laxey-pub-to-reopen-in-new-year/',
                        title='Christmas Cheer: Laxey Pub to Reopen in New Year!')
        qualified = dict(url='https://www.iomtoday.co.im/news/laxey-pub-hoping-to-re-open-in-2027-1416203',
                         title='Laxey pub hoping to re-open in 2027')
        for suffix in ('', '?ref=feed', '#top'):
            with self.subTest(suffix=suffix):
                pair = [dict(headline, url=headline['url']+suffix), dict(qualified)]
                indexed, spoken = s.feed_lists(pair, set(), lambda a: False)
                self.assertEqual(indexed, pair)
                self.assertEqual(spoken, [qualified])
        link = headline['url']
        for variant in (link.rstrip('/'), link.replace('https://', 'http://'),
                        link.replace('www.manx.news', 'WWW.MANX.NEWS')):
            with self.subTest(variant=variant):
                entry = dict(headline, url=variant)
                self.assertEqual(s.feed_lists([entry], set(), lambda a: False), ([entry], []))

    def test_radio_report_held_by_url_only(self):
        url = 'https://www.manxradio.com/news/isle-of-man-news/strand-street-chocolate-shop-announces-closure/'
        held = dict(url=url, title='Strand Street chocolate shop announces closure',
                    date='2026-12-23', publisher='Manx Radio')
        other = dict(held, url='https://www.manxradio.com/news/isle-of-man-news/other/')
        for date in ('2026-12-23', '2026-12-24'):
            with self.subTest(date=date):
                entry = dict(held, date=date)
                indexed, pool = s.feed_lists([entry, other], set(), lambda a: False)
                self.assertEqual(indexed, [entry, other])
                self.assertEqual(pool, [other])

    def test_iomtoday_apex_and_case_variants(self):
        for url in s.SPOKEN_FEED_HOLDS:
            if urlsplit(url).hostname != 'www.iomtoday.co.im':
                continue
            for host in ('IOMTODAY.CO.IM', 'WWW.IOMTODAY.CO.IM', 'iomtoday.co.im'):
                item = dict(url=url.replace('www.iomtoday.co.im',host),title='Republished')
                other = dict(item,url=url.replace('www.iomtoday.co.im','news.iomtoday.co.im'))
                entries = [item, other]
                self.assertEqual(s.feed_lists(entries, set(), lambda a: False), (entries, [other]))

    def test_tracking_parameters_do_not_release_held_reports(self):
        for url in s.SPOKEN_FEED_HOLDS:
            for link in (url.rstrip('/'), url.rstrip('/') + '/', url + '?utm_source=rss',
                         url + '#story', url.replace('https://', 'http://')):
                with self.subTest(link=link):
                    held = dict(url=link, title='Changed headline')
                    other = dict(held, url=url.rstrip('/') + '-update/')
                    different_host = dict(held, url='https://example.org' + urlsplit(url).path)
                    entries = [held, other, different_host]
                    indexed, pool = s.feed_lists(entries, set(), lambda a: False)
                    self.assertEqual(indexed, entries)
                    self.assertEqual(pool, [other, different_host])

    def test_december_award_repeat_stays_in_index_only(self):
        url = 'https://www.iomtoday.co.im/news/business/public-health-isle-of-man-wins-national-research-award-1754109'
        other = 'https://www.iomtoday.co.im/news/sport/example-2345'
        for suffix in ('', '/', '?utm_source=feed', '#story'):
            with self.subTest(suffix=suffix):
                repeat = dict(url=url+suffix, date='2026-12-28', stamp=3, publisher='Isle of Man Today',
                              title='Public Health Isle of Man wins national research award')
                fresh = dict(repeat, url=other, stamp=2, title='An unrelated report')
                later = dict(repeat, url=other+'6', stamp=1, title='Another unrelated report')
                items = [repeat, fresh, later]
                indexed, pool = s.feed_lists(items, set(), lambda a: False)
                self.assertEqual(indexed, items)
                self.assertEqual(pool, [fresh, later])
                main = s.choose_news(pool, {}, 1)
                reserve = s.choose_news([a for a in pool if a not in main], {}, 30)
                self.assertEqual(main + reserve, [fresh, later])
                # Even an edited, music-eligible heading must never cue the held report.
                from unittest.mock import patch
                controls = [dict(x, title='Flights resume at Ronaldsway airport') for x in items]
                _, spoken = s.feed_lists(controls, set(), lambda a: False)
                library = [dict(x, source=x['url']) for x in spoken]
                manifest = dict(tracks=[])
                with patch.object(s, 'record_intro', return_value={}), patch.object(s, 'alternative_links', return_value={}):
                    s.select_music([], library, manifest, {}, 100)
                self.assertEqual([song['cueSource'] for song in manifest['jukebox']], [other])
                upper = dict(repeat, url=url.replace('www.iomtoday.co.im', 'WWW.IOMTODAY.CO.IM')+suffix)
                self.assertEqual(s.feed_lists([upper], set(), lambda a: False), ([upper], []))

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
