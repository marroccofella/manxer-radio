from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import unittest
import wave

import station as st


def recording(samples):
    buf = BytesIO()
    with wave.open(buf, 'wb') as f:
        f.setparams((1, 2, st.SAMPLE_RATE, 0, 'NONE', 'not compressed'))
        f.writeframes(samples)
    return buf.getvalue()


class DeskEditTests(unittest.TestCase):
    def test_verified_prefix_only(self):
        script = [('Ellie', 'End of report.')]
        key = hashlib.sha256(st.encode([script, 'Kit', st.HOSTS, st.GEMINI_MODEL,
                                        st.GEMINI_STYLE, st.HOST_DELIVERY])).hexdigest()
        samples = b'AB' * st.SAMPLE_RATE
        approved = hashlib.sha256(recording(samples)).hexdigest()
        with TemporaryDirectory() as tmp, patch.object(st, 'CACHE', Path(tmp)), \
                patch.dict(st.DESK_EDITS, {key: (st.SAMPLE_RATE, approved)}), \
                patch.object(st, 'gemini_voice', side_effect=AssertionError('unexpected synthesis')):
            source = st.CACHE / (key+'.wav')
            target = st.CACHE / (approved+'.wav')
            with self.assertRaises(OSError):
                st.render({}, script)
            part = target.with_suffix('.part')
            source.write_bytes(b'')
            with self.assertRaisesRegex(ValueError, 'Incomplete desk recording'):
                st.render({}, script)
            source.write_bytes(recording(samples[:-2]))
            with self.assertRaises(ValueError):
                st.render({}, script)
            self.assertFalse(target.exists())
            self.assertFalse(part.exists())
            source.write_bytes(recording(b'CD' * st.SAMPLE_RATE))
            with self.assertRaises(ValueError):
                st.render({}, script)
            self.assertFalse(target.exists())
            source.write_bytes(recording(samples+b'EXTRA!'))
            take = st.render({'title':'Story'}, script)
            self.assertEqual(take, {'id':approved, 'title':'Story', 'duration':1})
            self.assertEqual(target.read_bytes(), recording(samples))
            self.assertFalse(part.exists())
            source.unlink()
            self.assertEqual(st.render({}, script)['id'], approved)
            target.write_bytes(recording(samples+b'EXTRA!'))
            with self.assertRaises(ValueError):
                st.render({}, script)

    def test_unedited_feature_retired(self):
        self.assertTrue(st.withdrawn_playlist({'tracks':[{'id':'f2451445f13107508028a449d4e51fddc6808a34b40d21bff9e3cb40ffe1e858'}]}))
        self.assertFalse(st.withdrawn_playlist({'tracks':[{'id':'675a842613ce471081cb62b66322f6f727328e74cc8ccbab9b35235afb9dd477'}]}))
