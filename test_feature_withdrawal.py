import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import station as st


class WithdrawalTests(unittest.TestCase):
    def test_unapproved_audio_tail(self):
        clip = {'id': 'a9ca82ca3a7a1db1a3597c89bfb0965c09d387b4c87517e4a1b52f0f9997e201'}
        self.assertTrue(st.withdrawn_playlist({'tracks': [clip]}))
        self.assertTrue(st.withdrawn_playlist({'library': [clip]}))
        self.assertFalse(st.withdrawn_playlist({'tracks': [{'id': 'b' * 64}]}))

    def test_job_withdrawals_still_apply(self):
        for key in st.WITHDRAWN_JOB_AUDIO:
            self.assertTrue(st.withdrawn_playlist({'tracks': [{'id': key}]}))

    def test_retained_audio_and_playlist(self):
        bad = 'a9ca82ca3a7a1db1a3597c89bfb0965c09d387b4c87517e4a1b52f0f9997e201'
        good = 'b' * 64
        with tempfile.TemporaryDirectory() as tmp:
            cache, radio = Path(tmp)/'cache', Path(tmp)/'radio'
            audio = radio/'audio'
            audio.mkdir(parents=True)
            cache.mkdir()
            for key in (bad, good):
                data = st.encode({'tracks': [{'id': key}]})
                name = 'edition-' + hashlib.sha256(data).hexdigest() + '.json'
                (cache/name).write_bytes(data)
                (cache/(key+'.wav')).write_bytes(b'fixture')
                if key == bad:
                    bad_playlist = radio/name
                    bad_playlist.write_bytes(data)
                    (audio/(bad+'.wav')).write_bytes(b'old')
                else:
                    approved = radio/name
            with patch.multiple(st, CACHE=cache, RADIO=radio):
                self.assertEqual(st.restore_playlists(), {good+'.wav'})
            self.assertFalse(bad_playlist.exists())
            self.assertFalse((cache/bad_playlist.name).exists())
            self.assertFalse((audio/(bad+'.wav')).exists())
            self.assertFalse((cache/(bad+'.wav')).exists())
            self.assertTrue(approved.exists())
            self.assertTrue((audio/(good+'.wav')).exists())

    def test_missing_approved_audio(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache, radio = Path(tmp)/'cache', Path(tmp)/'radio'
            cache.mkdir()
            (radio/'audio').mkdir(parents=True)
            data = st.encode({'tracks': [{'id': 'b' * 64}]})
            (cache/('edition-'+hashlib.sha256(data).hexdigest()+'.json')).write_bytes(data)
            with patch.multiple(st, CACHE=cache, RADIO=radio):
                with self.assertRaisesRegex(ValueError, 'Missing audio'):
                    st.restore_playlists()

    def test_withdrawal_does_not_consume_a_slot(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            cache, radio = Path(tmp)/'cache', Path(tmp)/'radio'
            cache.mkdir()
            (radio/'audio').mkdir(parents=True)
            allowed = ['a'*64, 'b'*64, 'c'*64]
            bad = next(iter(st.WITHDRAWN_AUDIO - st.WITHDRAWN_JOB_AUDIO))
            for i, key in enumerate(allowed + [bad]):
                data = st.encode({'tracks': [{'id': key}]})
                target = cache/('edition-'+hashlib.sha256(data).hexdigest()+'.json')
                target.write_bytes(data)
                os.utime(target, (1700000000+i, 1700000000+i))
                (cache/(key+'.wav')).write_bytes(b'fixture')
            with patch.multiple(st, CACHE=cache, RADIO=radio):
                self.assertEqual(st.restore_playlists(), {key+'.wav' for key in allowed})
            self.assertEqual(len(list(cache.glob('edition-*.json'))), 3)
