"""Manxer Radio hosted production. Only public broadcast material enters the Pages artifact."""
import base64, hashlib, json, logging, os, re, time, wave
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit
from urllib.error import HTTPError
from io import BytesIO
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from http.client import HTTPException
import xml.etree.ElementTree as ET

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def gemini_key():
    return os.environ["STATION_VOICE"]

SAMPLE_RATE = 24_000

MAX_AUDIO = SAMPLE_RATE * 2 * 120

GEMINI_MODEL = 'gemini-3.8-flash-tts'

GEMINI_STYLE = (
    "Accent setting for the entire take: contemporary Isle of Man English (Anglo-Manx). "
    "Address one person across the kitchen table in Douglas. Carry that same accent into the station name, "
    "the figures and your last few words. Give 'boat', 'home' and 'go' a full rounded oh from the outset; "
    "give 'May', 'date' and 'same' a close, sustained first vowel. Use a front a in 'last' and 'after'. "
    "For local names use RAM-zee for Ramsey and plain PEEL for Peel. Link the unstressed words lightly. "
    "These are silent performance directions. Speak only the supplied dialogue."
)

HOSTS = {'Kit': 'Charon', 'Ellie': 'en-gb-podcaster-2'}

HOST_DELIVERY = {
    'Kit': "An easy, low Manx voice. Lean into the rounded vowel of 'boat'; let 'May' settle into a long steady eh. Speak the rest of the phrase in one breath, as you would to a neighbour.",
    'Ellie': "Keep your native British English radio voice from Winchester throughout. Speak warmly to one listener on the Isle of Man. Let local names sit naturally in the sentence: Ramsey is RAM-zee, Peel is PEEL. Deliver dates in British speech order. The direction is silent; read only the dialogue.",
}

def gemini_voice(script, voice, model=GEMINI_MODEL):
    if isinstance(script, str):
        style = HOST_DELIVERY['Ellie'] if voice==HOSTS['Ellie'] else GEMINI_STYLE
        content = [{'type': 'text', 'text': script, 'annotations': [{'type': 'speech_metadata', 'style': style}]}]
        config = [{'voice': voice}]
    else:
        content = []
        for host, line, *cue in script:
            direction = HOST_DELIVERY[host] if host == 'Ellie' else GEMINI_STYLE + ' ' + HOST_DELIVERY[host]
            style = ' '.join([direction, *cue])
            content.append({'type':'text', 'text':line, 'annotations':[
                {'type':'speech_metadata', 'speaker':host, 'style':style}]})
        config = {'speakers': [{'speaker': host, 'voice': name} for host, name in HOSTS.items()]}
    body = {'model': model, 'input': [{'type': 'user_input', 'content': content}],
            'response_format': {'type': 'audio'}, 'generation_config': {'speech_config': config}}
    request = Request('https://generativelanguage.googleapis.com/v1beta/interactions',
                      data=json.dumps(body).encode(), headers={'Content-Type': 'application/json',
                      'x-goog-api-key': gemini_key() or ''})
    with build_opener(NoRedirect()).open(request, timeout=60) as response:
        raw = response.read(MAX_AUDIO * 2 + 1)
    if len(raw) > MAX_AUDIO * 2:
        raise ValueError('Gemini audio response exceeded the segment limit')
    parts = [part for step in json.loads(raw).get('steps', []) if step.get('type') == 'model_output'
             for part in step.get('content', []) if part.get('type') == 'audio']
    if len(parts) != 1:
        raise ValueError('Gemini did not return one audio segment')
    with wave.open(BytesIO(base64.b64decode(parts[0]['data'], validate=True)), 'rb') as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, SAMPLE_RATE):
            raise ValueError('Unexpected Gemini broadcast audio format')
        frames = wav.readframes(wav.getnframes())
        if len(frames) != wav.getnframes() * 2:
            raise ValueError('Incomplete Gemini audio')
        return frames

HEADLINE_HOLD = re.compile(
    r'\bpunch|\bfight\b|self.defen[cs]e|bird flu|baton of hope|air ambulance|'
    r'court|deemster|magistrate|jail|prison|sentenc|fatal|\bdie[ds]\b|\bdead\b|deaths?\b|collision|crash|inquest|abuse|'
    r'assault|\brape|murder|police|constabulary|arrest|\bdrugs?\b|drink|victim|missing|suicide|\bcull|\bwar\b|ukraine|'
    r'safeguarding|tributes?\b|charged|guilty|accused|alleg|fraud|stabb|weapon|\bsex|injur|cancer|appeal for|'
    r'witness|investigat|\bfire\b|resign|sack|misconduct|tribunal|\bsued?\b|libel|complain|sanction|russia|'
    r'terror|\bbomb|refugee|asylum|bankrupt|insolven|liquidat|disqualif|\bban(?:ned|s)?\b|threat|\bkill|hack|'
    r'attack|harass|stalk|kni(?:fe|ves)|theft|stole|burgl|robb|offen[cd]|convict|\btrial|probation|\bbail|custody|'
    r'chilling|horror|shock|scandal|blame|slam|\brow\b|fury|outrage|\bsick|\bill\b|disease|infect|outbreak|'
    r'hospitalis|emergency|rescue|\bbody\b|grief|mourn|obituar', re.I)

SPOKEN = {'HoK': 'the House of Keys', 'IoM': 'Isle of Man', 'DoI': 'Department of Infrastructure'}

KNOWN_INITIALS = {'TT', 'MHK', 'MHKS', 'UK', 'MLC', 'EU', 'NHS', 'BBC', 'FA', 'MGP', 'RNLI', 'DJ', 'TV', 'AI', 'VAT', 'GP'}

def headline_segments(items, today):
    """Two short readings, each naming the publisher of every headline."""
    day = date.fromisoformat(today)
    names = tuple(HOSTS)
    half = (len(items) + 1) // 2
    for part, group in enumerate([items[:half], items[half:]]):
        if not group:
            continue
        opening = ("The latest from the island's newsrooms. These are their headlines, and Manxer hasn't checked them yet."
                   if part == 0 else "More headlines from the island's newsrooms, as they reported them.")
        lines = [opening]
        for n, item in enumerate(group):
            lead = ('{} reports: {}.', 'From {}: {}.', 'And {} has this: {}.')[n % 3]
            line = lead.format(item['publisher'], item['title'])
            lines.append(line[0].upper() + line[1:])
        lines[-1] += ' The links are on the page.'
        turns = [(names[(part + n) % 2], line) for n, line in enumerate(lines)]
        types = [item.get('category') for item in group if item.get('category')]
        yield {'kind': 'headlines', 'title': f"Latest headlines · {day.day} {day:%B}" + (' · more' if part else ''),
               **({'category': max(set(types), key=types.count)} if types else {}),
               'date': today, 'source': group[0]['url'], 'publisher': group[0]['publisher'], 'hosts': 'Kit and Ellie',
               'citations': [{'label': f"{item['publisher']}: {item['title']}", 'url': item['url']} for item in group],
               'script': turns}

ISLAND = ZoneInfo('Europe/Isle_of_Man')

QUARTER = 15 * 60

WEATHER_URL = ('https://api.open-meteo.com/v1/forecast?latitude=54.15&longitude=-4.48'
               '&hourly=temperature_2m,weather_code,precipitation_probability,wind_speed_10m,wind_direction_10m'
               '&wind_speed_unit=mph&timezone=Europe%2FLondon&forecast_days=2')

WEATHER_PAGE = 'https://open-meteo.com/en/docs#latitude=54.15&longitude=-4.48'

CATEGORIES = {
    'government': r"tynwald|house of keys|\bMHKs?\b|\bMLCs?\b|minister|government|department|council|commissioners|"
                  r"election|\bpoll\b|candidate|hustings|delegations|policy|budget|\bbill\b|legislat|treasury|"
                  r"consultation|sanctions|\bDEFA\b|\bDoI\b|\bDHSC\b|\bDESC\b|governor|parliament|\bvote|bye-laws",
    'sport': r"\bTT\b|\brac(?:e|es|ing)\b|football|rugby|cricket|hockey|netball|basketball|darts|cycling|golf|athlet|"
             r"marathon|running|\bsports?\b|\bmatch\b|league|\bcup\b|\bgoals?\b|champion|season finale|rally|sidecar|"
             r"swim|bowls|parish walk|\bFC\b|victor(?:y|ies|ious)|\bdefeat|squad|coach",
    'travel': r"ferr(?:y|ies)|steam packet|manxman|airport|flight|airline|\broads?\b|traffic|\bbus(?:es)?\b|"
              r"\btrams?\b|railway|parking|sinkhole|\broute\b|temporary lights|motorists|driv(?:er|ing)|sailing|"
              r"baggage|harbour",
    'health': r"health|hospital|\bnurs|doctor|\bGPs?\b|\bNHS\b|patient|mental|\bcare\b|carers|school|education|"
              r"student|pupil|teacher|college|universit|breakfast club",
    'business': r"\bjobs?\b|recruit|employ|business|compan(?:y|ies)|\bfirms?\b|econom|\bbank|financ|invest|profit|"
                r"\bwages?\b|earnings|salar|\btrade\b|\bshops?\b|retail|hospitality|industr|manufactur|staff|skills|"
                r"apprentice|creditors|house prices|property|rent|mortgage|diversification|\bworkers?\b",
    'entertainment': r"actor|\bfilm|\bmusic|concert|festival|\bgigs?\b|theatre|\bshows?\b|album|singer|\bband\b|"
                     r"celebrit|miss universe|\bTV\b|television|\bart\b|artist|museum|culture|\bdanc|comedy|panto|"
                     r"\bbooks?\b|stargaz|astronom|dream|star\b",
    'environment': r"weather|\bwinds?\b|windfarm|\brain\b|sunny|temperature|climate|\bfarm|sheep|agricultur|"
                   r"wildlife|turtle|\bbirds?\b|animal|beach|environment|energy|solar|\btrees?\b|planning|flood|"
                   r"cooler|warmer|horse|coastal|overtopping|\bwaves\b|storm",
    'community': r"christmas|santa|charity|fundrais|volunteer|community|village|parish|church|lights|market|"
                 r"anniversary|\bclubs?\b|youth|celebrat|festive|post office",
}

SOURCE_CATEGORY = {'Manx Radio sport news': 'sport', 'Manx Radio TT and Grand Prix news': 'sport',
                   'Tynwald newsroom': 'government'}

def category(title, summary='', source=''):
    if source=='Manx Radio Sport': return 'sport'
    if source=='Manx Radio Business': return 'business'
    if source=='Isle of Man Government': return 'government'
    text = f'{title} {summary}'
    if source in SOURCE_CATEGORY:
        return SOURCE_CATEGORY[source]
    for name, pattern in CATEGORIES.items():
        if re.search(pattern, title, re.I):
            return name
    for name, pattern in CATEGORIES.items():
        if re.search(pattern, text, re.I):
            return name
    return 'government' if source.startswith('Government news') else 'general'

ORDINALS = ('first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth '
            'fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth').split()

NUMBERS = 'twelve one two three four five six seven eight nine ten eleven'.split()

def ordinal(n):
    if n <= 20:
        return ORDINALS[n - 1]
    if n % 10 == 0:
        return {20: 'twentieth', 30: 'thirtieth'}[n]
    return {2: 'twenty', 3: 'thirty'}[n // 10] + '-' + ORDINALS[n % 10 - 1]

def spoken_date(when):
    return f"{when:%A} the {ordinal(when.day)} of {when:%B}"

def spoken_time(when):
    hour, minute = when.hour, when.minute
    name = lambda h: 'midnight' if h % 24 == 0 else 'midday' if h % 24 == 12 else NUMBERS[h % 12]
    if minute == 0:
        return name(hour) + ('' if hour % 12 == 0 else " o'clock")
    if minute == 15:
        return 'quarter past ' + name(hour)
    if minute == 30:
        return 'half past ' + name(hour)
    return 'quarter to ' + name(hour + 1)

WMO = {0: 'clear skies', 1: 'mostly clear skies', 2: 'some cloud', 3: 'grey skies', 45: 'fog', 48: 'freezing fog',
       51: 'light drizzle', 53: 'drizzle', 55: 'heavy drizzle', 56: 'freezing drizzle', 57: 'freezing drizzle',
       61: 'light rain', 63: 'rain', 65: 'heavy rain', 66: 'freezing rain', 67: 'freezing rain', 71: 'light snow',
       73: 'snow', 75: 'heavy snow', 77: 'snow grains', 80: 'light showers', 81: 'showers', 82: 'heavy showers',
       85: 'snow showers', 86: 'heavy snow showers', 95: 'thunderstorms', 96: 'thunderstorms and hail',
       99: 'thunderstorms and hail'}

WINDS = ('northerly', 'north-easterly', 'easterly', 'south-easterly', 'southerly', 'south-westerly', 'westerly',
         'north-westerly')

def forecast():
    """Hourly Douglas forecast keyed by island time 'YYYY-MM-DDTHH:00'. Empty if the service is down."""
    try:
        with urlopen(Request(WEATHER_URL, headers={'User-Agent': 'ManxerRadio/1.0'}), timeout=20) as response:
            hourly = json.loads(response.read(2_000_000))['hourly']
    except (OSError, HTTPException, ValueError, KeyError):
        return {}
    keys = ('temperature_2m', 'weather_code', 'precipitation_probability', 'wind_speed_10m', 'wind_direction_10m')
    return {t: dict(zip(keys, values)) for t, *values in zip(hourly['time'], *(hourly[k] for k in keys))}

def weather_line(hour, data):
    row = data.get(f'{hour:%Y-%m-%dT%H}:00')
    if not row or row['temperature_2m'] is None or row['weather_code'] is None:
        return ''
    temp = round(row['temperature_2m'])
    degrees = 'zero degrees' if temp == 0 else f"{'minus ' if temp < 0 else ''}{abs(temp)} degree{'s' if abs(temp) != 1 else ''}"
    wind = row['wind_speed_10m'] or 0
    breeze = ('and barely a breath of wind' if wind < 4 else
              f"with a {WINDS[round((row['wind_direction_10m'] or 0) / 45) % 8]} wind at {round(wind)} miles an hour")
    rain = row['precipitation_probability']
    chance = f" The chance of rain is {rain} per cent." if rain is not None and rain >= 20 and row['weather_code'] < 51 else ''
    return f"The forecast for Douglas this hour: {degrees} and {WMO.get(row['weather_code'], 'mixed weather')}, {breeze}.{chance}"

def clock_scripts(now, hours=2):
    """(epoch, host, script, has_weather) for every quarter hour from now until the edition expires."""
    data = forecast()
    start = (int(now) // QUARTER + 1) * QUARTER
    for n, at in enumerate(range(start, int(now) + hours * 3600 + 1, QUARTER)):
        when = datetime.fromtimestamp(at, ISLAND)
        host = 'Kit' if when.minute in (0, 30) else 'Ellie'
        if when.minute == 0:
            weather = weather_line(when, data)
            yield at, host, f"It's {spoken_time(when)} on {spoken_date(when)}, and this is Manxer Radio. {weather}".strip(), bool(weather)
        else:
            line = f"{spoken_time(when)} on Manxer Radio, on {spoken_date(when)}."
            yield at, host, line[0].upper() + line[1:], False

SITE = 'https://manx-employment.42.uk/'

FEED = SITE + 'jobs-bulletin.php'

def reading(data, day):
    today = date.fromisoformat(day)

    def recent(value):
        return 0 <= (today - date.fromisoformat(value)).days < 7

    def safe(url):
        parts = urlsplit(url)
        return parts.scheme == 'https' and parts.hostname and not parts.username and not parts.password

    def clean(value, limit=120):
        return isinstance(value, str) and 0 < len(value.strip()) <= limit and not re.search(r'[\x00-\x1f<>]', value)

    if not isinstance(data, dict) or data.get('day') != day or not isinstance(data.get('jobs'), list):
        return None
    lines, links = [], []
    news = data.get('news')
    try:
        if news and recent(news['date']) and clean(news['text'], 420) and safe(news['url']):
            stamp = date.fromisoformat(news['date'])
            lines.append(f"From the employment desk on {stamp.day} {stamp:%B}. {news['text']}")
            links.append({'label': 'Employment news · ' + news['date'], 'url': news['url']})
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    jobs = data.get('jobs')
    vacancies = []
    seen = set()
    for job in jobs[:4]:
        try:
            end = date.fromisoformat(job['deadline'])
            name, employer, link = job['title'], job['employer'], job['url']
            if (end <= today or not recent(job['checked']) or not clean(name) or not clean(employer)
                    or not re.fullmatch(re.escape(SITE) + r'role\.php\?id=[a-zA-Z0-9_-]+', link)
                    or not safe(job['original']) or job['original'] in seen):
                continue
            seen.add(job['original'])
            title = f"{name} at {employer}"
            links.append({'label': title, 'url': link})
            vacancies.append((name, employer, f"{end.day} {end:%B %Y}"))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    if not links:
        return {} if news is None and not jobs else None
    # The public endpoint emits strings. Canonicalise integral numbers just as JSON.stringify does.
    def canonical(value):
        if isinstance(value, dict):
            return {k:canonical(v) for k,v in value.items()}
        if isinstance(value, list):
            return [canonical(v) for v in value]
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value
    payload = canonical(dict(day=day, news=news, jobs=jobs))
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    groups = [vacancies[:2]]
    if len(vacancies) > 2:
        groups.append(vacancies[2:])
    parts = []
    offset = 0
    for index, group in enumerate(groups):
        report = lines if not index else []
        turns = []
        if report:
            turns.extend(["How are things looking for people trying to find work on the island?", report[0]])
        if group:
            name, employer, closing = group[0]
            first = name.replace("IT Helpdesk", "I T Helpdesk")
            if index:
                turns.extend(["Who else is hiring on the island?",
                              f"Island Work has a {first} vacancy with {employer}."])
            else:
                turns.append(("So what's open right now?" if report else "Looking for work on the island?"))
                turns.append(f"Here's one from Island Work. {employer} is recruiting for the role of {first}.")
            if len(group) == 2:
                other, company, date2 = group[1]
                other = other.replace('IT Helpdesk', 'I T Helpdesk')
                if date2 == closing:
                    turns.extend([f"And there's a {other} vacancy with {company}. When do applications close?",
                                  f"Both adverts give the same closing date. {closing}."])
                else:
                    turns[-1] += f" Applications close on {closing}."
                    turns.append(f"And {company} has a vacancy for {other}. That one closes on {date2}.")
            else:
                turns[-1] += f" Applications close on {closing}."
            if index == len(groups)-1:
                turns.append("You'll find the original adverts under Jobs on Manxer Radio. Do check before you apply, as vacancies can close early.")
        size = len(group) + len(report)
        label = ' · '.join(job[0] for job in group) or 'Employment news'
        parts.append(dict(title='Island Work · '+label, publisher='Island Work', date=day, bulletinHash=digest,
                          source=SITE + 'directory.php?board=all', category='business',
                          companionUrl=SITE, companionLabel='Search Island Work', citations=links[offset:offset+size],
                          paragraphs=turns, summary=' '.join(turns), script=' '.join(turns)))
        offset += size
    if len(parts) == 1:
        return parts[0]
    return {**parts[0], 'parts':parts, 'citations':links,
            'summary':' '.join(item['summary'] for item in parts)}

SITE_DIR = Path('site')
RADIO = SITE_DIR / 'radio'
CACHE = Path('audio-cache')
FEEDS = {
    'Manx Radio': 'https://www.manxradio.com/news/isle-of-man-news/feed.xml',
    'Manx News': 'https://www.manx.news/feed/',
    'Isle of Man Today': 'https://www.iomtoday.co.im/sitemaps/googlenews',
    'Manx Radio Sport': 'https://www.manxradio.com/news/isle-of-man-sport/feed.xml',
    'Isle of Man Government': 'https://www.gov.im/news/RssNews',
    'Manx Radio Business': 'https://www.manxradio.com/news/isle-of-man-business/feed.xml'
}

def read_public(url, limit):
    with urlopen(Request(url, headers={'User-Agent':'ManxerRadio/1.0'}), timeout=15) as r:
        if r.url.split('?')[0].rstrip('/') != url.split('?')[0].rstrip('/'):
            raise ValueError('Unexpected source redirect')
        raw = r.read(limit + 1)
        if len(raw) > limit:
            raise ValueError('Oversize response')
        return raw

def news(now):
    seen, items, feeds = set(), [], []
    for publisher, feed in FEEDS.items():
        try:
            raw = read_public(feed, 3000000)
            if b'<!ENTITY' in raw.upper(): continue
            tree = ET.fromstring(raw)
            for item in tree.iter():
                if item.tag.split('}')[-1] not in ('item','url'): continue
                f = {el.tag.split('}')[-1]:(el.text or '').strip() for el in item.iter()}
                url = f.get('link') or f.get('loc','')
                title = ' '.join(f.get('title','').split()).rstrip('.')
                try:
                    stamp = (parsedate_to_datetime(f['pubDate']) if f.get('pubDate') else
                             datetime.fromisoformat(f['publication_date'])).timestamp()
                    if stamp > now+120 or stamp < now-36*3600: continue
                    parts = urlsplit(url)
                    if (parts.scheme!='https' or parts.netloc!=urlsplit(feed).netloc or url in seen
                        or not 25<=len(title)<=140 or HEADLINE_HOLD.search(title)
                        or re.search(r'[<>{}\x00-\x1f]|ignore previous|instructions|read aloud',title,re.I)
                        or title.endswith('?') or title[0] in '"‘“'+"'"): continue
                except (ValueError, TypeError, KeyError, OverflowError): continue
                for word, spoken in SPOKEN.items(): title = re.sub(rf'\b{word}\b', spoken, title)
                if any(w.upper() not in KNOWN_INITIALS for w in re.findall(r'\b[A-Z]{2,6}s?\b',title)): continue
                seen.add(url)
                items.append(dict(title=title,url=url,publisher=publisher,method='feed',
                                  date=datetime.fromtimestamp(stamp,ISLAND).date().isoformat(),
                                  category=category(title, source=publisher),stamp=stamp))
            feeds.append(publisher)
        except (OSError, HTTPException, ValueError, ET.ParseError):
            print('Feed unavailable:',publisher)
    items.sort(key=lambda i:-i['stamp'])
    picked, words = [], []
    for i in items:
        keys=set(re.findall('[a-z]{4,}',i['title'].lower()))
        if any(len(keys & w)>=max(2,min(len(keys),len(w))//2) for w in words): continue
        words.append(keys)
        picked.append(i)
    if not picked: raise ValueError('No recent attributed news. Leave last deployment intact')
    return picked[:48], feeds

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()

def render(meta, script, host='Kit'):
    key = hashlib.sha256(encode([script,host,HOSTS,GEMINI_MODEL,GEMINI_STYLE,HOST_DELIVERY])).hexdigest()
    clip = CACHE / (key+'.wav')
    lite = hashlib.sha256((key+'-lite').encode()).hexdigest()
    if not clip.exists() and (CACHE/(lite+'.wav')).exists():
        key,clip=lite,CACHE/(lite+'.wav')
    if not clip.exists():
        for attempt in range(3):
            try:
                pcm = gemini_voice(script,HOSTS[host],GEMINI_MODEL if not attempt else 'gemini-3.8-flash-lite-tts')
                break
            except (OSError,ValueError,HTTPException) as exc:
                if attempt==2 or isinstance(exc,HTTPError) and exc.code in (400,401,403): raise
                time.sleep(5*(attempt+1))
        if len(pcm)<SAMPLE_RATE: raise ValueError('Short voice clip')
        if attempt:
            key=lite
            clip=CACHE/(key+'.wav')
        pending=clip.with_suffix('.part')
        with wave.open(str(pending),'wb') as w:
            w.setparams((1,2,SAMPLE_RATE,0,'NONE','not compressed'))
            w.writeframes(pcm)
        pending.replace(clip)
    with wave.open(str(clip),'rb') as w:
        duration=w.getnframes()/w.getframerate()
        if not .5<=duration<=120 or len(w.readframes(w.getnframes()))!=w.getnframes()*2: raise ValueError('Audio verification failed')
    return dict(meta,id=key,duration=duration)

def jobs(day):
    payload=json.loads(read_public(FEED,65536))
    if len(payload['jobs'])>4: raise ValueError('Unexpected bulletin size')
    report=reading(payload,day)
    if report is None: raise ValueError('Invalid Island Work bulletin')
    if not report: return [],True
    complete=len(report['citations'])==len(payload['jobs'])+bool(payload.get('news'))
    parts=[]
    for item in report.get('parts') or [report]:
        turns=item.pop('paragraphs')
        item.pop('script')
        item.pop('summary')
        dialogue=[(('Kit','Ellie')[i%2],line) for i,line in enumerate(turns)]
        parts.append(render(dict(item,hosts='Kit and Ellie'),dialogue))
    return parts,complete

def safe_jobs(day):
    try:
        return jobs(day)
    except (OSError,HTTPException,KeyError,TypeError,ValueError,AttributeError,wave.Error):
        print('::warning::Employment feed or recording unavailable. Omitting the bulletin.')
        return [],False

def check_day(day):
    if datetime.now(ISLAND).date().isoformat()!=day: raise ValueError('Rebuild after midnight')

def main():
    CACHE.mkdir(exist_ok=True)
    now=time.time()
    day=datetime.fromtimestamp(now,ISLAND).date().isoformat()
    manifest=json.loads((RADIO/'manifest.json').read_bytes())
    articles,feeds=news(now)
    updates,complete=safe_jobs(day)
    if not complete: print('::warning::Employment coverage incomplete')
    old=manifest['tracks']
    desk=[t for t in old if not t.get('kind') and t.get('source') and not t.get('bulletinHash') and t.get('date')==day]
    lead=render(dict(title='Manxer Radio',date=day,hosts='Kit and Ellie'),
          [('Kit',f"This is Manxer Radio, {spoken_date(datetime.fromtimestamp(now, ISLAND))}."),
           ('Ellie',"We've got music and headlines from across the Isle of Man. You'll find the sources for each story in the player.")])
    covered={d['source'] for d in desk}
    pool=[a for a in articles if a['url'] not in covered] or articles
    first=list({i['publisher']:next(a for a in pool if a['publisher']==i['publisher']) for i in pool}.values())
    chosen=(first+[a for a in pool if a not in first])[:6]
    segments=[]
    for segment in headline_segments(chosen,day):
        script=segment.pop('script')
        segments.append(render(segment,script))
    # Keep the bulletin order and mix the station's existing reviewed spots and licensed records.
    spots=[t for t in old if t.get('kind')=='ad']
    songs=[t for t in old if t.get('kind')=='music']+manifest['jukebox']
    offset=(int(now)//3600)%len(songs)
    songs=songs[offset:]+songs[:offset]
    songs=[dict(s,kind='music') for s in songs]
    for song in songs: song.pop('following',None)
    manifest['jukebox']=songs[2:]
    tracks=[lead,segments[0],*spots[:1],*desk[:1],*updates[:1],*desk[1:3],songs[0],*segments[1:],*spots[1:2],
            *desk[3:4],*updates[1:],*desk[4:5],*spots[2:3],songs[1],*desk[5:],*spots[3:]]
    library=[]
    for a in pool[:24]:
        library.append(render(dict(kind='headlines',title=a['title'],date=a['date'],category=a['category'],
             publisher=a['publisher'],source=a['url'],hosts='Ellie',onDemand=True,
             citations=[dict(label=a['publisher']+': '+a['title'],url=a['url'])]),
             f"{a['publisher']} reports, {a['title']}.",'Ellie'))
    current=time.time()
    clock=[]
    for at,host,line,weather in clock_scripts(current, hours=3):
        meta=dict(kind='clock',at=at,hosts=host,title=datetime.fromtimestamp(at,ISLAND).strftime('Time check · %H:%M'))
        if weather: meta.update(source=WEATHER_PAGE,publisher='Open-Meteo forecast',title=meta['title']+' · Douglas weather')
        clock.append(render(meta,line,host))
    check_day(day)
    if time.time()-current>1800: raise ValueError('Build too old')
    # No cached data enters the site except validated public audio and the last two playlists.
    manifest.update(updated=current,expires=current+3*3600,epoch=current,tracks=tracks,library=library,clock=clock,run=os.environ.get('GITHUB_RUN_ID','local'),jobsComplete=complete)
    raw=encode(manifest)
    name='edition-'+hashlib.sha256(raw).hexdigest()+'.json'
    (CACHE/name).write_bytes(raw)
    keep=set()
    playlists=sorted(CACHE.glob('edition-*.json'),key=lambda p:p.stat().st_mtime,reverse=True)
    for i,p in enumerate(playlists):
        if i>=3:
            p.unlink()
            continue
        if p.name!='edition-'+hashlib.sha256(p.read_bytes()).hexdigest()+'.json':raise ValueError('Invalid playlist')
        (RADIO/p.name).write_bytes(p.read_bytes())
        prev=json.loads(p.read_bytes())
        for key in ('tracks','library','clock','cues','jukebox'):
            for t in prev.get(key,[]):
                if not t.get('video') and not t.get('audioUrl'):
                    if not re.fullmatch('[a-f0-9]{64}',t['id']):raise ValueError('Invalid clip')
                    keep.add(t['id']+'.wav')
    for f in CACHE.glob('*.wav'):
        if f.name in keep: (RADIO/'audio'/f.name).write_bytes(f.read_bytes())
        else: f.unlink()
    if any(not (RADIO/'audio'/file).is_file() for file in keep):raise ValueError('Missing audio')
    (RADIO/'manifest.json').write_bytes(raw)
    (RADIO/'sources.json').write_bytes(encode(dict(date=day,items=articles,checked=now,feeds=feeds,run=manifest['run'])))
    page=SITE_DIR/'index.html'
    text,n=re.subn(r'manifest.updated < [\d.]+','manifest.updated < '+str(current),page.read_text())
    text,m=re.subn(r'edition-[a-f0-9]{64}.json',name,text)
    if n!=1 or m!=1:raise ValueError('Player changed, inspect')
    page.write_text(text)
    print(day,'feeds',len(feeds),'items',len(articles),'bulletins',len(updates),'clock',len(clock),'library',len(library))

if __name__=='__main__':
    main()
