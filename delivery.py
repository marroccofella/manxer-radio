"""Produce a verified, compressed delivery copy of station speech only.
The newsroom WAV files and edition hashes remain authoritative.
"""
import hashlib
import json
import re
import shutil
import subprocess
import wave
from tempfile import TemporaryDirectory
from pathlib import Path


PCM_BYTES_PER_SECOND=24000*2


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def convert(tool, source, target):
    with wave.open(str(source), 'rb') as w:
        span = w.getnframes() / w.getframerate()
    if not 0 < span <= 180:
        raise ValueError('Invalid speech length')
    flags = [tool, '-hide_banner', '-nostdin', '-v', 'error', '-xerror']
    subprocess.run(flags + ['-y', '-i', str(source), '-map', '0:a:0', '-map_metadata', '-1',
                   '-ac', '1', '-ar', '24000', '-c:a', 'aac', '-b:a', '64k',
                   '-movflags', '+faststart', str(target)], check=True, timeout=20)
    decoded = subprocess.run(flags + ['-i', str(target), '-ac', '1', '-ar', '24000',
                              '-f', 's16le', 'pipe:1'], stdout=subprocess.PIPE, check=True, timeout=20)
    if abs(len(decoded.stdout)/PCM_BYTES_PER_SECOND-span) > .09:
        raise ValueError('AAC timing drift')


def eligible(clip):
    # Only generated speech without a review pinned to the original WAV bytes.
    return bool(clip and clip.get('kind')!='music' and not clip.get('audioUrl')
                and not clip.get('video') and not clip.get('verification'))


def publish(radio, tool, cache=None):
    raw=(radio/'manifest.json').read_bytes()
    manifest=json.loads(raw)
    page=radio.parent/'index.html'
    if page.is_file():
        # station.py embeds the current manifest hash for clients seeing a stale cached manifest.
        pointer=re.search(r"radio/edition-([a-f0-9]{64})[.]json",page.read_text(encoding='utf8'))
        if not pointer or pointer[1]!=digest(raw) or (radio/('edition-'+pointer[1]+'.json')).read_bytes()!=raw:
            raise ValueError('Live edition digest differs from manifest')
    editions = []
    speech = set()
    def add(clip):
        if eligible(clip):
            if not re.fullmatch('[a-f0-9]{64}',clip['id']):
                raise ValueError('Invalid voice id')
            speech.add(clip['id'])
    def collect(document):
        for section in ('tracks','clock','library','cues','jukebox'):
            for track in document.get(section,[]):
                add(track)
                add(track.get('presenterIntro'))
                for link in track.get('alternativeLinks',{}).values():add(link)
                add(track.get('announcementRecap'))
                for reply in track.get('discussion',{}).values():
                    add(reply)
    collect(manifest)
    current=speech.copy()
    if any(not (radio/'audio'/(key+'.wav')).is_file() for key in current):
        raise ValueError('Missing current speech')
    for f in radio.glob('edition-*.json'):
        payload=f.read_bytes()
        edition_id=digest(payload)
        if f.stem!='edition-'+edition_id:
            continue
        doc=json.loads(payload)
        if doc.get('updated',0) >= manifest['updated']-6*3600:
            editions.append(edition_id)
            collect(doc)
    dest=radio/'speech'
    dest.mkdir(exist_ok=True)
    index={}
    with TemporaryDirectory() as scratch:
        folder=Path(scratch)
        if cache:
            cache.mkdir(exist_ok=True,parents=True)
        used=set()
        for key in sorted(speech):
            source=radio/'audio'/(key+'.wav')
            if not source.exists() and key not in current:
                continue
            source_hash=digest(source.read_bytes())
            name='aac64-v1-'+source_hash+'.m4a'
            tmp=folder/name
            saved=cache/name if cache else None
            if saved and saved.is_file() and saved.with_suffix('.sha256').is_file() and (
                    digest(saved.read_bytes())==saved.with_suffix('.sha256').read_text()):
                shutil.copyfile(saved,tmp)
            else:
                convert(tool,source,tmp)
                if saved:
                    shutil.copyfile(tmp,saved)
                    saved.with_suffix('.sha256').write_text(digest(tmp.read_bytes()))
            used.add(name)
            hashed=digest(tmp.read_bytes())
            shutil.copyfile(tmp,dest/(hashed+'.m4a'))
            index[key]=hashed
        if cache:
            for stale in cache.glob('aac64-v1-*.m4a'):
                if stale.name not in used:
                    stale.unlink()
                    stale.with_suffix('.sha256').unlink(missing_ok=True)
    data=dict(run=manifest['run'],updated=manifest['updated'],editions=editions,
              files=sorted(set(index.values())),audio=index)
    (radio/'delivery.json').write_text(json.dumps(data,separators=(',',':')),encoding='utf8')
    print('AAC speech',len(current),'current,',len(index),'including recent editions')


if __name__=='__main__':
    publish(Path('site/radio'),shutil.which('ffmpeg') or 'ffmpeg', Path('audio-cache/encoded'))
