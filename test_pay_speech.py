import unittest

import station as st


class VacancyPaySpeech(unittest.TestCase):
    def test_dated_news_is_read_once_before_the_vacancy(self):
        day = '2026-12-25'
        text = 'Manx Radio reported on 22 December that recruitment was planned.'
        news = dict(date='2026-12-22', text=text, url='https://example.org/story')
        job = dict(title='Assistant', employer='Firm', checked=day, deadline='2027-01-05',
                   pay='£25,342–£27,941 per annum', original='https://example.org/job',
                   url=st.SITE+'role.php?id=1')
        sheet = dict(day=day, news=news, jobs=[job])
        for hour in range(24):
            item = st.reading(sheet, day, hour=hour)
            lines = item['paragraphs']
            self.assertEqual(lines[1], text)
            vacancies = st.reading(dict(sheet, news=None), day, hour=hour)
            self.assertEqual(lines[2], vacancies['paragraphs'][0])
            self.assertIn('5 January 2027', ' '.join(lines[3:]))
            self.assertEqual(item['bulletinHash'], '62117b1f01ebc65152ee6ecdcb71834ff1384555980bda7f960b7052f6c00cd2')
            self.assertEqual(item['summary'].count('22 December'), 1)
            self.assertLessEqual(item['summary'].count('employment desk'), 1)
            self.assertIn('Read the date', st.job_delivery(lines[1]))
            self.assertEqual(item['citations'][0]['url'], news['url'])
            self.assertIn('25,342 pounds to 27,941 pounds', ' '.join(lines[2:]))
        for body in ['Applications open on 22 December.', 'A reported on 21 December that plans changed.',
                     'A reported on 22 December 2025 that plans changed.',
                     '--- reported on 22 December that plans changed.',
                     'News. Radio reported on 22 December that plans changed.']:
            item = st.reading(dict(sheet, news=dict(news, text=body)), day)
            fallback = item['paragraphs'][1]
            self.assertEqual(fallback, 'A report from 22 December. '+body)
            self.assertIn('Read the date', st.job_delivery(fallback))
        for body in ['Manx Radio reported on 22 December 2026 that plans changed.',
                     'Gef.im reported on 22 December that plans changed.',
                     'gov.im reported on 22 December that plans changed.']:
            item = st.reading(dict(sheet, news=dict(news, text=body)), day)
            self.assertEqual(item['paragraphs'][1], body)
            self.assertIn('Read the date', st.job_delivery(body))
        self.assertIn('pound amount', st.job_delivery('The panel reported on 2 roles that pay £30,000.'))
        self.assertIn('pound amount', st.job_delivery('A report from 4 jobs. £10 an hour.'))

    def test_report_across_new_year(self):
        day = '2027-01-02'
        for year in ('', ' 2026', ' 2025', ' 2027'):
            body = f'Manx Radio reported on 29 December{year} that recruitment was planned.'
            news = dict(date='2026-12-29', text=body, url='https://example.org/story')
            line = st.reading(dict(day=day, news=news, jobs=[]), day)['paragraphs'][1]
            self.assertEqual(line, ('A report from 29 December 2026. ' if year in (' 2025', ' 2027') else '')+body)
            self.assertIn('Read the date', st.job_delivery(line))

        news = dict(news, text='Applications will open next week.')
        line = st.reading(dict(day=day, news=news, jobs=[]), day)['paragraphs'][1]
        self.assertEqual(line, 'A report from 29 December 2026. Applications will open next week.')
        for digits in ('2٢ December', '22 December ٢٠٢٦'):
            self.assertNotIn('Read the date', st.job_delivery(f'Manx Radio reported on {digits} that plans changed.'))

    def test_temporary_annual_rate_is_not_the_contract_total(self):
        value = '£31,000 annual rate for a six-month contract. Total contract pay unspecified.'
        text = st.voice_pay(st.spoken_pay(value))
        self.assertEqual(text, 'The advert lists an annual rate of 31,000 pounds. The contract lasts six months. Total pay for those six months isn’t stated.')
        self.assertIn('Give each pound', st.job_delivery(text))
        decimal = st.voice_pay(st.spoken_pay(value.replace('31,000', '31,000.25')))
        self.assertIn('31,000 pounds and 25 pence. The contract', decimal)
        for invalid in [value.replace('six-', 'nine-'), value + ' Bonus paid', value.split('.')[0], '£30,000–'+value]:
            self.assertEqual(st.spoken_pay(invalid), '')

    def test_band_six_annual_range(self):
        value = '£44,395–£59,287 a year (Band 6)'
        text = st.voice_pay(st.spoken_pay(value))
        self.assertEqual(text, 'The salary is 44,395 pounds to 59,287 pounds a year.')
        self.assertIn('Give each pound', st.job_delivery(text))
        for invalid in ['£44,395–£44,395 a year (Band 6)', '£59,287–£44,395 a year (Band 6)', 'Band 6', '£44,395 a year (Band 6)', value + ' plus allowances']:
            self.assertEqual(st.spoken_pay(invalid), '')

    def test_decimal_salary_is_explicit_in_voice_only(self):
        job = dict(title='Lecturer', employer='College', checked='2026-12-23',
                   deadline='2027-01-10', original='https://example.org/jobs/1',
                   url=st.SITE+'role.php?id=1',
                   pay='£49.22 per hour plus 8.33% rolled-up holiday pay')
        sheet = dict(day='2026-12-24', news=None, jobs=[job])
        part = st.reading(sheet, sheet['day'])
        self.assertIn('£49.22 an hour', part['summary'])
        script = st.vacancy_turns(part['paragraphs'])
        pay = next(text for _, text, _ in script if 'holiday pay' in text)
        self.assertIn('49 pounds and 22 pence an hour, plus 8.33 per cent rolled-up holiday pay', pay)
        self.assertIn('10 January 2027', part['summary'])
        self.assertIn('the tenth of January 2027', pay)
        self.assertTrue(st.withdrawn_playlist({'tracks': [
            {'id': 'c7de7e5de1de3450ef009496119f5075f0b7dee977e9cdf6513b4bb17e04c8bb'}
        ]}))

    def test_published_pay_with_missing_period_or_contract_status(self):
        cases = {
            '£58,370–£62,430. Pay period unspecified.':
                'The advert lists 58,370 pounds to 62,430 pounds. It doesn’t specify the pay period.',
            '£32,760, subject to experience. Pay period unspecified. Holiday pay and a share of tips are mentioned.':
                'The advert lists 32,760 pounds, subject to experience. It doesn’t specify the pay period.',
            'From £70,000. Pay period unspecified.':
                'The advert lists pay from 70,000 pounds. It doesn’t specify the pay period.',
            '£20.00 per hour as a self-employed contractor':
                'That pays 20 pounds an hour as a self-employed contractor.',
        }
        day = '2026-12-26'
        jobs = []
        for i, (pay, expected) in enumerate(cases.items()):
            with self.subTest(pay=pay):
                job = dict(title='Test role', employer='Employer', checked=day, deadline='2027-01-05',
                           pay=pay, original=f'https://example.org/job/{i}', url=st.SITE+f'role.php?id={i}')
                jobs.append(job)
                result = st.reading(dict(day=day, news=None, jobs=[job]), day)
                self.assertIn(expected, ' '.join(result['paragraphs']))
        combined = st.reading(dict(day=day, news=None, jobs=jobs), day)
        for expected in cases.values():
            self.assertIn(expected, ' '.join(text for part in combined['parts'] for text in part['paragraphs']))
        for invalid in ('£32,760–£33,000, subject to experience. Pay period unspecified. Holiday pay and a share of tips are mentioned.',
                        '£32,760, subject to experience. Pay period unspecified. A share of commission is mentioned.',
                        'From £70,000 to £76,000. Pay period unspecified.',
                        'From £70,000. Bonus and period depend on grade.',
                        'Salary from £70,000. Pay period unspecified.',
                        'from £70,000. Pay period unspecified.',
                        '£32,760.00 perhaps annual', '£62,430–£58,370. Pay period unspecified.',
                        '£20–£30 per hour as a self-employed contractor'):
            with self.subTest(pay=invalid):
                self.assertEqual(st.spoken_pay(invalid), '')

    def test_starting_pay_decimal(self):
        self.assertEqual(st.voice_pay(st.spoken_pay('From £70,000.00. Pay period unspecified.')),
                         'The advert lists pay from 70,000 pounds. It doesn’t specify the pay period.')

    def test_fractional_range_and_whole_pounds(self):
        self.assertIn('14 pounds and 5 pence to 16 pounds and one penny',
                      st.voice_pay(st.spoken_pay('£14.05–£16.01 per hour')))
        self.assertIn('1 pound an hour', st.voice_pay(st.spoken_pay('£1.00 per hour')))
        self.assertNotIn('pence', st.voice_pay(st.spoken_pay('£1.00 per hour')))

    def test_whole_pound_ranges_keep_both_currency_units(self):
        value = '£34,364–£40,880 a year'
        expected = 'The salary is 34,364 pounds to 40,880 pounds a year.'
        self.assertEqual(st.voice_pay(st.spoken_pay(value)), expected)
        self.assertEqual(st.voice_pay('£1 to £2.03.'), '1 pound to 2 pounds and 3 pence.')
        for bad in ['£1.2','£1.333','£1,.50','£34,36','£3.50m']:
            self.assertEqual(st.voice_pay(bad), bad)
        self.assertTrue(st.withdrawn_playlist({'tracks':[{'id':'09057113b8dce77072e73450b980f127eed9096fe4ec7d1448a79f33598a143f'}]}))
        self.assertEqual(st.voice_pay('£12.50–£14.00'), '12 pounds and 50 pence–14 pounds')
        self.assertEqual(st.voice_pay('£12.50; “£50.” (£2).'), '12 pounds and 50 pence; “50 pounds.” (2 pounds).')
        self.assertEqual(st.voice_pay('£0 £1.00 £0.01'), '0 pounds 1 pound one penny')
        self.assertEqual(st.voice_pay('The advert lists £34,364. It doesn’t specify the pay period.'),
                         'The advert lists 34,364 pounds. It doesn’t specify the pay period.')
        self.assertIn('Give each pound', st.job_delivery(expected))
        self.assertFalse(st.withdrawn_playlist({'tracks':[{'id':'a'*64}]}))
