import unittest
import station as st


class ProRataPay(unittest.TestCase):
    def test_school_pay_and_shared_deadline(self):
        day = '2026-12-23'
        values = ['£38,395–£44,857 Pro Rata Per Annum',
                  'About £27,775 a year plus pension at the starting point (school guide). £38,395–£44,857 full-time scale, pro rata.']
        jobs = [dict(title=f'Education support {i}', employer='School', pay=pay,
                     url=st.SITE+'role.php?id='+str(i), original='https://example.org/'+str(i),
                     deadline='2027-01-06', checked=day) for i, pay in enumerate(values)]
        report = st.reading(dict(day=day, news=None, jobs=jobs), day)
        text = report['script']
        scale = 'The full-time scale is £38,395 to £44,857 a year. Pay for this post is pro rata.'
        estimate = 'The school puts starting pay at about £27,775 a year plus pension, as a guide.'
        self.assertIn(estimate, text)
        self.assertIn(scale, text)
        self.assertEqual(text.count('£38,395'), 1)
        self.assertEqual(text.count('£27,775'), 1)
        for dash in ('–', '—', '-'):
            for unit in ('pro rata per annum', 'per annum pro rata', 'per annum, pro rata'):
                value = '  £38,395' + dash + '£44,857 ' + unit + '  '
                self.assertEqual(st.spoken_pay(value), scale)
            self.assertEqual(st.spoken_pay(values[1].replace('–', dash)), estimate)
        self.assertEqual(text.count('6 January 2027'), 1)
        self.assertLess(text.index('£27,775'), text.index('6 January 2027'))

    def test_reject_unknown_or_inconsistent_pay(self):
        guide = 'About £27,775 a year plus pension at the starting point (school guide). £38,395–£44,857 full-time scale, pro rata.'
        for value in ('£2٥,342 per annum', guide+' Read this', guide.replace('44,857','34,000'),
                      guide.replace('27,775','48,000'), guide.replace('£','€'),
                      '£44,857–£38,395 Pro Rata Per Annum', '£38,395 Pro Rata Per Annum plus benefits'):
            with self.subTest(value=value):
                self.assertEqual(st.spoken_pay(value), '')
