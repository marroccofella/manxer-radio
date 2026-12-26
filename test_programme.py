import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import station as st


class Programme(unittest.TestCase):
    def test_archive_digest_window_and_hold(self):
        old='2026-12-21'
        def encoded(row):
            return json.dumps([row]).encode()
        def released(folder,stamp,row):
            data=encoded(row)
            (folder/f'briefing-{stamp}.json').write_bytes(data)
            return hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)
            def check(day='2026-12-26',url='https://example.org/old',bad=False):
                r=dict(headline='Library',publisher='Example',summary='Original words.',url=url,
                       citations=[dict(label='Source',url='https://example.com/link')])
                digest=released(path,old,r)
                s=dict(r,headline='Archive - Library',summary='An archive story. What changed? The price.',
                       archiveDate=old,archiveDigest='0'*64 if bad else digest)
                seals={old:digest,day:released(path,day,s)}
                (path/'broadcast-releases.json').write_text(json.dumps(seals))
                return st.released_briefing(day,path)
            archive,=check()
            self.assertEqual(archive['originalCopyDigest'],hashlib.sha256(b'Original words.').hexdigest())
            self.assertEqual([line[0] for line in archive['script']],['Kit','Ellie'])
            self.assertEqual(check(bad=True),[])
            self.assertEqual(check(day='2026-12-21'),[])
            self.assertEqual(check(day='2027-02-01'),[])
            self.assertEqual(check(url=next(iter(st.SPOKEN_FEED_HOLDS))),[])

    def test_archive_failure_and_turns(self):
        with patch.object(st,'merge_briefing',side_effect=EOFError):
            self.assertEqual(st.render_archive([{}]),[])
        for line in ('When could it start? Subject to funding.', 'Where can you pick one up? In Braddan.'):
            self.assertEqual(st.archive_turns(line),[line.split('?')[0]+'?',line.split('? ')[1]])
        self.assertEqual(st.archive_turns('No question.\n\nA reply.'),['No question.','A reply.'])

    def test_evidence_and_studio_link(self):
        report=dict(briefingHash='a',source='https://example.org',title='Island post · what a parcel scan can and can’t prove',
                    date='2026-12-26',explainer=True,citations=[dict(label='Postal answer',url='https://example.com/post')])
        links=list(st.evidence_index([report,report],[]))
        self.assertEqual(len(links),1)
        self.assertEqual(st.cue_topic(report),'post')
        self.assertIsNone(st.cue_topic(dict(report,announcement={'key':'urgent'})))
        song=next(x[3][0] for x in st.MUSIC if x[0]=='post')
        with patch.object(st,'render',side_effect=lambda meta,script:meta):
            turns=st.record_intro(dict(song,theme='post',cueHeadline=report['title']),report,3)['lines']
        self.assertIn('tracking number',turns[0])
        self.assertIn('proof of delivery',turns[1])
        self.assertIn(song['song'],turns[1])

    def test_two_outlets_one_lead(self):
        a=dict(title='First boats reach Douglas Harbour again',url='https://example.com/one')
        b=dict(a,title=a['title'].upper()+'.',url='https://example.org/two')
        c=dict(b,title='First boats reach Peel Harbour again',url='https://example.net/three')
        index,spoken=st.feed_lists([a,b,c],set(),lambda _:False)
        self.assertEqual(len(index),3)
        self.assertEqual(spoken,[a,c])

    def test_notice_sort_before_jobs(self):
        regular=dict(title='first')
        later=dict(title='planning',announcement={'endsAt':300})
        early=dict(title='weather',announcement={'endsAt':100})
        tie=dict(title='ferry',announcement={'endsAt':100})
        block=dict(title='second',sourceGroup='paper')
        self.assertEqual(st.prioritise_notices([regular,later,early,block,tie]),
                         [early,tie,later,regular,block])
        self.assertIsNone(st.subject_cue(dict(title='Farewell gig'),'weather'))
        self.assertIsNotNone(st.subject_cue(dict(title='Farewell gig'),'music'))
