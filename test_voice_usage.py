import base64
import io
import json
import wave
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

import station


class VoiceUsage(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(station, 'CACHE', Path(directory)))
        self.enterContext(patch.object(station, 'VOICE_USAGE', {key: Counter() for key in station.VOICE_USAGE}))
        self.enterContext(patch.object(station, 'gemini_key', return_value='synthetic-test-key'))
        self.open = self.enterContext(patch.object(station, 'build_opener')).return_value.open

    def test_payment_failure_stops_before_fallback(self):
        self.open.side_effect = HTTPError('https://example.test/', 402, 'Payment required', {}, None)
        with patch.object(station.time, 'sleep') as sleep, self.assertRaises(station.VoicePaymentRequired):
            station.render({}, 'Synthetic test.')
        self.open.assert_called_once()
        sleep.assert_not_called()
        self.assertEqual(station.voice_usage()['requests'], {station.GEMINI_MODEL: 1})
        self.assertEqual(station.voice_usage()['httpErrors'], {'402': 1})
        self.assertEqual(station.voice_usage()['returnedAudioSeconds'], {})

    def test_optional_programme_does_not_swallow_a_payment_failure(self):
        self.open.side_effect = HTTPError('https://example.test/', 402, 'Payment required', {}, None)
        with self.assertRaises(station.VoicePaymentRequired):
            station.alternative_links({'song': 'Test title', 'style': 'test style', 'artist': 'Test artist'})
        self.open.assert_called_once()

    def audio_response(self):
        audio = io.BytesIO()
        with wave.open(audio, 'wb') as wav:
            wav.setparams((1, 2, station.SAMPLE_RATE, 0, 'NONE', 'not compressed'))
            wav.writeframes(bytes(station.SAMPLE_RATE * 2))
        data = base64.b64encode(audio.getvalue()).decode()
        response = json.dumps({'steps': [{'type': 'model_output', 'content': [{'type': 'audio', 'data': data}]}]})
        return io.BytesIO(response.encode())

    def test_identical_clip_reuses_audio_without_another_request(self):
        with self.audio_response() as response_stream:
            self.open.return_value = response_stream
            first = station.render({}, 'Same synthetic test.')
        self.assertEqual(first, station.render({}, 'Same synthetic test.'))
        self.open.assert_called_once()
        self.assertEqual(station.voice_usage(), {
            'requests': {station.GEMINI_MODEL: 1},
            'httpErrors': {},
            'returnedClips': {station.GEMINI_MODEL: 1},
            'returnedAudioSeconds': {station.GEMINI_MODEL: 1.0},
            'reused': {'clips': 1},
        })

    def test_transient_http_failure_is_counted_by_model_and_reuses_the_fallback(self):
        with self.audio_response() as response, patch.object(station.time, 'sleep') as sleep:
            self.open.side_effect = [HTTPError('https://example.test/', 503, 'Unavailable', {}, None), response]
            first = station.render({}, 'Synthetic fallback test.')
            self.assertEqual(first, station.render({}, 'Synthetic fallback test.'))
        sleep.assert_called_once()
        self.assertEqual(station.voice_usage(), {
            'requests': {station.GEMINI_MODEL: 1, 'gemini-3.8-flash-lite-tts': 1},
            'httpErrors': {'503': 1},
            'returnedClips': {'gemini-3.8-flash-lite-tts': 1},
            'returnedAudioSeconds': {'gemini-3.8-flash-lite-tts': 1.0},
            'reused': {'clips': 1},
        })
