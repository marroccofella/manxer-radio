import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import wave
import station as st


class TopicDelivery(TestCase):
    def test_clean_break(self):
        group=list(st.headline_segments([
            dict(title=t,publisher='Daily',url='https://example.org/'+str(i),date='2026-12-27')
            for i,t in enumerate(['First report','Second report'])],'2026-12-27'))[0]
        self.assertEqual(group['topicBreaks'],[2])
        with TemporaryDirectory() as temp, patch.object(st,'CACHE',Path(temp)), patch.object(
            st,'gemini_voice',return_value=b'AB'*24000) as voice:
            clip=st.render_topics({},group['script'],group['topicBreaks'])
            self.assertEqual(voice.call_count,2)
            self.assertEqual(clip['duration'],2.72)
            with wave.open(str(Path(temp)/(clip['id']+'.wav'))) as wav:
                self.assertEqual(wav.readframes(99999),b'AB'*24000+bytes(34560)+b'AB'*24000)
            self.assertEqual(clip,st.render_topics({},group['script'],group['topicBreaks']))
            self.assertEqual(voice.call_count,2)

    def test_station_edit(self):
        edit=st.station_edit('music','George Street Shuffle',{})
        path=Path(__file__).with_name(Path(edit['audioUrl']).name)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),st.HARBOUR_SHA)
        self.assertTrue(edit['original'])
        with patch.object(st,'render',side_effect=lambda meta,*args:meta):
            links=st.alternative_links(edit)
        for key in ('background','unavailable'):
            script=links[key]['lines'][0]
            for word in ('Harbour Lights','piano pop','Try original'):self.assertIn(word,script)
            self.assertEqual('background' in script,key=='background')

    def test_briefing(self):
        alerts=[r for r in st.released_briefing('2026-12-27') if r.get('shortRepeats')]
        self.assertGreaterEqual(len(alerts),4)
        for r in alerts:
            self.assertTrue(r['recapCopy'])
            self.assertEqual(r['announcement']['gapMinutes'],30)
            self.assertLess(len(r['recapCopy']),300)

    def test_jukebox_delivery(self):
        import delivery
        import json
        tracks=[dict(video='video',kind='music',alternativeLinks={
            'background':dict(id='a'*64,kind='link'),
            'unavailable':dict(id='b'*64,kind='link')})]
        keys={x['id'] for song in tracks for x in st.alternative_takes(song)}
        self.assertEqual(keys,{'a'*64,'b'*64})
        with TemporaryDirectory() as temp, patch.object(delivery,'convert',
                side_effect=lambda _,src,dst:dst.write_bytes(src.read_bytes())):
            radio=Path(temp)/'radio'
            (radio/'audio').mkdir(parents=True)
            for key in keys:(radio/'audio'/(key+'.wav')).write_bytes(key.encode())
            (radio/'manifest.json').write_text(json.dumps(dict(updated=1,run='mock',jukebox=tracks)))
            delivery.publish(radio,None)
            self.assertEqual(set(json.loads((radio/'delivery.json').read_bytes())['audio']),keys)

    def test_single_backup(self):
        for key,_,backup,_ in st.MUSIC:
            self.assertTrue(st.station_edit(key,backup,{backup:dict(song=backup)}),key)
