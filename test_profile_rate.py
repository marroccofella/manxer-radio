import unittest

import station as st


class ExperienceRate(unittest.TestCase):
    def test_hourly_range_with_experience_condition(self):
        field = '£13.21–£14.46 per hour depending on experience (role profile).'
        job = dict(title='Lunchtime Assistant', employer='School', checked='2026-12-24',
                   deadline='2027-01-05', original='https://example.org/jobs/2',
                   url=st.SITE+'role.php?id=2', pay=field)
        read = st.reading(dict(day='2026-12-24', news=None, jobs=[job]), '2026-12-24')
        self.assertIn('£13.21 to £14.46 an hour, depending on experience.', read['summary'])
        lines = [text for _,text,_ in st.vacancy_turns(read['paragraphs'])]
        self.assertTrue(any('13 pounds and 21 pence to 14 pounds and 46 pence an hour, depending on experience.' in text for text in lines))
        for bad in [field+' Additional claims', field.replace('14.46','10.45'),
                    field.replace('£13.21–',''), field.replace('14.46','13.21'),
                    field.replace(' (role profile).',''), field.replace('per hour','annually')]:
            self.assertEqual(st.spoken_pay(bad),'')
