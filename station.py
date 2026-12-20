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

def headline_segments(items, today, hour=0):
    """Two short readings, each naming the publisher of every headline."""
    day = date.fromisoformat(today)
    names = tuple(HOSTS)
    half = (len(items) + 1) // 2
    for part, group in enumerate([items[:half], items[half:]]):
        if not group:
            continue
        opening = (("The latest from the island's newsrooms. These are their headlines, and Manxer hasn't checked them yet.",
                    "Here's what the island's newsrooms are reporting. We're still checking these headlines.",
                    "A look at the local headlines. These reports await independent checks by Manxer.",
                    "From the island press, these are reports we haven't independently confirmed.",
                    "Across the newsrooms now. We're bringing you their headlines, pending our own checks.",
                    "Some headlines from around the island, still to be verified by our desk.")[hour%6]
                   if part==0 else
                   ("Back to the local papers and broadcasters.", "What else is making the news?",
                    "Elsewhere on the island today.", "A little more from the island press.",
                    "And these reports have caught our attention.", "Another look at the headlines.")[hour%6])
        lines=[opening]
        frames=('{} reports: {}.', 'From {}: {}.', '{} has this headline. {}.', 'In the news at {}. {}.',
                'According to {}, {}.', 'Also from the island, {} reports. {}.', 'Here’s one from {}. {}.',
                'This from {}. {}.')
        for n,item in enumerate(group):
            line=frames[(hour+part*half+n)%len(frames)].format(item['publisher'],item['title'])
            lines.append(line[0].upper()+line[1:])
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
            line = (f"{spoken_time(when)} on Manxer Radio.",
                    f"Here on the Isle of Man, it’s {spoken_time(when)}.",
                    f"Your island time check. {spoken_time(when)}.",
                    f"It’s {spoken_time(when)} this {when:%A}.",
                    f"Manxer Radio, at {spoken_time(when)}.")[(at//QUARTER)%5]
            yield at, host, line[0].upper() + line[1:], False


SOLEMN = re.compile(r'\bcourt|fatal|collision|inquest|abuse|assault|witness appeal|bird flu|\bdie[ds]\b|\bdeaths?\b|'
                    r'killed|funeral|tributes?\b|missing|\bcrash|injur|victim|\brape|murder|\bdrugs?\b|sentenc|jail|'
                    r'prison|suicide|safeguarding|\bwar\b|ukraine|\bcull|poverty|homeless|food ?bank|cancer|arrest', re.I)
SITE = 'https://manx-employment.42.uk/'
DATA = SITE + 'api.php?resource=dataset'
TOPICS = {
    'education': r'\b(?:school\w*|education|teaching|lecturer|pupils?|college|students?|teacher\w*)\b',
    'energy': r'\b(?:electricity|power systems|utilities|energy|gas|tariffs?|heating)\b',
    'health': r'\b(?:hospital\w*|healthcare|health service|manx care|nurs\w+|care practitioner|support worker|autism)\b',
    'transport': r'\b(?:airport|aviation|ronaldsway|transport|airline|flights?|runway)\b',
    'farming': r'\b(?:creamery|farms?|farmers?|farming|agriculture|dairy|cheese\w*)\b',
    'environment': r'\b(?:environment\w*|biodiversity|wildlife|conservation|recycling|climate)\b',
    'technology': r'\b(?:software|cyber\w*|digital|helpdesk|technology|data protection|information governance)\b',
    'finance': r'\b(?:treasury|finance|financial|investment|banking|taxation|budget|accounts?)\b',
    'local government': r'\b(?:commissioners?|council|town hall|local government|local authority)\b',
    'culture': r'\b(?:museum|theatre|heritage|art|artist\w*|gallery|arts|exhibition)\b',
    'law': r'\b(?:paralegal|lawyer|legal|solicitor\w*)\b',
}
def topics(text):
    return {k for k,v in TOPICS.items() if re.search(v,text,re.I)}


def pool(data,day):
    today=date.fromisoformat(day)
    def recent(value):
        return 0 <= (today-date.fromisoformat(value)).days < 7
    def safe(link):
        parsed=urlsplit(link)
        return parsed.scheme=='https' and parsed.hostname and not parsed.username and not parsed.password
    def text(value,size=120):
        return isinstance(value,str) and 0<len(value.strip())<=size and not re.search(r'[\x00-\x1f<>]',value)
    if not isinstance(data.get('roles'),list):
        raise ValueError('Vacancy data unavailable')
    result={}
    for role in data['roles']:
        try:
            checked=role['verified'][:10]
            deadline=role['deadline'][:10]
            title=role['title']
            employer=role['organisation']
            pay=role['pay']['text'] or ''
            hours=role.get('commitment') or ''
            link=role['applicationUrl']
            if (role['status']!='open' or (role.get('applicationStatus') or 'open')!='open'
                or role['sector']=='Board & tribunal' or not recent(checked)
                or date.fromisoformat(deadline)<=today or not safe(link)
                or re.search(r'ignore previous|instructions|read aloud|[{}]',title+' '+employer,re.I)
                or not text(title) or not text(employer) or not isinstance(hours,str)
                or not isinstance(pay,str) or re.search(r'\b(?:volunteer\w*|voluntary|unpaid)\b',title+' '+pay,re.I)
                or not re.fullmatch(r'[a-zA-Z0-9_-]+',role['id'])):
                continue
            url=SITE+'role.php?id='+role['id']
            result.setdefault(link,dict(title=title,employer=employer,checked=checked,deadline=deadline,
                                        pay=pay,hours=hours,url=url,original=link))
        except (TypeError,KeyError,ValueError,AttributeError):
            continue
    news=None
    try:
        report=data['meta']['jobsNews']
        if recent(report['date']) and text(report['text'],420) and safe(report['url']) and not re.search(r'ignore previous|instructions|read aloud|[{}]',report['text'],re.I):
            news={k:report[k] for k in ('date','text','url')}
    except (TypeError,KeyError,ValueError,AttributeError):
        pass
    return dict(day=day,news=news,jobs=sorted(result.values(),key=lambda j:j['url']))


def select(data,stories,state,hour):
    # Prefer the least recently aired tier, then the closest topic and nearest deadline.
    history=state.get('vacancies',{})
    last=history.get('aired',{})
    rows=data['jobs']
    current=history.get('hour')==hour
    by_url={r['url']:r for r in rows}
    frozen=[u for u in history.get('order',[]) if u in by_url] if current else []
    available=[r for r in rows if r['url'] not in frozen]
    chosen=[by_url[u] for u in frozen]
    anchors=[(s['source'],topics(s['title']) or topics(s.get('summary',''))) for s in stories
             if s.get('source') and not SOLEMN.search(s['title']+' '+s.get('summary',''))]
    def fields(r):
        # A department's long formal name is not necessarily the job's discipline.
        primary=topics(r['title'])
        return primary or (topics(r['employer']) if not r['employer'].startswith('Department of') else set())
    disciplines={r['url']:fields(r) for r in rows}
    def rank(r):
        relevant=[u for u,t in anchors if disciplines[r['url']]&t]
        topical=any(u not in already for u in relevant) and len(chosen)<2
        return (last.get(r['url'],-1),not topical,any(j['employer']==r['employer'] for j in chosen),
                r['deadline'],hashlib.sha256((str(hour)+r['url']).encode()).hexdigest())
    while available and len(chosen)<4:
        already={u for u,t in anchors if any(disciplines[j['url']]&t for j in chosen)}
        pick=min(available,key=rank)
        chosen.append(pick)
        available.remove(pick)
    # Try two separate story links before filling the second vacancy of each break.
    pairs=[]
    if not current:
        used=set()
        for url,ts in anchors:
            match=next(((r,sorted(disciplines[r['url']]&ts)[0]) for r in chosen if r['url'] not in used and disciplines[r['url']]&ts),None)
            if match:
                used.add(match[0]['url'])
                pairs.append((url,match[1],match[0]))
                if len(pairs)==(len(chosen)+1)//2:break
        others=[r for r in chosen if r['url'] not in used]
        ordered=[]
        for url,topic,r in pairs:
            ordered.append(r)
            if others: ordered.append(others.pop(0))
        chosen=ordered+others
        if len(pairs)==1 and len(chosen)>2 and pairs[0][0]==stories[-1].get('source'):
            chosen=chosen[1:3]+[chosen[0]]+chosen[3:]
    anchors_by_role={r['url']:(url,topic) for url,topic,r in pairs}
    if current:
        anchors_by_role={k:v for k,v in history.get('anchors',{}).items()
                         if k in by_url and any(v[0]==u and v[1] in t for u,t in anchors)}
    played={r['url']:last[r['url']] for r in rows if r['url'] in last}
    played.update({r['url']:hour for r in chosen})
    news=data['news']
    last_news=history.get('newsHour',-100)
    if news and history.get('newsUrl')==news['url'] and 0<hour-last_news<6:
        news=None
    state['vacancies']=dict(hour=hour,order=[r['url'] for r in chosen],aired=played,anchors=anchors_by_role,
                            newsHour=hour if news else last_news,
                            newsUrl=news['url'] if news else history.get('newsUrl'))
    return dict(day=data['day'],news=news,jobs=chosen),anchors_by_role

def reading(data, day, *, hour=0, anchors=None):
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
        variant = (hour*2 + index) % 16
        if report:
            turns.extend([("What do the latest local employment figures tell us?",
                           "How does the picture look for island jobseekers?",
                           "What’s the latest from the employment desk?",
                           "Before the vacancies, what’s the news on work?")[(hour//6)%4],report[0]])
        if group:
            openings = ("What’s open on the island?", "Who’s recruiting this week?",
                        "Let’s take a look at the vacancies.", "Any more openings to pass on?",
                        "Where could people apply today?", "What else has come in from Island Work?",
                        "A change of career on your mind?", "Which employers are looking for people?",
                        "A couple of dates for your diary if you’re job hunting.", "What’s caught your eye on the jobs board?",
                        "What have we got for people looking for work?", "Let’s check those closing dates.",
                        "Where are the opportunities this week?", "Time for another look at the vacancies.",
                        "Who’s looking for staff?", "Over to the jobs desk for a moment.")
            name, employer, closing = group[0]
            first = name.replace("IT Helpdesk","I T Helpdesk")
            turns.append(openings[variant])
            forms = (f"{employer} is recruiting for the role of {first}.",f"At {employer}, the vacancy is for {first}.",
                     f"There’s an opening with {employer}. The job title is {first}.",
                     f"Here’s an opening for {first}. That’s with {employer}.")
            turns.append(forms[(hour+index)%4])
            if len(group)==2:
                other,company,date2=group[1]
                other=other.replace("IT Helpdesk","I T Helpdesk")
                reply=(f"And {company} is looking to fill the role of {other}.",
                       f"Another listing is for {other}, with {company}.",
                       f"Over at {company}, there’s a post for {other}.",
                       f"Island Work also lists {other} at {company}.")[(hour//2+index)%4]
                if date2==closing:
                    turns.extend([reply, f"Both have the same closing date, {closing}."])
                else:
                    turns[-1]+=f" The closing date is {closing}."
                    turns.append(reply+f" Applications close on {date2}.")
            else:
                turns[-1]+=f" Applications close on {closing}."
            if index==len(groups)-1:
                turns.append(("The original adverts are under Jobs on Manxer Radio. Do check for early closure.",
                              "Open the Jobs tab for the employer links and application details.",
                              "You’ll find those closing dates and the adverts together under Jobs.",
                              "The Jobs tab takes you through to each employer. Vacancies can close early.",
                              "For hours and pay where they’re listed, have a look under Jobs.",
                              "Before applying, check the original listing. We’ve linked it in the Jobs tab.",
                              "All the application links are on our Jobs page, courtesy of Island Work.",
                              "That’s from Island Work. The original adverts are a tap away under Jobs.")[hour%8])
        size = len(group) + len(report)
        label = ' · '.join(job[0] for job in group) or 'Employment news'
        parts.append(dict(title='Island Work · '+label, publisher='Island Work', date=day, bulletinHash=digest,
                          source=SITE + 'directory.php?board=all', category='business',
                          companionUrl=SITE, companionLabel='Search Island Work', citations=links[offset:offset+size],
                          paragraphs=turns, summary=' '.join(turns), script=' '.join(turns)))
        if group and anchors is not None:
            anchor=anchors.get(jobs[index*2]['url'])
            if anchor:
                parts[-1].update(anchor=anchor,slot=hour)
        offset += size
    if len(parts) == 1:
        return parts[0]
    return {**parts[0], 'parts':parts, 'citations':links,
            'summary':' '.join(item['summary'] for item in parts)}


def weave(stories, bulletin):
    """Place both exchanges in the news, retaining the order used by the Jobs player."""
    if not bulletin:
        return stories
    parts = bulletin.get('parts') or [bulletin]
    rows = list(stories)
    # Anchor to a checked report when relevant. Never attribute the listings to that report.
    anchors = [n for n, story in enumerate(rows) if n and not story.get('kind')]
    if not anchors:
        anchors = list(range(1, len(rows)))
    def position(part):
        url=(part.get('anchor') or [None])[0]
        return next((n for n in anchors if url and rows[n].get('source')==url),None)
    first = position(parts[0]) or (anchors[0] if anchors else 0)
    if len(parts)==2 and len(anchors)>1 and first==anchors[-1]:
        # A same-hour recheck can move the linked report. Keep each break with its topic.
        other=position(parts[1]) or anchors[-2]
        if other!=first:
            rows[other],rows[first]=rows[first],rows[other]
            first=other
    positions = [first]
    if len(parts) == 2:
        later = [n for n in anchors if n > first]
        preferred = next((n for n in later if re.search(r"recruitment|hiring|vacanc", rows[n].get("summary",""), re.I)),None)
        match=position(parts[1])
        positions.append(match if match in later else preferred or (later[len(later)//2] if later else first))
    for pos, item in reversed(list(zip(positions,parts))):
        lines = list(item['paragraphs'])
        title = rows[pos].get('title','')
        if not item.get('poolHash') and item is parts[0] and 'census' in title.lower() and lines[0].startswith("How are things"):
            lines[0] = "From the census to another set of island figures. What do we know about the jobs market?"
        if not parts[0].get('poolHash') and item is not parts[0] and 'aviation' in title.lower() and 'recruitment' in rows[pos].get('summary','').lower():
            lines[0] = "Away from aviation, which jobs are already open for applications?"
        if item.get('anchor') and pos==position(item):
            topic=item['anchor'][1]
            lead=2 if any(c['label'].startswith('Employment news') for c in item['citations']) else 0
            options=(f"Staying with {topic}, what’s on the island jobs board?",
                     f"And for anyone interested in {topic}, who’s hiring?",
                     f"If you work in {topic}, listen out for this one.",
                     f"On the subject of {topic}, there’s a vacancy to mention.",
                     f"From that story to a job in {topic}. Where is it?",
                     f"Let’s pick up the {topic} theme with a look at recruitment.")
            lines[lead]=options[(int(item.get('slot',0))+int(item is not parts[0]))%len(options)]
        clean={k:v for k,v in item.items() if k not in ('anchor','slot')}
        rows.insert(pos+1,{**clean, 'paragraphs':lines, 'summary':' '.join(lines)})
    return rows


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

FEEDS.update({'Financial Services Authority': 'https://www.iomfsa.im/rss/',
 'Government news – benefits and financial support': 'https://www.gov.im/categories/benefits-and-financial-support/news/rsscategorisednews',
 'Government news – births deaths and marriages': 'https://www.gov.im/categories/births-deaths-and-marriages/news/rsscategorisednews',
 'Government news – business and industries': 'https://www.gov.im/categories/business-and-industries/news/rsscategorisednews',
 'Government news – caring and support': 'https://www.gov.im/categories/caring-and-support/news/rsscategorisednews',
 'Government news – health and wellbeing': 'https://www.gov.im/categories/health-and-wellbeing/news/rsscategorisednews',
 'Government news – home and neighbourhood': 'https://www.gov.im/categories/home-and-neighbourhood/news/rsscategorisednews',
 'Government news – leisure and entertainment': 'https://www.gov.im/categories/leisure-and-entertainment/news/rsscategorisednews',
 'Government news – tax vat and your money': 'https://www.gov.im/categories/tax-vat-and-your-money/news/rsscategorisednews',
 'Government news – travel traffic and motoring': 'https://www.gov.im/categories/travel-traffic-and-motoring/news/rsscategorisednews',
 'Government news – working in the isle of man': 'https://www.gov.im/categories/working-in-the-isle-of-man/news/rsscategorisednews',
 'Manx National Heritage': 'https://manxnationalheritage.im/news/feed/',
 'Manx Radio Features & Analysis': 'https://www.manxradio.com/news/features-and-analysis/feed.xml',
 'Manx Radio Good News': 'https://www.manxradio.com/news/good-news/feed.xml',
 'Manx Radio TT and Grand Prix news': 'https://motorsport.manxradio.com/news/tt-news/feed.xml'})
DOCUMENTS={'Tynwald Hansard': 'https://tynwald.org.im/rss?site=/business/hansard&list=2020-2040',
 'Tynwald Order and Question Papers': 'https://tynwald.org.im/rss?site=/business/opqp&list=Order%20Papers%20and%20Question%20Papers',
 'Tynwald Votes and Proceedings': 'https://tynwald.org.im/rss?site=/business/vp&list=Votes%20and%20Proceedings'}
# The regulator publishes a single 4.94 MB historical RSS file.
FEED_LIMITS={'Financial Services Authority':6_000_000}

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
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as executor:
        responses=[(name,executor.submit(read_public,url,FEED_LIMITS.get(name,3_000_000)))
                   for name,url in FEEDS.items()]
    for publisher,response in responses:
        feed=FEEDS[publisher]
        try:
            raw=response.result()
            if publisher in FEED_LIMITS and len(raw)>=0.9*FEED_LIMITS[publisher]:
                print('::warning::Feed approaching size limit:',publisher,len(raw))
            if b'<!ENTITY' in raw.upper(): continue
            tree = ET.fromstring(raw)
            if tree.find('channel') is None and not tree.tag.endswith('urlset'):continue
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
                if publisher=='Financial Services Authority' and re.search('sanction|warning|enforcement|registrat|disciplin|licen[cs]|fraud|scam|penalt',title,re.I):continue
                for word, spoken in SPOKEN.items(): title = re.sub(rf'\b{word}\b', spoken, title)
                if any(w.upper() not in KNOWN_INITIALS for w in re.findall(r'\b[A-Z]{2,6}s?\b',title)): continue
                seen.add(url)
                items.append(dict(title=title,url=url,publisher='Isle of Man Government' if publisher.startswith('Government news') else publisher,method='feed',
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


MUSIC=[('aviation',
  '\\b(aviation|airports?|airlines?|flights?|ronaldsway)\\b',
  'Sidewalk Shade',
  [{'id': 'f89b8b863cc7e073a60aa211a3674b6254f4f32329d07d735e134f3ba7b28b7e',
    'title': 'Tom Petty & the Heartbreakers — Learning to Fly',
    'song': 'Learning to Fly',
    'artist': 'Tom Petty & the Heartbreakers',
    'releaseYear': 1991,
    'source': 'https://www.youtube.com/watch?v=s5BJXwNeKsQ',
    'provider': 'TomPettyVEVO',
    'duration': 241.141,
    'video': 's5BJXwNeKsQ'}]),
 ('sport',
  '\\b(win|wins|champion|champions|victory|trophy|winners)\\b',
  'Highlight Reel',
  [{'id': 'bfa24db917a7536e81ef400501a070cea0f818fe69df4ab3eaefeea8c6f609bd',
    'title': 'Queen — We Are the Champions',
    'song': 'We Are the Champions',
    'artist': 'Queen',
    'releaseYear': 1977,
    'source': 'https://www.youtube.com/watch?v=04854XqcfCY',
    'provider': 'Queen Official',
    'duration': 185,
    'video': '04854XqcfCY'}]),
 ('time',
  '\\b(2050|look ahead|looking back|time capsule|anniversary)\\b',
  'George Street Shuffle',
  [{'id': '5d9371aa51750e80bb4333330a5ab46dcc88cfc2eead79620bc1be2c25d9afa4',
    'title': 'Cher — If I Could Turn Back Time',
    'song': 'If I Could Turn Back Time',
    'artist': 'Cher',
    'releaseYear': 1989,
    'source': 'https://www.youtube.com/watch?v=9n3A_-HRFfc',
    'provider': 'Cher',
    'duration': 246,
    'video': '9n3A_-HRFfc'}]),
 ('racing',
  '\\b(TT|motorsport|racing|grand prix)\\b',
  'Highlight Reel',
  [{'id': '8cc1b463a90d2d4d42d567fcc4e09defb08f90ef2e69bb9ea1b35ee744fe5080',
    'title': 'Queen — Don’t Stop Me Now',
    'song': 'Don’t Stop Me Now',
    'artist': 'Queen',
    'releaseYear': 1978,
    'source': 'https://www.youtube.com/watch?v=HgzGwKwLmgM',
    'provider': 'Queen Official',
    'duration': 214.581,
    'video': 'HgzGwKwLmgM'}]),
 ('sea',
  '\\b(ferry|ferries|sailing|steam packet|manxman)\\b',
  'Sidewalk Shade',
  [{'id': 'd46cbf829c84c6cb0d11f98884c2e8243b574f87331e81073a2b3bde1711d68c',
    'title': 'Christopher Cross — Sailing',
    'song': 'Sailing',
    'artist': 'Christopher Cross',
    'releaseYear': 1979,
    'source': 'https://www.youtube.com/watch?v=9PnXcP8ZI7M',
    'provider': 'Christopher Cross',
    'duration': 258,
    'video': '9PnXcP8ZI7M'}]),
 ('rail',
  '\\b(railway|railways|train|trains)\\b',
  'George Street Shuffle',
  [{'id': '76f47552befd965cf64e836dd999c410aa664ea68f1609cb051bbb1168bbe369',
    'title': 'Ocean Colour Scene — The Day We Caught the Train',
    'song': 'The Day We Caught the Train',
    'artist': 'Ocean Colour Scene',
    'releaseYear': 1996,
    'source': 'https://www.youtube.com/watch?v=1rr4tXN2eJM',
    'provider': 'OceanColourSceneVEVO',
    'duration': 198,
    'video': '1rr4tXN2eJM'}]),
 ('road',
  '\\b(roads?|motoring|driving)\\b',
  'George Street Shuffle',
  [{'id': '0c4d8ddee657a8543e66f01b052d088f6954f5da68a3262aee8c07589c30944a',
    'title': 'John Denver — Take Me Home, Country Roads',
    'song': 'Take Me Home, Country Roads',
    'artist': 'John Denver',
    'releaseYear': 1971,
    'source': 'https://www.youtube.com/watch?v=1vrEljMfXYo',
    'provider': 'John Denver',
    'duration': 196,
    'video': '1vrEljMfXYo'},
   {'id': '51585acdb22af253251e829e662a070c709e0e4269028acd1aed942544e6a1df',
    'title': 'Sheryl Crow — Everyday Is a Winding Road',
    'song': 'Everyday Is a Winding Road',
    'artist': 'Sheryl Crow',
    'releaseYear': 1996,
    'source': 'https://www.youtube.com/watch?v=khrx-zrG460',
    'provider': 'Sheryl Crow',
    'duration': 254,
    'video': 'khrx-zrG460'}]),
 ('weather',
  '\\b(weather|showers|rain|rainfall)\\b',
  'Adding the Sun',
  [{'id': 'ca46ac2b75e634e7bf58ee3dbb36fb087cd0f2c4f2f9506a24c32405ca9b848b',
    'title': 'Crowded House — Weather with You',
    'song': 'Weather with You',
    'artist': 'Crowded House',
    'releaseYear': 1991,
    'source': 'https://www.youtube.com/watch?v=ag8XcMG1EX4',
    'provider': 'Crowded House',
    'duration': 228,
    'video': 'ag8XcMG1EX4'},
   {'id': '3b8a8e42e64f7196cbf07877353298ffab47eda45740709fe37538f7ba8144b2',
    'title': 'Creedence Clearwater Revival — Have You Ever Seen the Rain',
    'song': 'Have You Ever Seen the Rain',
    'artist': 'Creedence Clearwater Revival',
    'releaseYear': 1970,
    'source': 'https://www.youtube.com/watch?v=u1V8YRJnr4Q',
    'provider': 'CCRVEVO',
    'duration': 184,
    'video': 'u1V8YRJnr4Q'},
   {'id': '9d0f76a996afffd8a0ad87acb9afff3bae10b08be582fd646a4255989c661e29',
    'title': "Supertramp — It's Raining Again",
    'song': "It's Raining Again",
    'artist': 'Supertramp',
    'releaseYear': 1982,
    'source': 'https://www.youtube.com/watch?v=YZUE4_PtOk0',
    'provider': 'SupertrampVEVO',
    'duration': 252,
    'video': 'YZUE4_PtOk0'}]),
 ('christmas',
  '\\b(christmas|festive|santa)\\b',
  'Jingle Bells',
  [{'id': 'bc5b7989c2a5b4e254845538aff06e9832d880a9628b9f3dc0e41c1c34a1480a',
    'title': 'Chris Rea — Driving Home for Christmas',
    'song': 'Driving Home for Christmas',
    'artist': 'Chris Rea',
    'releaseYear': 1988,
    'source': 'https://www.youtube.com/watch?v=tKAmBAGy1_A',
    'provider': 'Chris Rea Official',
    'duration': 242,
    'video': 'tKAmBAGy1_A'},
   {'id': '95ea819286e648289eb40a1816a3582a69f473c5bea3b6c264eb8568bb04dbf6',
    'title': 'Elton John — Step into Christmas',
    'song': 'Step into Christmas',
    'artist': 'Elton John',
    'releaseYear': 1973,
    'source': 'https://www.youtube.com/watch?v=IbRtGMm96F8',
    'provider': 'EltonJohnVEVO',
    'duration': 245,
    'video': 'IbRtGMm96F8'},
   {'id': 'e7ce8466df25f1d30e8c559efa85b1f8d4f56ab5e29996d5916da3e14ba4adba',
    'title': 'Paul McCartney — Wonderful Christmastime',
    'song': 'Wonderful Christmastime',
    'artist': 'Paul McCartney',
    'releaseYear': 1979,
    'source': 'https://www.youtube.com/watch?v=94Ye-3C1FC8',
    'provider': 'PaulMcCartneyVEVO',
    'duration': 226,
    'video': '94Ye-3C1FC8'},
   {'id': '328767432ebb8d6344b15cc93c29cf762b71b4ec166f7caa1444a62188bd1386',
    'title': 'Mariah Carey — All I Want for Christmas Is You',
    'song': 'All I Want for Christmas Is You',
    'artist': 'Mariah Carey',
    'releaseYear': 1994,
    'source': 'https://www.youtube.com/watch?v=aAkMkVFwAoo',
    'provider': 'MariahCareyVEVO',
    'duration': 243,
    'video': 'aAkMkVFwAoo'}])]

FRAMES=('{} reports, {}.', 'From {}. {}.', 'A headline from {}. {}.', 'In the news at {}. {}.',
               'Reported by {}. {}.', 'According to {}, {}.')

def records_for_day(day,feeds):
    records=[]
    for label,url in DOCUMENTS.items():
        try:
            raw=read_public(url,3000000)
            if b'<!ENTITY' in raw.upper(): continue
            tree=ET.fromstring(raw)
            if tree.find('channel') is None: continue
            feeds.append(label)
            for item in tree.findall('.//item'):
                title=' '.join(item.findtext('title','').split())
                link=item.findtext('link','').strip()
                match=re.fullmatch(r'(\d{1,2} [A-Za-z]{3} \d{4}) (Tynwald|House of Keys|Legislative Council) (?:[\w &()-]{1,90})',title)
                if not match or not link.startswith('https://tynwald.org.im/spfile?file=/sites/'): continue
                when=datetime.strptime(match[1],'%d %b %Y').date()
                if 0 <= (date.fromisoformat(day)-when).days < 7:
                    records.append(dict(title=title,url=link,publisher=label,date=when.isoformat(),method='Sitting date',chamber=match[2]))
        except (ValueError,OSError,HTTPException,ET.ParseError):
            print('Document feed unavailable:',label)
    return sorted(records,key=lambda r:r['date'],reverse=True)


def notice(records,state,hour,day):
    if not records:return None
    key=records[0]['date']
    chamber=records[0]['chamber']
    previous=state.get('parliament',{})
    if previous.get('date')==key and 0<hour-previous['hour']<6:return None
    rows=[r for r in records if r['date']==key and r['chamber']==chamber]
    when=date.fromisoformat(key)
    titles=' '.join(i['title'].lower() for i in rows)
    notes=[]
    if 'question paper' in titles:notes.append('The question paper lists questions tabled by members.')
    if 'hansard' in titles:notes.append('For what was said, the Hansard transcript is linked.'+(' It’s marked as a draft.' if 'draft' in titles else ''))
    if 'votes and proceedings' in titles:notes.append('The official Votes and Proceedings are linked on our page.')
    state['parliament']=dict(date=key,hour=hour)
    return render(dict(kind='headlines',title=f'{chamber} records · sitting of {when.day} {when:%B}',date=day,
        publisher='Tynwald',category='government',source=rows[0]['url'],hosts='Kit and Ellie',
        citations=[dict(label=r['title'],url=r['url']) for r in rows]),
        [('Kit',f'From the parliamentary record, you can look back at the {chamber} sitting on {when.day} {when:%B}.'),
         ('Ellie',' '.join(notes) or 'The published papers are linked on our programme page.')])


def assemble_jobs(day,rows,state,hour):
    stories=[]
    for t in rows:
        # A block ends with one attributed headline. Other headlines are not context for this join.
        block=t.get('kind')=='headlines' and not t.get('single')
        title=t['citations'][-1]['label'].split(': ',1)[-1] if block else t['title']
        stories.append(dict(title=title,source=t['source'],summary=t.get('summary','') or '',clip=t))
    raw=json.loads(read_public(DATA,4000000))
    if not raw.get('roles'): raise ValueError('Empty dataset')
    data=pool(raw,day)
    sheet,anchors=select(data,stories,state,hour)
    if not sheet['news'] and not sheet['jobs']:return rows,True
    bulletin=reading(sheet,day,hour=hour,anchors=anchors)
    if not bulletin or len(bulletin['citations'])!=len(sheet['jobs'])+bool(sheet['news']):
        raise ValueError('Invalid listing')
    ordered=weave([dict(title='Manxer Radio'),*stories],bulletin)[1:]
    result=[]
    first=True
    for item in ordered:
        if 'clip' in item:
            result.append(item['clip'])
            continue
        turns=item.pop('paragraphs')
        item.pop('script')
        item.pop('summary')
        if first:
            item['jobSheet']=sheet
            first=False
        clip=render(dict(item,hosts='Kit and Ellie'),[(('Kit','Ellie')[i%2],line) for i,line in enumerate(turns)])
        result.append(clip)
    if sum(bool(t.get('bulletinHash')) for t in result)!=len(bulletin.get('parts') or [bulletin]):
        raise ValueError('Incomplete jobs sequence')
    return result,True


def safe_jobs(day,stories,state,hour):
    pending=dict(state)
    try:
        result=assemble_jobs(day,stories,pending,hour)
        state.update(pending)
        return result
    except (OSError,HTTPException,KeyError,TypeError,ValueError,AttributeError,wave.Error):
        print('::warning::Employment feed or recording unavailable. Omitting the bulletin.')
        return stories,False


def select_music(tracks,library,manifest,state,hour):
    alts={s['alternative']['song']:s['alternative'] for s in manifest['tracks']+manifest['jukebox'] if s.get('alternative')}
    last=state.setdefault('music',{})
    def match(t):
        title=t['title']
        if SOLEMN.search(title) or re.search('security|incident|hospice|accident|patient|charity|memorial|funeral|crisis|disaster|redundan|closure|tariff|delay|warning|evacuat|cancel|layoff|disrupt|price rise',title,re.I):return
        for topic,pattern,backup,choices in MUSIC:
            if not re.search(pattern,title,re.I) or backup not in alts:continue
            for r in sorted(choices,key=lambda c:last.get(c['video'],-1)):
                if hour-last.get(r['video'],-100)<8:continue
                reason=f'Chosen for “{title}” · {topic}.'
                return dict(r,kind='music',following=title,theme=topic,selectionReason=reason,
                            alternative=dict(alts[backup],theme=topic,reason=reason))
    candidates=[]
    for i,t in enumerate(tracks):
        if i<4 or (t.get('kind') and not t.get('single')) or t.get('bulletinHash') or not t.get('source'):continue
        if i+1<len(tracks) and tracks[i+1].get('bulletinHash'):continue
        if song:=match(t):candidates.append((i,song))
    if candidates and sum(t['duration'] for t in tracks)>=150:
        i,song=min(candidates,key=lambda pair:last.get(pair[1]['video'],-1))
        last[song['video']]=hour
        tracks.insert(i+1,song)
    choices={}
    for item in library:
        if song:=match(item): choices.setdefault(song['video'],song)
    manifest['jukebox']=list(choices.values())[:8]


def check_day(day):
    if datetime.now(ISLAND).date().isoformat()!=day: raise ValueError('Rebuild after midnight')


def main():
    CACHE.mkdir(exist_ok=True)
    now=time.time()
    hour=int(now//3600)
    day=datetime.fromtimestamp(now,ISLAND).date().isoformat()
    manifest=json.loads((RADIO/'manifest.json').read_bytes())
    memory=CACHE/'rotation.json'
    old=manifest['tracks']
    state=json.loads(memory.read_bytes()) if memory.exists() else {}
    if 'vacancies' not in state:
        try:
            prev=json.loads(read_public('https://marroccofella.github.io/manxer-radio/radio/manifest.json',3000000))['tracks']
        except (OSError,ValueError,KeyError,TypeError,HTTPException):
            prev=old
        state['vacancies']={'aired':{ref['url']:hour-1 for t in prev if t.get('bulletinHash')
                                   for ref in t.get('citations',[]) if '/role.php?id=' in ref['url']}}
    articles,feeds=news(now)
    records=records_for_day(day,feeds)
    desk=[t for t in old if not t.get('kind') and t.get('source') and not t.get('bulletinHash') and t.get('date')==day]
    if desk:
        pivot=hour%len(desk)
        desk=desk[pivot:]+desk[:pivot]
    intro=('From Douglas, you’re listening to Manxer Radio.', 'Welcome to the island briefing.',
           'Here’s what’s happening around the Isle of Man.', 'You’re with Manxer Radio.',
           'Let’s catch up on the island news.', 'From Douglas to Ramsey, this is Manxer Radio.',
           'Thanks for joining us for the island news.', 'On air from the Isle of Man, this is Manxer Radio.')[hour%8]
    lead=render(dict(title='Manxer Radio',date=day,hosts='Kit and Ellie'),
          [('Kit',f"{intro} I’m Kit. It’s {spoken_date(datetime.fromtimestamp(now, ISLAND))}."),
           ('Ellie',('And I’m Ellie. We’re Manxer’s synthetic presenters.',
                     'I’m Ellie. Kit and I are your synthetic hosts on Manxer Radio.',
                     'And Ellie here. You’re hearing the synthetic voices of Manxer Radio.',
                     'I’m Ellie, alongside Kit. We’re both synthetic voices.')[hour%4])])
    covered={d['source'] for d in desk}
    covered.update(c['url'] for d in desk for c in d.get('citations',[]))
    def words(title):
        return set(re.findall(r'[a-z]{4,}|20[0-9]{2}',title.lower()))-{'island','manx','isle','from','with','after','into','year','2026'}
    def duplicate(article):
        keys=words(article['title'])
        return article['url'] in covered or any(len(words(d['title'])&keys)>=2 for d in desk)
    pool=[a for a in articles if not duplicate(a)] or articles
    last=state.get('news',{})
    # Unheard first, then least recently broadcast. Break ties by publisher diversity and age.
    used=set()
    chosen=[]
    for _ in range(min(6,len(pool))):
        item=min((a for a in pool if a not in chosen),key=lambda a:(last.get(a['url'],-1),a['publisher'] in used,-a['stamp']))
        chosen.append(item)
        used.add(item['publisher'])
    state['news']={a['url']:hour if a in chosen else last.get(a['url'],-1) for a in articles}
    segments=[]
    for segment in headline_segments(chosen,day,hour):
        script=segment.pop('script')
        segments.append(render(segment,script))
    # Fill missing desk slots with dated, clearly attributed headlines, never yesterday's features.
    fillers=[a for a in pool if a not in chosen][:max(0,6-len(desk))]
    for n,a in enumerate(fillers):
        host=('Kit','Ellie')[n%2]
        frame=('{} reports, {}.', 'From {}. {}.', 'A headline from {}. {}.', 'In the news at {}. {}.',
               'Reported by {}. {}.', 'According to {}, {}.')[n%6]
        desk.append(render(dict(kind='headlines',single=True,title=a['title'],date=day,category=a['category'],
             publisher=a['publisher'],source=a['url'],hosts=host,
             citations=[dict(label=a['publisher']+': '+a['title'],url=a['url'])]),
             frame.format(a['publisher'],a['title']),host))
        state['news'][a['url']]=hour
    # Each headline block can lead into a vacancy on the subject of the final headline only.
    middle=(len(desk)+1)//2
    rows=[segments[0],*desk[:middle],*segments[1:],*desk[middle:]]
    woven,complete=safe_jobs(day,rows,state,hour)
    if not complete:print('::warning::Employment coverage incomplete')
    tracks=[lead,*woven]
    updates=[t for t in woven if t.get('bulletinHash')]
    if document:=notice(records,state,hour,day):
        place=2
        while place<len(tracks) and tracks[place].get('bulletinHash'):place+=1
        tracks.insert(place,document)
    spots=[t for t in old if t.get('kind')=='ad']
    gaps=[i for i in range(4,len(tracks)) if not tracks[i].get('bulletinHash') and not tracks[i-1].get('bulletinHash')]
    if spots and gaps and len(tracks)>=8:
        tracks.insert(gaps[len(gaps)//2],spots[hour%len(spots)])
    library=[]
    for n,a in enumerate(x for x in pool[:30] if x not in chosen and x not in fillers):
        frame=FRAMES[n%len(FRAMES)]
        host=('Kit','Ellie')[n%2]
        library.append(render(dict(kind='headlines',title=a['title'],date=a['date'],category=a['category'],
             publisher=a['publisher'],source=a['url'],hosts=host,onDemand=True,
             citations=[dict(label=a['publisher']+': '+a['title'],url=a['url'])]),
             frame.format(a['publisher'],a['title']),host))
    select_music(tracks,library,manifest,state,hour)
    if not library:library=[dict(t,onDemand=True) for t in segments]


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
    (RADIO/'sources.json').write_bytes(encode(dict(date=day,items=articles+records,checked=now,feeds=feeds,run=manifest['run'])))
    page=SITE_DIR/'index.html'
    text,n=re.subn(r'manifest.updated < [\d.]+','manifest.updated < '+str(current),Path('player.html').read_text(encoding='utf8'))
    text,m=re.subn(r'edition-[a-f0-9]{64}.json',name,text)
    if n!=1 or m!=1:raise ValueError('Player changed, inspect')
    version=hashlib.sha256(text.encode()).hexdigest()[:16]
    page.write_text(text.replace("'PAGE_BUILD_ID'",json.dumps(version)),encoding='utf8')
    (RADIO/'page.json').write_bytes(encode(dict(page=version)))
    memory.write_bytes(encode(state))
    print(day,'feeds',len(feeds),'items',len(articles),'bulletins',len(updates),'clock',len(clock),'library',len(library))

if __name__=='__main__':
    main()
