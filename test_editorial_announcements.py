from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import unittest
import station as st


class EditorialAnnouncementTests(unittest.TestCase):
    def declaration(self):
        return dict(key='coast-dec-26', startsAt='2026-12-26T09:00:00Z', endsAt='2026-12-26T12:00:00Z',
                    areas=['south'], maxPlays=2, gapMinutes=45, recap='Short version of the notice.')

    def test_declaration_rejects_unsafe_repeat_windows(self):
        for update in (dict(areas=['exact-address']), dict(maxPlays=4), dict(gapMinutes=1),
                       dict(startsAt='2026-12-26 09:00'), dict(endsAt='2026-12-27T10:00:00Z'),
                       dict(recap=' '), dict(key='../coast')):
            with self.subTest(update=update):
                with self.assertRaises(ValueError):
                    st.editorial_announcement({**self.declaration(), **update})

    def test_release_hash_controls_audio_and_expiry(self):
        day='2026-12-26'
        rec=dict(headline='Coastal conditions',publisher='Weather office',url='https://example.test/warning',
                 summary='Read verified warning.',citations=[dict(label='Second source',url='https://example.net/article')],
                 announcement=self.declaration())
        ordinary={**rec,'headline':'Ordinary briefing','url':'https://example.test/story'}
        ordinary.pop('announcement')
        with TemporaryDirectory() as wd:
            wd=Path(wd)
            fn=wd/f'briefing-{day}.json'
            raw=st.encode([rec,ordinary])
            fn.write_bytes(raw)
            idx=wd/'broadcast-releases.json'
            idx.write_bytes(st.encode({day:hashlib.sha256(raw).hexdigest()}))
            reports=st.released_briefing(day,wd)
            self.assertEqual(len(reports),2)
            self.assertEqual(reports[0]['announcement']['maxPlays'],2)
            self.assertEqual(reports[0]['recapCopy'],rec['announcement']['recap'])
            with patch.object(st,'render',side_effect=lambda meta,script,**kw:dict(meta,id='a'*64,duration=30)), \
                 patch.object(st.time,'time',return_value=datetime(2026,12,26,10,tzinfo=timezone.utc).timestamp()):
                desk,_=st.merge_briefing([],reports)
                self.assertEqual(desk[0]['announcementRecap'],dict(id='a'*64,duration=30))
                self.assertNotIn('recapCopy',desk[0])
            with patch.object(st,'render',side_effect=lambda meta,script,**kw:dict(meta,id='a'*64,duration=30)), \
                 patch.object(st.time,'time',return_value=datetime(2026,12,26,13,tzinfo=timezone.utc).timestamp()):
                self.assertEqual(len(st.merge_briefing([],reports)[0]),1)
            fn.write_bytes(st.encode([ordinary]))
            self.assertEqual(st.released_briefing(day,wd),[])
