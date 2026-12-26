import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import delivery


class DeliveryTest(unittest.TestCase):
    def test_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"radio"
            root.mkdir()
            (root/'audio').mkdir()
            first='a'*64
            second='b'*64
            def playlist(ids,t):
                return dict(tracks=[dict(id=k) for k in ids],run=1,updated=t)
            def store(doc):
                (root/'manifest.json').write_text(json.dumps(doc))
            def enc(tool,source,target):
                target.write_bytes(b'compressed')
            for k in (first,second):
                (root/'audio'/(k+'.wav')).write_bytes(k.encode())
            doc=playlist([first],50000)
            doc['tracks'].extend([dict(id='skip',verification={'recordingSha256':'pinned'}),
                                 dict(id='music',kind='music'),dict(id='external',audioUrl='external')])
            store(doc)
            old=json.dumps(playlist([second],1)).encode()
            (root/('edition-'+delivery.digest(old)+'.json')).write_bytes(old)
            with patch.object(delivery,'convert',side_effect=enc) as encode:
                for _ in range(2):
                    delivery.publish(root,'fixture',root/'cache')
                    index=json.loads((root/'delivery.json').read_bytes())
                    self.assertEqual(list(index['audio']),[first])
                    self.assertEqual(index['editions'],[])
                self.assertEqual(encode.call_count,1)
                next((root/'cache').glob('*.sha256')).write_text('bad')
                recent=json.dumps(playlist([second],49000)).encode()
                path=root/('edition-'+delivery.digest(recent)+'.json')
                path.write_bytes(recent)
                delivery.publish(root,'fixture',root/'cache')
                self.assertEqual(encode.call_count,3)
                self.assertIn(second,json.loads((root/'delivery.json').read_bytes())['audio'])
                page=root.parent/'index.html'
                page.write_text('radio/'+path.name)
                with self.assertRaisesRegex(ValueError,'digest differs'):
                    delivery.publish(root,'fixture')
                page.unlink()
                path.unlink()
                store(playlist([],60000))
                delivery.publish(root,'fixture')
                self.assertEqual(json.loads((root/'delivery.json').read_bytes())['files'],[])
                store(playlist(['c'*64],70000))
                with self.assertRaisesRegex(ValueError,"Missing current speech"):
                    delivery.publish(root,'fixture')
