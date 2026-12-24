import unittest

import station as st


class VacancyPaySpeech(unittest.TestCase):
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
        self.assertIn('10 January 2027', pay)
        self.assertTrue(st.withdrawn_playlist({'tracks': [
            {'id': 'c7de7e5de1de3450ef009496119f5075f0b7dee977e9cdf6513b4bb17e04c8bb'}
        ]}))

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
