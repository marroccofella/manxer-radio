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
