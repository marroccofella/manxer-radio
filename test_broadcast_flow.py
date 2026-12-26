import unittest
from datetime import datetime
import station as st


class Cadence(unittest.TestCase):
    def test_spoken_salary(self):
        for field, expected in [
            ('£34,364–£40,880 a year', 'about 34 thousand to 41 thousand pounds a year'),
            ('£41,500 per annum', 'about 42 thousand pounds a year'),
            ('£60,000 per year', 'That’s 60 thousand pounds a year')]:
            self.assertIn(expected,st.broadcast_pay(st.spoken_pay(field)))

    def test_preserve(self):
        for field in ['£13.05 per hour','£32,236–£32,710 per annum',
                      '£43,240 per annum pro rata','£15,344 a year',
                      '£34,364. Pay period unspecified.',
                      '£34,364 annual rate for a six-month contract. Total contract pay unspecified.',
                      '£57,400.20 per year']:
            line=st.spoken_pay(field)
            self.assertTrue(line)
            self.assertEqual(st.broadcast_pay(line),st.voice_pay(line))

    def test_opening(self):
        for h in range(24):
            line=st.station_ident(datetime(2026,12,26,h))
            self.assertIn('synthetic',line)
            self.assertLess(len(line.split()),20)
            self.assertNotRegex(line,r'Kit|Ellie')

    def test_no_vocatives(self):
        for _,lines in st.DEBATES.values():
            for line in lines:
                self.assertNotRegex(line,r'\b(?:Kit|Ellie)\b')

    def fixture(self):
        day='2026-12-26'
        jobs=[dict(title='Role '+str(i),employer='Firm',checked=day,deadline='2027-01-07',
                   original='https://example.org/job/'+str(i),url=st.SITE+'role.php?id='+str(i))
              for i in range(4)]
        return dict(day=day,jobs=jobs,news=None)

    def test_credit(self):
        sheet=self.fixture()
        for h in range(24):
            out=st.reading(sheet,sheet['day'],hour=h)
            self.assertIn('Island Work',out['parts'][-1]['paragraphs'][-1])

    def test_weave_openers(self):
        sheet=self.fixture()
        stories=[dict(title='Radio'),dict(title='First',source='first'),
                 dict(title='Aviation',summary='recruitment',source='second')]
        for linked in (False,True):
            anchors={sheet['jobs'][2]['url']:('second','transport')} if linked else {}
            out=st.reading(sheet,sheet['day'],hour=4,anchors=anchors)
            parts=[p for p in st.weave(stories,out) if p.get('bulletinHash')]
            self.assertEqual(len(parts),2)
            self.assertIn('Role 2',parts[1]['paragraphs'][int(linked)])
            if linked:self.assertIn('transport',parts[1]['paragraphs'][0])
            self.assertEqual(st.vacancy_voice(4,True),0)
            self.assertEqual(st.vacancy_voice(4,False),1)

    def test_range_cues(self):
        for field,band in [('£13.05 per hour',False),('£25,000 per annum',False),
                           ('£34,364–£40,880 a year',True),('£13.21–£14.46 per hour',True)]:
            line='Role at Firm. '+st.broadcast_pay(st.spoken_pay(field))
            cue=st.vacancy_turns([line])[0][2]
            self.assertEqual('two ends' in cue,band)

    def test_grouping(self):
        day='2026-12-26'
        roles=[dict(title='Role '+str(i),employer='Firm',checked=day,
                    deadline='2027-01-07',pay='£34,364–£40,880 a year',
                    original='https://example.org/job/'+str(i),url=st.SITE+'role.php?id='+str(i))
               for i in range(4)]
        sheet=dict(day=day,news=None,jobs=roles)
        for hour in range(24):
            out=st.reading(sheet,day,hour=hour)
            self.assertEqual(out['summary'].count('£34,364 to £40,880'),4)
            for i,part in enumerate(out['parts']):
                text=part['paragraphs']
                self.assertEqual(' '.join(text).count('7 January 2027'),1)
                turns=st.vacancy_turns(text,st.vacancy_voice(hour,i==0))
                job_turns=[(name,line) for name,line,_ in turns if 'Role ' in line]
                self.assertEqual(len(job_turns),2)
                self.assertNotEqual(job_turns[0][0],job_turns[1][0])
                for name,line in job_turns:
                    self.assertIn('about 34 thousand to 41 thousand pounds',line)
                if i:
                    self.assertIn('Role 2',turns[0][1])
        self.assertEqual(roles[0]['pay'],'£34,364–£40,880 a year')
