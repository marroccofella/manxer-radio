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

    def test_spoken_closing_dates_leave_the_script_unchanged(self):
        sheet=self.fixture()
        for job,day in zip(sheet['jobs'],(4,4,21,31)):
            job['deadline']=f'2027-01-{day:02d}'
        for hour in range(24):
            parts=st.reading(sheet,sheet['day'],hour=hour)['parts']
            spoken=' '.join(line for part in parts for _,line,_ in st.vacancy_turns(part['paragraphs']))
            script=' '.join(part['script'] for part in parts)
            for n,word in [(4,'fourth'),(21,'twenty-first'),(31,'thirty-first')]:
                self.assertEqual(spoken.count(f'the {word} of January 2027'),1)
                self.assertNotIn(f'the {word} of January 2027',script)
                self.assertIn(f'{n} January 2027',script)

    def test_voice_dates_only_change_a_generated_closing_phrase(self):
        for day in range(1,32):
            line=f'Role 4 with Employer 4. Applications close on {day} January 2027.'
            voice=st.vacancy_turns([line])[0][1]
            self.assertEqual(voice,f'Role 4 with Employer 4. Applications close on the {st.ordinal(day)} of January 2027.')
        for other in ('Published on 4 January 2027.', 'The deadline is 4 January 2027. See advert.',
                      'The deadline is 32 January 2027.', 'Another 4 opportunities.'):
            self.assertEqual(st.vacancy_turns([other])[0][1],other)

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

    def test_overnight_news_makes_two_job_breaks(self):
        day='2026-12-26'
        reports=[dict(url=str(n),publisher=name,date='2026-12-25',stamp=100-n)
                 for n,name in enumerate(['Manx Radio']*3+['Manx Radio Sport','Manx News'])]
        last={'4':99}
        chosen=st.choose_news(reports,last,8,today=day,now=150)
        self.assertEqual(len(chosen),4)
        self.assertIs(chosen[0],reports[0])
        self.assertEqual({st.newsroom(a['publisher']) for a in chosen},{'Manx Radio','Manx News'})
        reports[1]['date']=day
        chosen=st.choose_news(reports,last,8,today=day,now=150)
        self.assertIs(chosen[0],reports[1])
        self.assertEqual(len(chosen),3)
        self.assertIn(reports[4],chosen)

    def test_reserved_business_newsroom(self):
        reserved=[dict(publisher='Manx Radio Business')]
        reports=[dict(url=str(n),publisher=name,date='2026-12-25',stamp=100-n)
                 for n,name in enumerate(['Manx Radio','Manx Radio Sport','Manx News','Manx News'])]
        chosen=st.choose_news(reports,{},8,reserved,today='2026-12-26',now=150)
        self.assertIs(chosen[0],reports[2])
        self.assertEqual({st.newsroom(a['publisher']) for a in chosen+reserved},{'Manx Radio','Manx News'})
        reports[0]['date']='2026-12-26'
        fresh=st.choose_news(reports,{},8,reserved,today='2026-12-26',now=150)
        self.assertIs(fresh[0],reports[0])
        undated=dict(url='missing',publisher='Manx News',stamp=200)
        older=st.choose_news([undated]+reports[1:],{},8,reserved,today='2026-12-26',now=150)
        self.assertNotIn(undated,older)
        self.assertIs(older[0],reports[2])

    def test_single_report_keeps_unused_jobs_for_the_next_hour(self):
        data=self.fixture()
        one=[dict(title='Transport',source='one')]
        two=one+[dict(title='Schools',source='two')]
        state={}
        sheet,_=st.select(data,one,state,3700)
        self.assertEqual(len(sheet['jobs']),2)
        aired={j['url'] for j in sheet['jobs']}
        self.assertEqual(set(state['vacancies']['aired']),aired)
        self.assertNotIn('parts',st.reading(sheet,data['day']))
        following,_=st.select(data,one,state,7300)
        self.assertTrue(aired.isdisjoint(j['url'] for j in following['jobs']))
        full,_=st.select(data,two,{},3700)
        self.assertEqual(len(full['jobs']),4)
        retry={}
        original,_=st.select(data,two,retry,3700)
        earlier=dict(retry['vacancies']['aired'])
        reduced,_=st.select(data,one,retry,3701)
        self.assertEqual(reduced['jobs'],original['jobs'][:2])
        # The previous full selection already ran. Narrow the new running
        # order without erasing those previous plays from rotation history.
        self.assertEqual(retry['vacancies']['aired'],earlier)
        self.assertEqual(retry['vacancies']['order'],[j['url'] for j in reduced['jobs']])

    def test_two_jobs_links_to_one_final_story(self):
        data=self.fixture()
        rows=[dict(title='Radio'),dict(title='Other',source='one'),dict(title='Schools',source='two')]
        anchors={j['url']:('two','education') for j in data['jobs']}
        bulletin=st.reading(data,data['day'],anchors=anchors)
        order=st.weave(rows,bulletin)
        self.assertEqual([i for i,t in enumerate(order) if t.get('bulletinHash')],[2,4])
        self.assertNotIn('education',order[2]['summary'])
        self.assertIn('education',order[4]['summary'])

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
