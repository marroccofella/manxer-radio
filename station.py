"""Manxer Radio hosted production. Only public broadcast material enters the Pages artifact."""
import base64, hashlib, json, logging, os, re, time, wave
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from itertools import accumulate
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit
import socket
from urllib.error import HTTPError, URLError
from io import BytesIO
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
import xml.etree.ElementTree as ET

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def gemini_key():
    return os.environ["STATION_VOICE"]


class VoicePaymentRequired(RuntimeError):
    """Stop the build even when the clip is part of an optional programme."""


SAMPLE_RATE = 24_000

MAX_AUDIO = SAMPLE_RATE * 2 * 120

GEMINI_MODEL = 'gemini-3.8-flash-tts'
VOICE_USAGE = {name: Counter() for name in ('requests', 'httpErrors', 'returnedClips', 'frames', 'reused')}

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
    VOICE_USAGE['requests'][model] += 1
    try:
        with build_opener(NoRedirect()).open(request, timeout=60) as response:
            raw = response.read(MAX_AUDIO * 2 + 1)
    except HTTPError as exc:
        VOICE_USAGE['httpErrors'][str(exc.code)] += 1
        if exc.code == 402:
            raise VoicePaymentRequired('Gemini voice returned HTTP 402 Payment Required') from None
        raise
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
        VOICE_USAGE['returnedClips'][model] += 1
        VOICE_USAGE['frames'][model] += wav.getnframes()
        return frames


def voice_usage():
    """Operational counters for the Actions log. Google reports the billed usage."""
    report = {name: dict(values) for name, values in VOICE_USAGE.items() if name != 'frames'}
    report['returnedAudioSeconds'] = {model: round(frames / SAMPLE_RATE, 3)
                                      for model, frames in VOICE_USAGE['frames'].items()}
    return report

HEADLINE_HOLD = re.compile(
    r'\b(?:incidents?|cordons?|evacuat\w*|shelter in place|stay away|(?:asked|urged|advised|told) to avoid|avoid the area)\b|'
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

PROMOTION = re.compile(
    r'^sponsored\b\s*[:|–-]|\b(?:sponsored (?:by|content|post|article|feature|story|partner|public meeting)|advertising feature|advertorial|advertisement|paid (?:for|post|partnership|content)|'
    r'partner content|commercial feature|content partner|paid-for|promotional (?:content|post|feature)|special offer|book now|buy now|sign up now|'
    r'limited time offer|win tickets|chance to win|promo code|giveaway)\b',re.I)
COMPANY = re.compile(
    r'\b(?:(?:new |more )?(?:UK )?franchises?\b|takeover|acqui(?:res?|red|sition)|new ownership|changes? hands|merger|'
    r'(?:hotel|restaurant|caf[eé]|shop|company|business|firm|store|chain|retailer|factory|supermarket)s?'
    r'\b.{0,45}\b(?:opens?\b|opening(?! hours)|moves?\b|moving|expand|relocat|launch|reopen|sold|for sale)|'
    r'(?:open(?:ing|s|ed)?|mov(?:e|es|ing|ed)|expand\w*|relocat\w*|launch\w*|new)\b.{0,36}\b(?:premises|headquarters|offices?|stores?|shops?|branches?|business|company|factory)\b)',re.I)

def newsroom(name):
    if name.startswith('Manx Radio '):return 'Manx Radio'
    if name.startswith('Government news'):return 'Isle of Man Government'
    return 'Manx News' if name=='Manx.News' else name

def headline_segments(items,today,hour=0,history=None):
    """One credit per newsroom. Keep the running order, date and link of each spoken item."""
    groups={}
    for a in items:
        if not PROMOTION.search(a['title']):
            groups.setdefault(newsroom(a['publisher']),[]).append(a)
    frames=('{} reports:','Here’s what {} has been covering.','Over to the headlines from {}.',
            'Here’s what we’re reading from {}.', 'Here’s the latest coverage from {}.', 'From {}.')
    speaker=hour%2
    for n,(publisher,group) in enumerate(groups.items()):
        group.sort(key=lambda a:(a.get('date')!=today,-a.get('stamp',0)))
        if history is not None:
            # Keep the lead first and never backtrack across dates just to cue a song.
            if len({a.get('date') for a in group})==1 and len(group)>2:
                tail=group[1:]
                end_on_story(tail,history,hour)
                group[1:]=tail
        lines=[]
        boundaries=[]
        if not n:
            lines.append(("The island headlines. Manxer hasn't checked them yet.",
                          "Here’s the press round-up. These reports await our own checks.",
                          "Across the island’s newsrooms. We haven’t independently verified these reports.")[hour%3])
        prev=None
        detailed={id(a) for a in sorted((x for x in reversed(group) if x.get('exchange')),key=lambda v:v.get('method')!='Business report')[:2]}
        for j,a in enumerate(group):
            if j:boundaries.append(len(lines))
            prefix=''
            if not j:prefix=frames[(hour+n)%len(frames)].format(publisher)+' '
            elif a.get('category')!=prev and not a.get('exchange'):
                prefix={'sport':'In sport, ','travel':'On travel, ','business':'On the business pages, ',
                        'environment':'On the environment, ','entertainment':'In the arts, '}.get(a.get('category'),'')
            prev=a.get('category')
            if not a.get('method','').startswith('Business') or id(a) not in detailed:
                day=date.fromisoformat(a.get('date') or today)
                if day.isoformat()==today and j and (group[j-1].get('date') or today)!=today:
                    prefix+='Today. '
                elif day.isoformat()!=today and (not j or a['date']!=group[j-1].get('date')):
                    prefix+=f"On {day.day} {day:%B}. "
            if id(a) in detailed:
                lines.extend([prefix+a['exchange'][0],*a['exchange'][1:]])
            else:
                lines.append(prefix+a['title'].rstrip('.')+'.')
        # On the studio version, keep dates clear and respond to the previous thought.
        turns=[(('Kit','Ellie')[(speaker+i)%2],line) for i,line in enumerate(lines)]
        speaker=(speaker+len(lines))%2
        last=group[-1]
        types=list(dict.fromkeys(a.get('category','general') for a in group))
        yield dict(kind='headlines',sourceGroup=publisher,publisher=publisher,
                   title=publisher+' · '+(str(len(group))+' stories · ' if len(group)>1 else '')+last['title'],
                   lastHeadline=last['title'],finalEvent=last.get('event'),source=last['url'],date=today,hosts='Kit and Ellie',
                   category=last.get('category','general'),categories=types,
                   storyUrls=[a['url'] for a in group],
                   citations=[dict(label=f"{a['publisher']}: {a['title']}",url=a['url'],date=a.get('date') or today) for a in group],
                   depth=[a['title'] for a in group if id(a) in detailed],
                   relatedSources=[c for a in group if id(a) in detailed for c in a.get('relatedSources',[])],
                   script=turns,topicBreaks=boundaries)

# Dated, manually written local business coverage. Never substitute a company's publicity copy.
class BusinessReport(NamedTuple):
    published:str
    until:str
    rest:int
    publisher:str
    url:str
    title:str
    pattern:str
    exchange:tuple
    secondary:tuple|None

BUSINESS_REPORTS=(
    BusinessReport('2026-12-19','2026-12-24',18,'Manx Radio',
     'https://www.manxradio.com/news/isle-of-man-news/more-uk-franchises-to-arrive-on-island-in-2027/',
     'Douglas Waitrose plan and hopes for more franchises',r'\b(?:waitrose|franchises?)\b',
     ('In a report published on the nineteenth of December, Heron and Brearley spoke of hopes to bring more UK franchises to the island next year.',
      'Hang on. Which one actually has a site?',
      'Waitrose. The plan is for Saint George’s Hall in Douglas. You might remember it as Bar George.',
      'So there’s a building we can put on the map. The other names can wait.'),
     ('Manx.News · Douglas store announcement','https://www.manx.news/waitrose-to-open-in-douglas/','2026-12-11')),
    BusinessReport('2026-12-19','2026-12-24',18,'Manx Radio',
     'https://www.manxradio.com/news/isle-of-man-news/new-home-same-little-fish/',
     'Little Fish plans a move on North Quay',r'\blittle fish\b',
     ('A change of address on North Quay. A report on the nineteenth of December set out plans for Little Fish to move.',
      'How far along the quay are we talking?',
      'From number thirty to the former Fourteen North premises. The restaurant plans to serve its last meal at the old address on the second of January, twenty twenty-seven.',
      'And what goes into number thirty? That’s the bit I’d follow up.'),None),
    BusinessReport('2026-11-27','2026-12-27',168,'Isle of Man Today',
     'https://www.iomtoday.co.im/news/isle-of-man-hotel-owner-retires-after-48-years-975938',
     'November in review · The Welbeck Hotel handover in Douglas',r'\bwelbeck\b',
     ('A look back at November in Douglas. A disclosure first. Manxer has carried adverts for the Welbeck Hotel.',
      'On the twenty-seventh of November, the paper reported the end of forty-eight years of family ownership there.',
      'How far back does that take us?',
      'To nineteen seventy-eight. The family said the hotel would carry on under new ownership.'),
     ('Manx Radio · Earlier offer accepted','https://www.manxradio.com/news/isle-of-man-news/welbeck-owners-accept-offer-from-buyer/','2026-11-12')),
)

for report in BUSINESS_REPORTS:
    if date.fromisoformat(report.until)<date.fromisoformat(report.published) or report.rest<1:
        raise ValueError('Invalid report window')

def business_updates(day,articles,state,hour):
    history=state.setdefault('businessReports',{})
    results=[]
    queued=set()
    for published,until,rest,publisher,url,title,pattern,exchange,secondary in BUSINESS_REPORTS:
        if not published<=day<=until:continue
        if any(a['url']!=url and re.search(pattern,a['title'],re.I) and (not a.get('date') or a['date']>=published) for a in articles):continue
        if any(a['url']==url and a.get('date')!=published for a in articles):continue
        air=publisher not in queued and (history.get(url)==hour or hour-history.get(url,-1000)>=rest)
        links=[dict(label=secondary[0],url=secondary[1],date=secondary[2])] if secondary else []
        results.append(dict(title=title,url=url,publisher=publisher,date=published,category='business',
                            method='Business background' if rest>=168 else 'Business report',
                            air=air,exchange=exchange,relatedSources=links,stamp=datetime.fromisoformat(published).replace(tzinfo=ISLAND).timestamp()))
        if air:
            history[url]=hour
            queued.add(publisher)
    return results

def choose_news(pool,last,count,reserved=(),*,today=None,now=None):
    if today:
        if now is None:now=time.time()
        pool=[a for a in pool if a.get('date') and isinstance(a.get('stamp'),(int,float))]
        older_limit=2 if any(a['date']==today for a in pool) else 4
    selected=[]
    sizes={}
    for item in reserved:
        name=newsroom(item['publisher'])
        sizes[name]=sizes.get(name,0)+1
    while len(selected)<count:
        options=[a for a in pool if a not in selected and sizes.get(newsroom(a['publisher']),0)<4]
        if today and sum(x.get('date')!=today for x in selected)>=older_limit:
            options=[a for a in options if a.get('date')==today]
        if not options:break
        # One newsroom renders as one report. Before using another older
        # headline, find a different newsroom for the second vacancy break.
        # Keep today's news first, the older-item cap and reserve order intact.
        if today and len(sizes)==1 and not any(a.get('date')==today for a in options):
            other=[a for a in options if newsroom(a['publisher']) not in sizes]
            if other:options=other
        def priority(a):
            if today:
                age=max(0,now-a['stamp'])
                tier=0 if age<3*3600 and a.get('date')==today else 1 if a.get('date')==today else 2
                if not selected and tier<2:return (tier,-a['stamp'],last.get(a['url'],-1),0)
                return (tier,last.get(a['url'],-1),-a['stamp'],sizes.get(newsroom(a['publisher']),0))
            return (last.get(a['url'],-1),not COMPANY.search(a['title']) if not selected else False,
                    sizes.get(newsroom(a['publisher']),0),-a['stamp'])
        a=min(options,key=priority)
        key=newsroom(a['publisher'])
        sizes[key]=sizes.get(key,0)+1
        selected.append(a)
    return selected

def render_groups(items,day,hour,library=False,history=None):
    clips=[]
    for meta in headline_segments(items,day,hour,history):
        script=meta.pop('script')
        breaks=meta.pop('topicBreaks')
        if library:meta['onDemand']=True
        directed=[(speaker,line,turn_direction(speaker,line,script[n-1][1] if n and n not in breaks else ''))
                  for n,(speaker,line) in enumerate(script)]
        try:
            try:clips.append(render_topics(meta,directed,breaks))
            except (ValueError,OSError,HTTPException,wave.Error):
                if not breaks:raise
                # A failed short take should not prevent the whole edition from airing.
                clips.append(render(meta,directed))
        except (ValueError,OSError,HTTPException,wave.Error):
            if not meta['depth']:raise
            # A long take can be rejected. Retry as plain attributed headlines.
            short=[dict(a,exchange=None,relatedSources=[]) for a in items if newsroom(a['publisher'])==meta['sourceGroup']  ]
            print('::warning::Using shorter attributed headlines for',meta['sourceGroup'])
            clips.extend(render_groups(short,day,hour,library,history))
    return clips




# Short features use published material, never endorsements or invented local offices.
# These are background pieces. Each company returns every third edition with another angle.
FEATURES=(
 ('Mailbox Internet','What travels with a domain name?','post',
  [('Companies House · incorporation','https://find-and-update.company-information.service.gov.uk/company/03091862'),
   ('Mailbox Internet · service descriptions','https://www.mailbox.net.uk/')],
  (('A business connection to declare. Manxer is linked to Mailbox Internet. What year would you put on its company registration?',
    'Give me a clue. Had we got as far as broadband?',
    'August nineteen ninety-five, according to Companies House.',
    'Imagine giving someone an email address then. How long did you spend explaining the little at sign?'),
   ('A question about moving premises. Would a business in Peel have to change its email address if it moved to Ramsey?',
    'The street changes. Its internet domain can go with it.',
    'Mailbox Internet, which has a business link with Manxer, lists domains, hosting and email separately. What’s the distinction?',
    'Think of the bit after the at sign. That’s the domain. The mailbox is where the message lands.'))),
 ('The Welbeck Hotel','Two Victorian buildings on Mona Drive','holiday',
  [('Hotel history · buildings and dates','https://www.welbeckhotel.com/faq/'),
   ('Isle of Man Today · 27 November handover report','https://www.iomtoday.co.im/news/isle-of-man-hotel-owner-retires-after-48-years-975938')],
  (('On Mona Drive in Douglas, one hotel has two histories. The Welbeck has a business connection with Manxer.',
    'Two histories? Are we talking about the change of ownership?',
    'Go back a bit further. The hotel’s account says the family bought the Welbeck in nineteen seventy-eight. In ninety-four they bought the Bella Casa next door.',
    'So when you walk along those corridors, you’re crossing between two Victorian buildings.'),
   ('From the archives in Douglas. Manxer has a business connection with the Welbeck Hotel. In November twenty twenty-six, Isle of Man Today reported the end of forty-eight years of family ownership.',
    'Forty-eight years takes you back to nineteen seventy-eight. Was the building the same size then?',
    'No. According to the hotel’s history, the family added the neighbouring Bella Casa in nineteen ninety-four.',
    'Two hotel buildings. I’d love to see the old floor plans side by side.'))),
 ('Promptus AI','What happens after the first frame?','animation',
  [('Promptus · image-to-video comparison, 28 October','https://www.promptus.ai/blog/local-image-to-video-five-models-tested'),
   ('Promptus · image-to-3D workflow','https://www.promptus.ai/blog/image-to-3d-game-asset-godot')],
  (('A little experiment. Imagine a still photo of Peel Harbour. Which way does the boat move?',
    'You can’t tell from a photograph.',
    'Exactly. Promptus, an A I company linked to Manxer, published its own comparison. Five video models started with the same picture.',
    'And the movement after that first frame is a guess. Worth remembering next time a clip looks like eyewitness footage.'),
   ('This is a company demonstration from Promptus, which has a business connection with Manxer. It shows how to turn one picture into a three dimensional object for a game.',
    'So if I give it the front of a tram on the promenade, what happens when I walk round the back?',
    'It has to invent the view you didn’t give it.',
    'Fine for an imaginary tram. For a museum model, I’d want another photograph.'))),
)

def company_feature(day,hour):
    name,title,theme,links,variants=FEATURES[hour%len(FEATURES)]
    slot=hour//len(FEATURES)
    lines=variants[slot%len(variants)]
    script=[(('Kit','Ellie')[(i+slot//2)%2],line,
             'Magazine conversation. Give the question a beat. Reply to the previous thought, no sales voice.')
            for i,line in enumerate(lines)]
    return render(dict(kind='feature',title=name+' · '+title,company=name,featureTheme=theme,date=day,
        category='business',publisher='Manxer Radio',hosts='Kit and Ellie',source=links[0][1],
        citations=[dict(label=label,url=url) for label,url in links],
        disclosure='Business linked to Manxer · background feature',lines=lines),script)

# Desk-written context keyed to the exact source item. A changed headline or date retires the lines.
# A related reference can report the same announcement. It is never counted as an independent confirmation.
CONTEXT = {
    ('https://www.iomtoday.co.im/news/entertainment/thousand-young-people-help-imagine-the-isle-of-man-in-2050-982027', '2026-12-20', 'Thousand young people help imagine the Isle of Man in 2050'):
        ('future',
         ['At the Manx Museum, you can hear what the island might sound like in twenty fifty.', 'Who are we listening to?',
          'Twelve imagined islanders. Around a thousand teenagers helped shape the exhibition, and pupils at Castle '
          'Rushen High School lent their voices to some of the characters.',
          'So you hear the future in the voices of the people who’ll be living it.'],
         [('Manx News · same exhibition', 'https://www.manx.news/future-history-exhibition-at-manx-museum/')]),
    ('https://www.manx.news/future-history-exhibition-at-manx-museum/', '2026-12-20', 'Future History Exhibition at Manx Museum'):
        ('future',
         ['At the Manx Museum, you can hear what the island might sound like in twenty fifty.', 'Who are we listening to?',
          'Twelve imagined islanders. Around a thousand teenagers helped shape the exhibition, and pupils at Castle '
          'Rushen High School lent their voices to some of the characters.',
          'So you hear the future in the voices of the people who’ll be living it.'],
         [('Isle of Man Today · same exhibition',
           'https://www.iomtoday.co.im/news/entertainment/thousand-young-people-help-imagine-the-isle-of-man-in-2050-982027')]),
    ('https://www.iomtoday.co.im/environment/isle-of-man-biosphere-marks-10th-anniversary-with-12-highlights-from-2026-981564', '2026-12-20', 'Isle of Man Biosphere marks 10th anniversary with 12 highlights from 2026'):
        ('decade',
         ['The island’s Biosphere team has picked twelve highlights from its tenth anniversary year.',
          'When we say Biosphere, are we talking about the countryside?',
          'The designation covers the whole island. UNESCO’s UK commission describes it as the first entire '
          'jurisdiction to be included.',
          'That puts a street in Douglas in the same picture as the uplands.'],
         [('UK National Commission for UNESCO · scope',
           'https://unesco.org.uk/our-network/biospheres/biosphere-isle-of-man'),
          ('Biosphere Isle of Man · review',
           'https://www.biosphere.im/news/reflecting-on-a-decade-of-unesco-biosphere-status')]),
    ('https://www.manxradio.com/news/isle-of-man-news/improvements-to-be-made-to-administration-of-reserved-parking/', '2026-12-20', 'Improvements to be made to administration of reserved parking'):
        ('permits',
         ['A review of reserved parking will look at applications, appeals and how permits are managed.',
          'What about a relative who helps someone at home but lives elsewhere?',
          'That’s one of the questions for the department. The report describes a review. It doesn’t say eligibility '
          'has changed.'],
         ()),
    ('https://www.manxradio.com/news/isle-of-man-news/new-displays-planned-to-detail-villages-history/', '2026-12-20', "New displays planned to detail village's history"):
        ('foxdale',
         ['Foxdale Heritage has applied for two signs about the village’s history.', 'Where would they go?',
          'One by the community garden at Mines Road. The other on the side of the Baltic Inn. Both are proposals.'],
         ()),
    ('https://www.manx.news/primary-schools-earn-manx-language-award/', '2026-12-20', 'Primary Schools Earn Manx Language Award'):
        ('gaelic',
         ['Six primary schools have picked up an award for using Manx in everyday school life.',
          'Which schools took part?',
          'Arbory, Ashley Hill and Ballaugh. And Dhoon, Kewaigue and Sulby. They took part in the education '
          'department’s pilot.'],
         ()),
    ('https://www.manx.news/doolish-calling-gaelic-songs-given-punk-twist/', '2026-12-20', 'Doolish Calling: Gaelic Songs given Punk Twist'):
        ('arrangement',
         ['Two traditional Manx songs have been given new arrangements. One of the sounds in the mix is punk.',
          'What survives when you change the whole sound of a song?',
          'I’d listen for the shape of the tune. Then I’d try the older version and see where they part company.'],
         [('Culture Vannin · the recordings',
           'https://culturevannin.im/news/from-the-past-to-punk---new-adaptions-of-manx-gaelic-songs-released-966543/')]),
    ('https://www.iomtoday.co.im/news/entertainment/new-guide-aims-to-increase-use-of-manx-gaelic-on-isle-of-man-signage-981771', '2026-12-20', 'New guide aims to increase use of Manx Gaelic on island signage'):
        ('signage',
         ['A new guide from Destination First looks at putting Manx Gaelic on signs.',
          'Are we talking about street names here?',
          'Those, and signs you’d pass on a country walk. It covers new signs and replacements, so it matters when an '
          'old one comes down.'],
         [('Manx.News · coverage of the same guide',
           'https://www.manx.news/new-guide-to-adding-manx-gaelic-to-signage/')]),
    ('https://www.iomtoday.co.im/news/douglas-mayor-recognises-duo-for-community-work-981566', '2026-12-20', 'Douglas Mayor recognises duo for community work'):
        ('civic',
         ['Two people in Douglas have been recognised for helping their community.', 'How were they chosen?',
          'A panel considered nominations for the Community Champion and Young Hero awards. The council has published '
          'the stories behind them.'],
         [('Douglas City Council · award announcement',
           'https://www.douglas.gov.im/2026/12/17/mayor-recognises-douglas-community-champions/')]),
}

# Reports on 23 December 2026 cite one shop closure statement. Keep them in the
# public source index, but hold the originals out of the spoken feed and library.
# Remove a hold only after editorial review of a corrected or withdrawn source.
# Age alone is insufficient: the same URL may return in later feed editions.
SPOKEN_FEED_HOLDS = frozenset({
    # 31 Dec. The headline calls all three honourees residents. BBC reports
    # one now lives in the US. Keep indexed. Review on correction or 4 Jan 2027.
    'https://www.iomtoday.co.im/news/three-isle-of-man-residents-named-in-kings-new-year-honours-1792522',
    # 30 Dec 2026. Review on correction or 4 Jan 2027. Same written answers as
    # the current census discussion (0101) and the 26 Dec Douglas roads story (0093).
    'https://www.manx.news/census-callers-had-significant-impact-on-returns/',
    'https://www.iomtoday.co.im/news/planned-roadworks-at-12-douglas-locations-delayed-after-coal-tar-found-1833002',
    # 30 Dec 2026. Index only. This training squad was already covered on 28 Dec.
    # Review if the article changes to a final selection or on 4 January 2027.
    'https://www.manxradio.com/news/isle-of-man-sport/football-wayne-brown-names-first-iom-womens-training-squad/',
    # 30 Dec 2026: report says 26.5%, CURA 31/26 says 26.6%. Check the motion
    # on publication of the January order paper or by 12 Jan 2027. No auto-release.
    'https://www.manx.news/mhk-wants-monthly-treasury-updates-on-fuel-prices/',
    # 30 Dec 2026, review 2 Jan 2027. Same W-202631-0093 road list as
    # our 26 Dec report. No new works date or decision. Index only.
    'https://www.manx.news/coal-tar-is-affecting-douglas-road-improvements/',
    # 30 Dec, review 2 Jan 2027. The same proposed bills were covered on
    # 24 December from GD 2026/0114. No new reading or decision reported.
    'https://www.iomtoday.co.im/news/isle-of-man-government-plans-17-new-laws-for-2027-1790766',
    # 30 Dec 2026, review 2 Jan 2027. St John's race entries closed on
    # 29 Dec per Manx Fell Runners. Keep the expired reminder in the index.
    'https://www.iomtoday.co.im/sport/athletics/last-chance-for-new-years-day-fell-race-entries-1789938',
    # 29 Dec 2026, review 30 Dec. Association dates the NSC games 27 Dec.
    # The paper repeats its report but gives a conflicting relative date.
    'https://www.iomtoday.co.im/sport/hockey/challenge-matches-deliver-festive-feast-of-hockey-1795553',
    # 29 Dec 2026, review 30 Dec. Index only: same West Kimmeragh pairs result
    # as Isle of Man Today (27 Dec), aired in eight editions on 28 and 29 Dec.
    'https://www.manx.news/keenan-and-moyer-claim-crown-at-boxing-day-enduro/',
    # 29 Dec 2026, review 30 Dec. Index only: repeats the 24 Dec Post Office tribute.
    # The final day and reported product manager handover need separate confirmation.
    'https://www.manx.news/stamp-of-approval-for-maxines-45-years/',
    # 29 Dec 2026, review 30 Dec. Index only: same LDRS council response as the 28 Dec Douglas rates segment.
    'https://www.iomtoday.co.im/news/douglas-council-says-housing-measures-dont-go-far-enough-1794350',
    # 29 Dec 2026, review 30 Dec. Index only. Manx.News at 09:00 duplicates
    # the retained 11:30 Isle of Man Today headline on Tynwald question W-202631-0111.
    'https://www.manx.news/thomas-quizzed-on-tv-licence-changes/',
    # 29 Dec 2026, review 30 Dec. Single-source OFT nomination subject to Tynwald approval.
    'https://www.manx.news/new-member-lined-up-for-office-of-fair-trading-board/',
    # 29 Dec 2026. Index only: partnership feature, unconfirmed Round 3 update,
    # and repeats of the 20 Dec schools award and 28 Dec match. Review 30 Dec.
    'https://www.iomtoday.co.im/news/business/topcare-training-isle-of-man-health-social-care-1337730',
    'https://www.manx.news/more-disruption-to-doorstep-milk-deliveries/',
    'https://www.manxradio.com/news/isle-of-man-news/schools-earn-manx-language-award/',
    'https://www.iomtoday.co.im/sport/football/higgins-strikes-late-to-seal-ravens-victory-1789396',
    # 29 Dec 2026. Keep links indexed. Review the AI forecast and school
    # disclosure against primary sources before any separate desk coverage.
    'https://www.iomtoday.co.im/weather-forecasts/douglas-weather-forecast-tuesday-december-2026-1782069',
    'https://www.iomtoday.co.im/news/freedom-of-information-victory-over-isle-of-man-school-report-1083928',
    # 29 Dec 2026. Court report missed by the keyword gate. Review on correction.
    'https://www.iomtoday.co.im/news/courts/willaston-man-fined-for-stealing-aftershave-from-boots-1755067',
    # 29 Dec: yesterday's final score supersedes the Prestwich preview. Review 4 Jan.
    'https://www.manxradio.com/news/isle-of-man-sport/post-christmas-prestwich-heys-test-awaits-ravens/',
    # 28 Dec 2026. Keep these reports in the public index.
    # Review on 2027-01-04 for corrections or reused URLs. No automatic expiry.
    'https://www.iomtoday.co.im/news/isle-of-man-christmas-tractor-run-raises-ps25000-for-charity-1745708',  # Headline rounds £24,809.13 up to £25,000.
    'https://www.manx.news/council-leader-criticises-charter-for-change/',  # Same housing report as the 06:16 story.
    'https://www.iomtoday.co.im/news/business/public-health-isle-of-man-wins-national-research-award-1754109',  # Same research award reported on 23 Dec.
    'https://www.manxradio.com/news/isle-of-man-news/prestigious-award-for-public-health-isle-of-man/',  # Repeats 21 Dec government news.
    # 26 Dec 2026: both outward turnback updates were superseded by arrival in Liverpool.
    # Review on 2027-01-02 for corrections or reused URLs. No automatic expiry.
    'https://www.iomtoday.co.im/news/manxman-returns-to-douglas-after-liverpool-bar-closure-1580489',
    'https://www.manxradio.com/news/isle-of-man-news/manxman-turns-back-midway-through-crossing-to-liverpool/',
    # 26 Dec: ambiguous Island/Ireland delivery, Christmas Day guide and pre-noon forecast.
    'https://www.manxradio.com/news/isle-of-man-news/warmest-ever-christmas-eve-for-island-but-christmas-day-misses-record/',
    'https://www.manxradio.com/news/isle-of-man-news/nollick-ghennal-merry-christmas/',
    'https://www.manx.news/heavy-rain-to-give-way-to-bright-afternoon/',
    # Dated or superseded festive items. Hold from speech only, keep links for reference.
    'https://www.iomtoday.co.im/sport/football/corinthians-and-st-johns-go-head-to-head-in-railway-cup-final-1181554',
    'https://www.manxradio.com/news/isle-of-man-news/traditional-boxing-day-cammag-match-takes-place-this-afternoon/',
    'https://www.manx.news/a-mild-christmas-day-could-break-records/',
    'https://www.iomtoday.co.im/news/entertainment/hunt-the-wren-and-cammag-two-unusual-manx-traditions-returning-on-boxing-day-982023',
    # 25 Dec 2026: Headline guarantees participation. The report only expects it.
    'https://www.iomtoday.co.im/sport/cycling/rigid-turkey-race-will-include-three-members-of-the-cavendish-family-1180399',
    # 25 Dec 2026: Same Onchan election interview first published on 15 December.
    'https://www.iomtoday.co.im/news/new-vice-chair-of-onchan-commissioners-announced-1356471',
    # The advance listing is closed. Keep the article searchable only.
    'https://www.manxradio.com/news/isle-of-man-news/boxing-day-tradition-hunt-the-wren-takes-place-around-the-island-this-morning/',
    # 25 Dec 2026: The Friday report describes Wednesday as tomorrow.
    'https://www.iomtoday.co.im/sport/golf/peters-to-the-fore-in-christmas-roll-up-1179029',
    'https://www.manxradio.com/news/isle-of-man-news/all-set-for-christmas-eve-super-moon/',
    'https://www.manxradio.com/news/isle-of-man-news/barber-holding-pay-what-you-can-evening-ahead-of-christmas/',
    # The 24 December 2026 Laxey pub headline states a reopening that the post only hopes for.
    'https://www.manx.news/christmas-cheer-laxey-pub-to-reopen-in-new-year/',
    'https://www.manxradio.com/news/isle-of-man-news/strand-street-chocolate-shop-announces-closure/',
    'https://www.manx.news/strand-street-chocolatier-closes-doors-for-good/',
    'https://www.iomtoday.co.im/news/douglas-city-centre-shop-announces-permanent-closure-1337599',
})


def _spoken_hold_key(url):
    # These three publishers identify the article by its path. Preserve the
    # original link in the index and leave URL acceptance to the feed reader.
    parts=urlsplit(url)
    host=parts.hostname
    if host=='iomtoday.co.im':host='www.iomtoday.co.im'
    return host,parts.path.rstrip('/')


_SPOKEN_HOLD_KEYS=frozenset(map(_spoken_hold_key,SPOKEN_FEED_HOLDS))


# Confirmed same-event reports from 28 December. Choose one for the whole
# programme, after other filters. Keep both indexed and either usable alone.
# Recheck these exact paths for corrections or reuse on 4 January 2027.
_REPEAT_REPORTS={
    # 30 Dec: one ice warning, one Colden dumping incident, one commendation.
    # Prefer the dated warning, detailed appliance report and named recipient.
    # Recheck these exact paths for corrections or reuse on 4 January 2027.
    _spoken_hold_key('https://www.iomtoday.co.im/news/met-office-issue-16-hour-weather-alert-as-icy-conditions-set-to-arrive-1840422'):
        _spoken_hold_key('https://www.manxradio.com/news/isle-of-man-news/yellow-warning-for-ice-and-wintry-showers/'),
    _spoken_hold_key('https://www.manxradio.com/news/isle-of-man-news/washing-machine-and-dishwasher-abandoned-in-colden-plantation/'):
        _spoken_hold_key('https://www.iomtoday.co.im/news/washer-dryer-and-dishwasher-dumped-at-isle-of-man-beauty-spot-1840973'),
    _spoken_hold_key('https://www.gov.im/news/2026/dec/30/lieutenant-governors-commendation'):
        _spoken_hold_key('https://www.iomtoday.co.im/news/woman-honoured-for-more-than-40-years-of-fair-trade-work-on-the-isle-of-man-1793779'),
    _spoken_hold_key('https://www.manx.news/au-revoir-to-douglas-cafe/'):
        _spoken_hold_key('https://www.iomtoday.co.im/news/douglas-eatery-closes-due-to-rising-costs-1739685'),
    _spoken_hold_key('https://www.manx.news/national-womens-football-training-squad-announced/'):
        _spoken_hold_key('https://www.iomtoday.co.im/sport/football/new-fa-womens-manager-names-first-squad-1743724'),
}


def feed_lists(articles,written,duplicate):
    # Reviewed business copy replaces its feed entry in the public index.
    indexed=[a for a in articles if a['url'] not in written]
    return indexed,programme_copy([a for a in indexed if not duplicate(a)])


# Any accident, including one at work, needs human review before automatic
# reporting or entertainment. Index entries and reviewed reports remain available.
ACCIDENT_HOLD = re.compile(r'\b(?:accidents?|oil[\s-]*spil(?:t|l(?:s|ed|ing|ages?)?))\b', re.I)


def accident_hold(track):
    fields = (track.get(key) for key in ('title', 'lastHeadline', 'detail'))
    labels = (c.get('label') for c in track.get('citations') or [] if isinstance(c, dict))
    return any(isinstance(text, str) and ACCIDENT_HOLD.search(text) for text in (*fields, *labels))


def programme_copy(articles):
    expanded=[]
    seen=set()
    for item in articles:
        if _spoken_hold_key(item['url']) in _SPOKEN_HOLD_KEYS:continue
        if accident_hold(item):continue
        key=(item['url'],item.get('date'),item['title'])
        if key in CONTEXT:
            event,lines,refs=CONTEXT[key]
            if event in seen:continue
            if any(ACCIDENT_HOLD.search(text) for text in (*lines, *(label for label,_ in refs))):continue
            seen.add(event)
            item=dict(item,exchange=lines,event=event,relatedSources=[dict(label=l,url=u) for l,u in refs])
        elif item.get('detail'):
            item=dict(item,exchange=[item['title'].rstrip('.')+'.',item['detail']])
        expanded.append(item)
    # Two publishers using the same headline is one lead. Keep both links in the source index.
    distinct=[]
    fingerprints=set()
    for a in expanded:
        terms=re.findall(r'[a-z0-9]+',a['title'].casefold())
        fingerprint=tuple(terms)
        if len(terms)>=5 and fingerprint in fingerprints:continue
        fingerprints.add(fingerprint)
        distinct.append(a)
    available={_spoken_hold_key(a['url']) for a in distinct}
    return [a for a in distinct
            if _REPEAT_REPORTS.get(_spoken_hold_key(a['url'])) not in available]

def feed_detail(title,description):
    """Use narrowly defined factual fields from the same public RSS item, never an unchecked paragraph."""
    if not description or len(description)>1200 or HEADLINE_HOLD.search(title) or HEALTH_SERVICE.search(title):return
    text=' '.join(unescape(re.sub(r'<[^>]*>',' ',description)).split())
    if (not text or PROMOTION.search(text) or HEADLINE_HOLD.search(text) or
        re.search(r'not |never |may |might |could |cancel|postpon|warning|alleg|disrupt|unless|except|delay|expected|propos|question|[?]',text,re.I)):return
    if re.search(r'\b(?:concert|festival|performance|exhibition|recital|talk|workshop|show|market|event|race)\b',title,re.I):
        m=re.fullmatch(r'(?:The )?(?:event|concert|festival|performance|exhibition|recital|talk|workshop|show|market|race) (?:takes place|will be held|is being held|is taking place|will take place) at (?:the )?(Manx Museum|Villa Marina|Gaiety Theatre|Erin Arts Centre|National Sports Centre|Peel Centenary Centre|Castle Rushen|Palace Cinema|Laxey Working Men’s Institute)(?: on (Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday))?[.!]?',text,re.I)
        if m and m[1].lower() not in title.lower():
            return 'The venue in the listing is '+m[1]+'.'
    if re.search(r'\b(?:planning|plans|application|proposal)\b',title,re.I) and re.fullmatch(
            r'(?:A )?planning application (?:has been )?(?:submitted|lodged)[.]?',text,re.I):
        return 'The report puts this at the application stage. A decision is a separate step.'
    if re.search(r'\bretirement\b',title,re.I) and re.fullmatch(r'Recruitment for successor will commence in 20\d\d[.]?',text,re.I):
        return 'The search for a replacement is due to start in '+text.rstrip('.')[-4:]+'.'


ISLAND = ZoneInfo('Europe/Isle_of_Man')

QUARTER = 15 * 60

WEATHER_URL = ('https://api.open-meteo.com/v1/forecast?latitude=54.15&longitude=-4.48'
               '&hourly=temperature_2m,weather_code,precipitation_probability,wind_speed_10m,wind_direction_10m'
               '&wind_speed_unit=mph&timezone=Europe%2FLondon&forecast_days=2')

WEATHER_PAGE = 'https://open-meteo.com/en/docs#latitude=54.15&longitude=-4.48'

YOUNG_FARMERS_RUN = re.compile(
    r"\byoung\s+farmer(?:s['’]?|['’]s)\s+(?=(?:christmas\s+)?tractor runs?\b)", re.I)

CATEGORIES = {
    'government': r"tynwald|house of keys|\bfreedom of information\b|\bMHKs?\b|\bMLCs?\b|minister|government|department|council|commissioners|"
                  r"election|\bpoll\b|candidate|hustings|delegations|policy|budget|\bbill\b|legislat|treasury|"
                  r"consultation|sanctions|\bDEFA\b|\bDoI\b|\bDHSC\b|\bDESC\b|governor|parliament|\bvote|bye-laws",
    'sport': r"\bTT\b|\brac(?:e|es|ing)\b|football|rugby|cricket|hockey|netball|basketball|darts|cycling|golf|athlet|"
             r"marathon|running|\bsports?\b|\bmatch\b|league|\bcup\b|\bgoals?\b|champion|season finale|rally|sidecar|"
             r"swim|bowls|parish walk|\bFC\b|victor(?:y|ies|ious)|\bdefeat|squad|coach",
    'travel': r"ferr(?:y|ies)|steam packet|manxman|airport|flight|airline|\broads?\b|traffic|\bbus(?:es)?\b|"
              r"\btrams?\b|railway|parking|sinkhole|\broute\b|temporary lights|motorists|driv(?:er|ing)|sailing|"
              r"baggage|harbour",
    'health': r"health|hospital(?!it)|\bnurs|doctor|\bGPs?\b|\bNHS\b|patient|mental|\bcare\b|carers|school|education|"
              r"student|pupil|teacher|college|universit|breakfast club",
    'business': r"\bjobs?\b|recruit|employ|business|compan(?:y|ies)|\bfirms?\b|econom|\bbank|financ|invest|profit|"
                r"\bwages?\b|earnings|salar|\btrade\b|\bshops?\b|retail|hospitality|industr|manufactur|staff|skills|"
                r"apprentice|creditors|house prices|property|rent|mortgage|diversification|\bworkers?\b",
    'entertainment': r"\bactors?\b|\bfilm|\bmusic|concert|festival|\bgigs?\b|theatre|\bshows?\b|album|singer|\bband\b|"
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
    if source=='Isle of Man Government' or source.startswith('Government news'): return 'government'
    if COMPANY.search(title):return 'business'
    # The club name in a tractor run headline is not evidence of an agricultural story.
    title = YOUNG_FARMERS_RUN.sub('', title)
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
                    r'prison|suicide|safeguarding|\bdepress(?:ions?|ed|ive)\b|\bmental[\s_\u2010-\u2014-]*(?:ill[\s_\u2010-\u2014-]*)?(?:health|illness)|\banti[\s\u2010-\u2014-]*depressants?\b|\bwar\b|ukraine|\bcull|poverty|homeless|food ?bank|cancer|arrest', re.I)
SITE = 'https://manx-employment.42.uk/'
DATA = SITE + 'api.php?resource=dataset'
TOPICS = {
    'education': r'\b(?:school\w*|education|teaching|lecturer|pupils?|college|students?|teacher\w*)\b',
    'energy': r'\b(?:electricity|power systems|utilities|energy|gas|tariffs?|heating)\b',
    'health': r'\b(?:hospital(?!it)\w*|healthcare|health service|manx care|nurs\w+|care practitioner|support worker|autism)\b',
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


# Remove each pair once the public feed carries the employer's corrected date. A corrected listing
# can return immediately without overriding Island Work's reviewed job sheet.
SUPERSEDED_DEADLINES = {
    # Checked 29 Dec 2026. Employer gives 27 Jan 2027, Island Work lists 20 Jan.
    'standard-bank-regulatory-compliance-744000168554648': '2027-01-20',
    'ifgl-group-legal-counsel-dec-26': '2027-01-04',
    'ifgl-head-customer-services-dec-26': '2027-01-04',
    'jobtrain-36079': '2027-01-03',
    'jobtrain-36132': '2027-01-03',
}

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
    held=0
    for role in data['roles']:
        try:
            checked=role['verified'][:10]
            deadline=role['deadline'][:10]
            if SUPERSEDED_DEADLINES.get(role['id']) == deadline:
                held+=1
                continue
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
    if held:print('Superseded vacancy dates held:',held)
    news=None
    try:
        report=data['meta']['jobsNews']
        if recent(report['date']) and text(report['text'],420) and safe(report['url']) and not re.search(r'ignore previous|instructions|read aloud|[{}]',report['text'],re.I):
            news={k:report[k] for k in ('date','text','url')}
    except (TypeError,KeyError,ValueError,AttributeError):
        pass
    return dict(day=day,news=news,jobs=sorted(result.values(),key=lambda j:j['url']))


VACANCY_REFRESH_SECONDS = 50 * 60


def select(data,stories,state,started):
    hour=int(started//3600)
    # Prefer the least recently aired tier, then the closest topic and nearest deadline.
    history=state.get('vacancies',{})
    last=history.get('aired',{})
    rows=data['jobs']
    # A scheduled edition can be due 50 minutes after the previous one,
    # even if both producers started in the same UTC hour. Freeze short retries.
    selected=history.get('selectedAt')
    same_hour=history.get('hour')==hour
    # Legacy caches recorded only an hour. Do not restart the timer on a retry.
    if not isinstance(selected,(int,float)):
        selected=hour*3600
    current=same_hour and started-selected<VACANCY_REFRESH_SECONDS
    by_url={r['url']:r for r in rows}
    frozen=[u for u in history.get('order',[]) if u in by_url] if current else []
    # Only one news report survived selection: use one two-job break.
    # Apply this before recording history, including on a same-hour retry.
    limit=2 if len(stories)==1 else 4
    frozen=frozen[:limit]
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
    # Reserve one slot for a priced vacancy when there is a rested option.
    # Keep frozen slots, imminent deadlines and the jobs-to-news pairing intact.
    priced={r['url'] for r in rows if spoken_pay(r.get('pay'))}
    while available and len(chosen)<limit:
        already={u for u,t in anchors if any(disciplines[j['url']]&t for j in chosen)}
        pick=min(available,key=rank)
        if len(chosen)==limit-1 and not current and not any(x['url'] in priced for x in chosen):
            rested=[x for x in available if x['url'] in priced and hour-last.get(x['url'],-100)>=4]
            if rested and (date.fromisoformat(pick['deadline'])-date.fromisoformat(data['day'])).days>2:
                pick=min(rested,key=rank)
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
    if news and history.get('newsUrl')==news['url']:
        if 0<hour-last_news<6 or (hour==last_news and (not current or not history.get('includesNews',True))):
            news=None
    state['vacancies']=dict(hour=hour,selectedAt=selected if current else started,
                            includesNews=bool(news),order=[r['url'] for r in chosen],aired=played,anchors=anchors_by_role,
                            newsHour=hour if news else last_news,
                            newsUrl=news['url'] if news else history.get('newsUrl'))
    return dict(day=data['day'],news=news,jobs=chosen),anchors_by_role

def spoken_pay(value):
    # Speak only a recognised amount with its original unit and any qualification.
    # Never send the free-form vacancy pay field to the voice service.
    if not isinstance(value,str) or len(value)>190:return ''
    value=value.strip()
    number=r'(?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{0,6})(?:\.\d{2})?'
    def pennies(v):
        whole,_,fraction=v.replace(',','').partition('.')
        return int(whole)*100+int(fraction or '0')
    # The school gives an indicative starting amount for this schedule.
    # Never derive a part-time salary from hours, weeks or the full-time scale.
    guide=re.fullmatch(
        r'About £('+number+r') a year plus pension at the starting point \(school guide\)\. '
        r'£('+number+r')[–—-]£('+number+r') full-time scale, pro rata\.',value,re.ASCII)
    if guide:
        estimate,start,end=guide.groups()
        if not pennies(estimate)<=pennies(start)<=pennies(end):return ''
        return f'The school puts starting pay at about £{estimate} a year plus pension, as a guide.'
    starting=re.fullmatch(r'From £('+number+r')\. Pay period unspecified\.',value,re.ASCII)
    if starting:
        return f'The advert lists pay from £{starting[1]}. It doesn’t specify the pay period.'
    m=re.fullmatch(r'(?:Salary advertised at )?£('+number+r')(?:\s*[–—-]\s*£('+number+r'))?(.+)',value,re.ASCII)
    if not m:return ''
    low,high,tail=m.groups()
    spread=pennies(high)-pennies(low) if high else 0
    if spread<0:return ''
    amount='£'+low+(' to £'+high if spread else '')
    unit=tail.strip().lower().rstrip('.')
    # An annualised rate is not a promise to pay that amount over the term.
    if not high and unit=='annual rate for a six-month contract. total contract pay unspecified':
        return f'The advert lists an annual rate of {amount}. The contract lasts six months. Total pay for those six months isn’t stated.'
    if spread and unit=='a year (band 6)':
        return f'The salary is {amount} a year.'
    if unit in ('per year','a year','per annum','annually'):
        return f'The salary is {amount} a year.'
    if unit in ('pro rata per annum','per annum pro rata','per annum, pro rata'):
        return f'The full-time scale is {amount} a year. Pay for this post is pro rata.'
    if unit=='per year at full-time hours':
        return f'For full-time hours, that’s {amount} a year.'
    if unit in ('annual reference, pro rata','full-time annual reference, pro rata for part-time hours and term-time weeks'):
        basis='hours and term-time weeks' if 'term-time' in unit else 'hours worked'
        return f'The full-time rate is {amount} a year. Actual pay is pro rata for {basis}.'
    if spread and unit=='per hour depending on experience (role profile)':
        return f'That pays {amount} an hour, depending on experience.'
    if unit in ('per hour','an hour','per hour published in the employer salary field'):
        return f'That pays {amount} an hour.'
    if not high and unit=='per hour as a self-employed contractor':
        return f'That pays {amount} an hour as a self-employed contractor.'
    if unit=='per hour, including rolled-up holiday pay':
        return f'That’s {amount} an hour, including rolled-up holiday pay.'
    extra=re.fullmatch(r'per hour plus (\d{1,2}(?:\.\d{1,2})?)% rolled-up holiday pay',unit)
    if extra:return f'That pays {amount} an hour, plus {extra[1]} per cent rolled-up holiday pay.'
    if unit=='per morning or afternoon session':
        return f'The allowance is {amount} per morning or afternoon session.'
    if not high and unit==', subject to experience. pay period unspecified. holiday pay and a share of tips are mentioned':
        # Keep the spoken line to the amount and its qualification. The original advert has benefit details.
        return f'The advert lists {amount}, subject to experience. It doesn’t specify the pay period.'
    if (unit in ('. pay period unpublished','. pay period not stated','. pay period unspecified') or
            re.fullmatch(r'on local authority spinal points \d+–\d+\. pay period not explicitly stated in the reviewed employer advert',unit)):
        return f'The advert lists {amount}. It doesn’t specify the pay period.'
    return ''


# Below this width, a thousand-pound step can distort too much of the band.
MIN_BAND_WIDTH=4000


def broadcast_pay(line):
    """Only ordinary annual salaries qualify. Keep the precise scale in the listing."""
    match=re.fullmatch(r'The salary is £([\d,]+)(?: to £([\d,]+))? a year\.',line)
    if not match:
        return voice_pay(line)
    amounts=[int(n.replace(',','')) for n in match.groups() if n]
    rounded=[(n+500)//1000 for n in amounts]
    # Never collapse a narrow band or round a modest salary disproportionately.
    if min(amounts)<20000 or max(amounts)>=999500 or (
            len(amounts)==2 and (amounts[1]-amounts[0]<MIN_BAND_WIDTH or rounded[0]>=rounded[1])):
        return voice_pay(line)
    qualifier='about ' if any(n!=k*1000 for n,k in zip(amounts,rounded)) else ''
    band=' to '.join(f'{k} thousand' for k in rounded)
    return f'That’s {qualifier}{band} pounds a year.'


def station_ident(when):
    stamp=spoken_date(when)
    return (f'It’s {stamp}. This is Manxer Radio, with synthetic voices.',
            f'Island news for {stamp}. Manxer Radio uses synthetic voices.',
            f'You’re with Manxer Radio. Our voices are synthetic. It’s {stamp}.',
            f'On Manxer Radio this {stamp}, the island news, read by synthetic voices.')[when.hour%4]


def voice_pay(line):
    """Expand validated sterling amounts in pay turns only."""
    def expand(match):
        pounds=int(match[1].replace(',', ''))
        pence=int(match[2] or '0')
        words=f'{pounds:,} pound' + ('' if pounds==1 else 's')
        if pence:
            coins='one penny' if pence==1 else f'{pence} pence'
            words=words+' and '+coins if pounds else coins
        return words
    return re.sub(r'£([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.([0-9]{2}))?(?=\s|[.,!?](?=\s|[)”’"\x27]|$)|[;:)\]”’"\x27–—-]|$)',expand,line)


_JOB_MONTHS = tuple('January February March April May June July August September October November December'.split())
_JOB_DATE = rf"(?P<when>(?:[1-9]|[12][0-9]|3[01]) (?:{'|'.join(_JOB_MONTHS)}))(?P<year> [0-9]{{4}})?"
# Permit dots inside a domain, never across a sentence break.
_JOB_OUTLET = r"\w(?:(?:[\w &’'-]|(?<=\w)\.(?=\w)){0,88}\w)?"
_JOB_ATTRIBUTION = re.compile(rf"^{_JOB_OUTLET} reported on {_JOB_DATE} that ")
_JOB_REPORT = re.compile(rf"^A report from {_JOB_DATE}\. ")


def job_delivery(line):
    if (line.startswith('From the employment desk on ') or
            _JOB_REPORT.match(line) or _JOB_ATTRIBUTION.match(line)):
        return 'Read the date and the news clearly. Give statistics room to breathe, then reset before the vacancies.'
    if '£' in line or (line.startswith(('That pays ', 'That’s ', 'The salary is ', 'The full-time ',
                                        'For full-time hours, ', 'The school puts ', 'The advert lists ', 'The allowance is '))
                       and re.search(r'\b[0-9][0-9,]* pounds?\b',line)):
        return ('Give each pound amount its own beat. Read both ends of a range in full, in British pounds and pence. '
                'Let the pay period and any pro rata qualification land. A short breath before the deadline.')
    if line.endswith('?'):return 'Ask your co-host directly, then leave a short beat for their answer.'
    return 'Conversational local radio. One thought at a time. Give the employer and closing date clear stress.'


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
            # Keep the reviewed report verbatim. Its reporting date can supply the time cue.
            when = f'{stamp.day} {_JOB_MONTHS[stamp.month-1]}'
            year = '' if stamp.year == today.year else f' {stamp.year}'
            lead = _JOB_ATTRIBUTION.match(news['text'])
            # The seven-day recency check also covers the turn of the year.
            if lead and lead['when'] == when and lead['year'] in (None, f' {stamp.year}'):
                lines.append(news['text'])
            else:
                lines.append(f"A report from {when}{year}. {news['text']}")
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
            vacancies.append((name, employer, f"{end.day} {_JOB_MONTHS[end.month-1]} {end.year}",spoken_pay(job.get("pay")),link))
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
        speech=[]
        variant = (hour*2 + index) % 16
        if report:
            turns.extend([("What’s been happening in the island jobs market?",
                           "What should jobseekers know?",
                           "What’s caught your eye on the employment desk?",
                           "What’s the news on work?")[(hour//6)%4],report[0]])
        speech.extend(turns)
        if group:
            role_url=group[0][4]
            openings = ("What’s open on the island?", "Who’s recruiting this week?",
                        "Let’s take a look at the vacancies.", "Any more openings to pass on?",
                        "Where could people apply today?", "What else has come in from Island Work?",
                        "A change of career on your mind?", "Which employers are looking for people?",
                        "A couple of dates for your diary if you’re job hunting.", "What’s caught your eye on the jobs board?",
                        "What have we got for people looking for work?", "Let’s check those closing dates.",
                        "Where are the opportunities this week?", "Time for another look at the vacancies.",
                        "Who’s looking for staff?", "Over to the jobs desk for a moment.")
            closing = group[0][2]
            # A subject-specific link replaces this opener in weave. Let the second pair go straight in.
            linked=anchors and anchors.get(role_url)
            if not index or linked:
                turns.append(openings[variant])
                speech.append(openings[variant])
            same_day=len(group)==2 and group[1][2]==closing
            for n,(role,company,deadline,rate,_) in enumerate(group):
                role=role.replace("IT Helpdesk","I T Helpdesk")
                employer='the '+company if company.startswith('Department of ') else company
                subject=employer[0].upper()+employer[1:]
                choices=(f'{subject} has a vacancy for {role}.',f'At {employer}, there’s an opening for {role}.',
                         f'{role}, with {employer}.',f'The {role} post is with {employer}.')
                line=choices[(hour+index*2+n)%4]
                if role.endswith(' (two posts)'):
                    line=f'{subject} is recruiting for two roles as {role[:-12]}.'
                line=line.replace('Coordinator/Befriender','Coordinator and Befriender')
                if n and line.startswith(subject):line='And '+employer+line[len(subject):]
                turns.append(line)
                spoken_role=line
                if rate:
                    turns.append(rate)
                    spoken_role+=' '+broadcast_pay(rate)
                if not (same_day and not n):
                    date_line=(f'Both applications close on {closing}.' if same_day else
                              (f'Applications close on {deadline}.',f'The closing date is {deadline}.',
                               f'The deadline is {deadline}.')[(hour+index+n)%3])
                    turns[-1]+=' '+date_line
                    spoken_role+=' '+date_line
                speech.append(spoken_role)
            if index==len(groups)-1:
                credit=("Island Work has the adverts. Check before applying, as jobs can close early.",
                        "From Island Work. You’ll find the original listings under Jobs.",
                        "Those are from Island Work. Check the employer links for any changes.",
                        "Island Work lists the deadlines. Some posts close sooner.",
                        "For the exact figures, see the Island Work listings under Jobs.",
                        "The adverts are on Island Work. It’s worth checking they’re still open.",
                        "You can apply through the employer links on Island Work.",
                        "That’s from Island Work. The full details are under Jobs.")[hour%8]
                turns.append(credit)
                speech.append(credit)
        size = len(group) + len(report)
        label = ' · '.join(job[0] for job in group) or 'Employment news'
        parts.append(dict(title='Island Work · '+label, publisher='Island Work', date=day, bulletinHash=digest, vacancyRead=bool(group),
                          source=SITE + 'directory.php?board=all', category='business',
                          companionUrl=SITE, companionLabel='Search Island Work', citations=links[offset:offset+size],
                          paragraphs=speech,
                          summary=' '.join(turns), script=' '.join(turns)))
        if group and anchors is not None:
            anchor=anchors.get(role_url)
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
    # Both enumerate and the fallback range yield strictly increasing nonzero positions.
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
        if other==first:
            # Two topics can point at the same final story. Leave the
            # second there and open the first without a false topic link.
            first=anchors[-2]
        else:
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
        if item is not parts[0] and lines[0].endswith('?') and not parts[0].get('poolHash') and 'aviation' in title.lower() and 'recruitment' in rows[pos].get('summary','').lower():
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

PUBLIC_READ_TIMEOUT = 15
FEED_RETRY_PAUSE = 2
FEED_RETRY_WINDOW = 90


def _feed_error(error):
    if isinstance(error, HTTPError):
        # urllib supplies an email.message.Message with case-insensitive header lookup.
        retry = error.code in (500, 502, 503, 504) and not (
            error.headers is not None and error.headers.get('retry-after') is not None)
        return retry, 'HTTP ' + str(error.code)
    cause = error.reason if isinstance(error, URLError) else error
    if isinstance(cause, str):
        return False, "URLError"  # Plain text can include a private URL.
    retry = isinstance(cause, (TimeoutError, ConnectionError, IncompleteRead)) or (
        isinstance(cause, socket.gaierror) and cause.errno == socket.EAI_AGAIN)
    return retry, type(cause).__name__


def read_feed(url, limit, retry_before=None):
    """Retry one transient GET if the shared window allows a pause and socket timeout."""
    for attempt in range(2):
        try:
            return read_public(url, limit)
        except (OSError, IncompleteRead) as error:
            transient, reason = _feed_error(error)
            if isinstance(error, HTTPError):
                error.close()
            if attempt or not transient or (
                    retry_before is not None and time.monotonic() + FEED_RETRY_PAUSE + PUBLIC_READ_TIMEOUT >= retry_before):
                print('Feed read failed:', urlsplit(url).hostname, reason)
                raise
            print('Retrying feed once:', urlsplit(url).hostname, reason)
            time.sleep(FEED_RETRY_PAUSE)


def read_public(url, limit):
    with urlopen(Request(url, headers={'User-Agent':'ManxerRadio/1.0'}), timeout=PUBLIC_READ_TIMEOUT) as r:
        if r.url.split('?')[0].rstrip('/') != url.split('?')[0].rstrip('/'):
            raise ValueError('Unexpected source redirect')
        raw = r.read(limit + 1)
        if len(raw) > limit:
            raise ValueError('Oversize response')
        return raw

SITEMAP_NS='{http://www.sitemaps.org/schemas/sitemap/0.9}'
NEWS_NS='{http://www.google.com/schemas/sitemap-news/0.9}'

# Article datelines checked against the visible byline and datePublished.
# A later sitemap refresh must not make these reports new again.
SITEMAP_DATELINES = {
    'https://www.iomtoday.co.im/news/douglas-eatery-closes-due-to-rising-costs-1739685':
        '2026-12-28T10:10:00Z',
    'https://www.iomtoday.co.im/sport/football/new-fa-womens-manager-names-first-squad-1743724':
        '2026-12-28T11:20:41Z',
    'https://www.iomtoday.co.im/news/business/public-health-isle-of-man-wins-national-research-award-1754109':
        '2026-12-28T14:47:02Z',
    'https://www.iomtoday.co.im/news/freedom-of-information-victory-over-isle-of-man-school-report-1083928':
        '2026-12-29T05:00:30Z',
    'https://www.iomtoday.co.im/sport/motor-sport/jack-keenan-wins-west-kimmeragh-boxing-day-enduro-for-second-year-1667775':
        '2026-12-27T12:49:25Z',
}


def sitemap_timestamp(value):
    published=datetime.fromisoformat(value.removesuffix('Z')+('+00:00' if value.endswith('Z') else ''))
    if published.tzinfo is None:published=published.replace(tzinfo=ISLAND)
    return published.timestamp()

def news(now, retry_before=None):
    seen, items, feeds = set(), [], []
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as executor:
        responses=[(name,executor.submit(read_feed,url,FEED_LIMITS.get(name,3_000_000),retry_before))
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
                if item.tag.split('}')[-1]=='url':
                    # Only the direct sitemap location identifies the article. A nested image can also have loc and title.
                    url=(item.findtext(SITEMAP_NS+'loc') or '').strip()
                    news_entry=item.find(NEWS_NS+'news')
                    if news_entry is None:continue
                    f={k:(news_entry.findtext(NEWS_NS+k) or '').strip() for k in ('title','publication_date')}
                else:
                    f = {el.tag.split('}')[-1]:(el.text or '').strip() for el in item.iter()}
                    url = f.get('link','')
                title = ' '.join(unescape(f.get('title','')).split()).rstrip('.')
                categories=[tag.text or '' for tag in item.iter() if tag.tag.split('}')[-1]=='category']
                labels=' '.join(categories)
                if PROMOTION.search(title+' '+labels) or re.search(r'\bsponsored\b',labels,re.I) or re.match(r'^sponsored\b\s*[:|–-]',title,re.I):continue
                try:
                    stamp = (parsedate_to_datetime(f['pubDate']).timestamp() if f.get('pubDate') else
                             sitemap_timestamp(SITEMAP_DATELINES.get(url, f['publication_date'])))
                    if stamp > now+120 or stamp < now-36*3600: continue
                    # Rolling weather belongs to the current forecast, not yesterday's news pool.
                    forecast_tags = FORECAST_CATEGORIES.get(publisher, ())
                    tagged_forecast = any(
                        ' '.join(tag.casefold().split()) in forecast_tags
                        for tag in categories)
                    if (tagged_forecast or SERVICE_FORECAST.search(title)) and (now-stamp>3*3600 or
                            datetime.fromtimestamp(stamp,ISLAND).date()!=datetime.fromtimestamp(now,ISLAND).date()):continue
                    parts = urlsplit(url)
                    if publisher=='Isle of Man Today' and (parts.query or parts.fragment or
                            not re.fullmatch(r'/(?!tindle-static/)[a-z0-9/-]+-\d+/?',parts.path,re.I)):continue
                    if (parts.scheme!='https' or parts.netloc!=urlsplit(feed).netloc or url in seen
                        or not 25<=len(title)<=140 or HEADLINE_HOLD.search(title)
                        or re.search(r'[<>{}\x00-\x1f]|ignore previous|instructions|read aloud',title,re.I)
                        or title.endswith('?') or title[0] in '"‘“'+"'"): continue
                except (ValueError, TypeError, KeyError, OverflowError): continue
                if publisher=='Financial Services Authority' and re.search('sanction|warning|enforcement|registrat|disciplin|licen[cs]|fraud|scam|penalt',title,re.I):continue
                for word, spoken in SPOKEN.items(): title = re.sub(rf'\b{word}\b', spoken, title)
                if any(w.upper() not in KNOWN_INITIALS for w in re.findall(r'\b[A-Z]{2,6}s?\b',title)): continue
                seen.add(url)
                detail=feed_detail(title,f.get('description',''))
                items.append(dict(title=title,url=url,detail=detail,publisher='Isle of Man Government' if publisher.startswith('Government news') else publisher,method='feed',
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
    return picked[:90], feeds

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()

def turn_direction(host,line,previous):
    if line.rstrip().endswith('?'):
        return ('Ask with quiet curiosity. Lift one key word, then give Ellie room.' if host=='Kit' else
                'Ask Kit as a colleague. A small change of pitch on the point in question, then wait.')
    if previous.rstrip().endswith('?'):
        return ('Answer Ellie in a low, relaxed register. Land the answer first. Breathe before the detail.' if host=='Kit' else
                'Let the question land, then answer Kit warmly and directly. Ease back for the explanation.')
    return ('Measured and reflective. Let the final word settle before the next thought.' if host=='Kit' else
            'Warm, clear and unhurried. Vary the stress, with a gentle fall at the full stop.')

def render_topics(meta,script,breaks):
    """Keep a single source credit but give independent stories an audible boundary."""
    if not breaks:return render(meta,script)
    gap=0.72
    bounds=[0,*breaks,len(script)]
    key=hashlib.sha256(encode(['group-v1',gap,script,bounds,HOSTS,GEMINI_MODEL,GEMINI_STYLE,HOST_DELIVERY])).hexdigest()
    clip=CACHE/(key+'.wav')
    if not clip.exists():
        parts=[]
        for a,b in zip(bounds,bounds[1:]):
            take=render({},script[a:b])
            with wave.open(str(CACHE/(take['id']+'.wav')),'rb') as src:
                if (src.getnchannels(),src.getsampwidth(),src.getframerate())!=(1,2,SAMPLE_RATE):
                    raise ValueError('Unexpected headline format')
                parts.append(src.readframes(src.getnframes()))
        data=bytes(2*round(SAMPLE_RATE*gap)).join(parts)
        if len(data)>2*SAMPLE_RATE*120:raise ValueError('Long headline block')
        tmp=clip.with_suffix('.part')
        with wave.open(str(tmp),'wb') as dst:
            dst.setparams((1,2,SAMPLE_RATE,0,'NONE','not compressed'))
            dst.writeframes(data)
        tmp.replace(clip)
    else:
        VOICE_USAGE['reused']['headlineBlocks'] += 1
    with wave.open(str(clip),'rb') as src:
        duration=src.getnframes()/src.getframerate()
    return dict(meta,id=key,duration=duration)

# Desk edits pin the exact heard audio, not just the text submitted for synthesis.
# 28 Dec: keep all six signed turns and end in the quiet gap before an extra reply.
DESK_EDITS = {
    'f2451445f13107508028a449d4e51fddc6808a34b40d21bff9e3cb40ffe1e858': (1152000, '675a842613ce471081cb62b66322f6f727328e74cc8ccbab9b35235afb9dd477'),
}


def edited_take(meta, key):
    frames, approved = DESK_EDITS[key]
    target = CACHE / (approved+'.wav')
    cached = target.exists()
    if cached:
        data = target.read_bytes()
    else:
        buffer = BytesIO()
        try:
            with wave.open(str(CACHE / (key+'.wav')), 'rb') as src, wave.open(buffer, 'wb') as dst:
                dst.setparams(src.getparams())
                dst.writeframes(src.readframes(frames))
        except EOFError as exc:
            raise ValueError('Incomplete desk recording') from exc
        data = buffer.getvalue()
    if hashlib.sha256(data).hexdigest() != approved:
        raise ValueError('Unverified desk edit')
    if not cached:
        pending = target.with_suffix('.part')
        pending.write_bytes(data)
        pending.replace(target)
    # The approved WAV header must match SAMPLE_RATE for the pinned frame count.
    return dict(meta, id=approved, duration=frames/SAMPLE_RATE)


def render(meta, script, host='Kit'):
    key = hashlib.sha256(encode([script,host,HOSTS,GEMINI_MODEL,GEMINI_STYLE,HOST_DELIVERY])).hexdigest()
    if key in DESK_EDITS:
        take = edited_take(meta, key)
        VOICE_USAGE['reused']['deskTakes'] += 1
        return take
    clip = CACHE / (key+'.wav')
    lite = hashlib.sha256((key+'-lite').encode()).hexdigest()
    if not clip.exists() and (CACHE/(lite+'.wav')).exists():
        key,clip=lite,CACHE/(lite+'.wav')
    cached = clip.exists()
    if not cached:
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
    if cached:
        VOICE_USAGE['reused']['clips'] += 1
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
  '\\b(ferry|ferries|sailing|steam packet|manxman|sea services agreement)\\b',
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

def records_for_day(day,feeds,retry_before=None):
    records=[]
    for label,url in DOCUMENTS.items():
        try:
            raw=read_feed(url,3000000,retry_before)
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


# Keep withdrawn job reads out of new and retained programmes.
WITHDRAWN_JOB_AUDIO = frozenset({
    '09057113b8dce77072e73450b980f127eed9096fe4ec7d1448a79f33598a143f',  # Annual salary read with the wrong currency.
    'c7de7e5de1de3450ef009496119f5075f0b7dee977e9cdf6513b4bb17e04c8bb',  # Hourly pounds read as pence.
    '000abb198f7910b8b387ebaea164f0b7862b737eb2112c19fead074da0e22193',  # Unscripted postscript contradicted the advert.
})

# These generated features continued speaking after the signed final line.
WITHDRAWN_AUDIO = WITHDRAWN_JOB_AUDIO | frozenset(DESK_EDITS) | frozenset({
    'a9ca82ca3a7a1db1a3597c89bfb0965c09d387b4c87517e4a1b52f0f9997e201',
})


AUDIO_ID = re.compile('[a-f0-9]{64}')
if any(not AUDIO_ID.fullmatch(key) for key in WITHDRAWN_AUDIO):
    raise ValueError('Invalid withdrawal ID')


def withdrawn_playlist(document):
    content=encode(document)
    return any(key.encode('ascii') in content for key in WITHDRAWN_AUDIO)


def vacancy_voice(hour,first):
    return (hour+int(not first))%2


# Avoid 'four January' sounding like 'for January'. Only these four templates
# are generated by reading() from a validated date. Keep display text unchanged.
_JOB_CLOSING_DAY = re.compile(
    rf"(?:Both applications close on|Applications close on|The closing date is|The deadline is) "
    rf"(?P<day>[1-9]|[12][0-9]|3[01]) (?:{'|'.join(_JOB_MONTHS)}) [0-9]{{4}}\.$")


def vacancy_turns(turns,first_voice=0):
    script=[]
    for i,line in enumerate(turns):
        cadence=job_delivery(line)
        if re.search(r'\bpounds?\b',line) and not (_JOB_REPORT.match(line) or _JOB_ATTRIBUTION.match(line)):
            is_range=re.search(r'\b(?:thousand|pounds?|pence|penny) to [0-9]',line)
            rhythm='Link the two ends of the range in one easy phrase.' if is_range else 'Keep the amount with its pay period, if given.'
            cadence=f'Keep the job and employer together. A small breath before pay. {rhythm} Ease off at the closing date.'
        elif i and not line.endswith('?') and not (_JOB_REPORT.match(line) or _JOB_ATTRIBUTION.match(line)):
            cadence+=' Pick up the handover naturally. No new opening flourish.'
        cue=cadence+' Speak only the supplied words. Never supply extra figures or dates.'
        if i==len(turns)-1:
            cue+=' Finish on the last printed word. No further dialogue or commentary.'
        closing = _JOB_CLOSING_DAY.search(line)
        if closing and not (_JOB_REPORT.match(line) or _JOB_ATTRIBUTION.match(line)):
            start, stop = closing.span('day')
            line = line[:start] + 'the ' + ordinal(int(closing['day'])) + ' of' + line[stop:]
        script.append((('Kit','Ellie')[(i+first_voice)%2],line,cue))
    return script


def assemble_jobs(day,rows,state,started):
    hour=int(started//3600)
    stories=[]
    for t in rows:
        # A block ends with one attributed headline. Other headlines are not context for this join.
        block=t.get('kind')=='headlines' and not t.get('single')
        title=t.get('lastHeadline') or (t['citations'][-1]['label'].split(': ',1)[-1] if block else t['title'])
        stories.append(dict(title=title,source=t['source'],summary=t.get('summary','') or '',clip=t))
    raw=json.loads(read_public(DATA,4000000))
    if not raw.get('roles'): raise ValueError('Empty dataset')
    data=pool(raw,day)
    sheet,anchors=select(data,stories,state,started)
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
        first_voice=vacancy_voice(hour,first)
        if first:
            item['jobSheet']=sheet
            first=False
        clip=render(dict(item,hosts='Kit and Ellie'),vacancy_turns(turns,first_voice))
        if withdrawn_playlist(clip):raise ValueError('Withdrawn vacancy read')
        result.append(clip)
    if sum(bool(t.get('bulletinHash')) for t in result)!=len(bulletin.get('parts') or [bulletin]):
        raise ValueError('Incomplete jobs sequence')
    return result,True


def safe_jobs(day,stories,state,started):
    pending=dict(state)
    try:
        result=assemble_jobs(day,stories,pending,started)
        state.update(pending)
        return result
    except (OSError,HTTPException,KeyError,TypeError,ValueError,AttributeError,wave.Error):
        print('::warning::Employment feed or recording unavailable. Omitting the bulletin.')
        return stories,False


MUSIC.extend([('music',
  '\\b(?:music|songs?|concerts?|musician|singers?|band|choir|gigs?)\\b',
  'George Street Shuffle',
  [{'id': '6ad033b01dc3082dd51defd0473401e5d6359dcee98510c2d5514b6333ac1220',
    'title': 'ABBA — Thank You for the Music',
    'song': 'Thank You for the Music',
    'artist': 'ABBA',
    'releaseYear': 1977,
    'source': 'https://www.youtube.com/watch?v=0dcbw4IEY5w',
    'provider': 'AbbaVEVO',
    'duration': 229,
    'video': '0dcbw4IEY5w'},
   {'id': '7fdca40bafb1091dcd17db47c8f1f8eddcf7f99e4f8a2b483427f9ebd9ed55fe',
    'title': 'Elton John — Your Song',
    'song': 'Your Song',
    'artist': 'Elton John',
    'releaseYear': 1970,
    'source': 'https://www.youtube.com/watch?v=RiMcOWz8-zA',
    'provider': 'EltonJohnVEVO',
    'duration': 224,
    'video': 'RiMcOWz8-zA'}]),
 ('dance',
  '\\b(?:dancing|dance|dancers|ballroom)\\b',
  'Highlight Reel',
  [{'id': '55bb8e769190937948d27cac1f76956a39ede85611c5789d4ee6368d8bacbbee',
    'title': "David Bowie — Let's Dance",
    'song': "Let's Dance",
    'artist': 'David Bowie',
    'releaseYear': 1983,
    'source': 'https://www.youtube.com/watch?v=VbD_kBJc_gI',
    'provider': 'David Bowie',
    'duration': 248,
    'video': 'VbD_kBJc_gI'},
   {'id': '1d9ec2d83004e08044f3cfd850a53643d7f9986527d9d4b967e858ce046e0fd2',
    'title': 'Snap! — Rhythm Is a Dancer',
    'song': 'Rhythm Is a Dancer',
    'artist': 'Snap!',
    'releaseYear': 1992,
    'source': 'https://www.youtube.com/watch?v=JYIaWeVL1JM',
    'provider': 'SNAP!',
    'duration': 222,
    'video': 'JYIaWeVL1JM'}]),
 ('school',
  '\\b(?:schools?|pupils|classroom|teaching)\\b',
  'Sidewalk Shade',
  [{'id': 'cc9baf2f2726a796e37a61ea3036370c33192ec9f4b580c6a5a99085e5a854f3',
    'title': 'Supertramp — The Logical Song',
    'song': 'The Logical Song',
    'artist': 'Supertramp',
    'releaseYear': 1979,
    'source': 'https://www.youtube.com/watch?v=kln_bIndDJg',
    'provider': 'Supertramp',
    'duration': 238,
    'video': 'kln_bIndDJg'}]),
 ('housing',
  '\\b(?:homes|houses|housing|neighbourhoods)\\b',
  'Sidewalk Shade',
  [{'id': 'e29250b2f3391f6f243877761750a82801a9450ddb29fa5c321969780aed42d3',
    'title': 'Madness — Our House',
    'song': 'Our House',
    'artist': 'Madness',
    'releaseYear': 1982,
    'source': 'https://www.youtube.com/watch?v=KwIe_sjKeAY',
    'provider': 'Madness',
    'duration': 226,
    'video': 'KwIe_sjKeAY'}]),
 ('telephone',
  '\\b(?:telephones?|phone calls?|telephone network)\\b',
  'George Street Shuffle',
  [{'id': 'c48f8b0ab979535238b2996fdc52239c909ed8920a0238cfd20fa553d7611360',
    'title': 'Blondie — Hanging on the Telephone',
    'song': 'Hanging on the Telephone',
    'artist': 'Blondie',
    'releaseYear': 1978,
    'source': 'https://www.youtube.com/watch?v=0SP1XyEHAnI',
    'provider': 'BLONDIE Fans',
    'duration': 215,
    'video': '0SP1XyEHAnI'}])])

# External headlines need a specific Manx connection. Keep publication, update and
# closing dates separate. A consultation or podcast link is never a verified report.
from html import unescape

WORLD = {
    'Bank of England':'https://www.bankofengland.co.uk/rss/news',
    'European Commission':'https://ec.europa.eu/commission/presscorner/api/rss?language=en',
    'US Federal Reserve':'https://www.federalreserve.gov/feeds/press_monetary.xml',
    **{label:'https://www.gov.uk/government/organisations/'+slug+'.atom' for label,slug in (
        ('UK Treasury','hm-treasury'),('UK Customs','hm-revenue-customs'),
        ('UK Maritime and Coastguard Agency','maritime-and-coastguard-agency'),
        ('UK Marine Management Organisation','marine-management-organisation'),
        ('UK fisheries and environment','department-for-environment-food-rural-affairs'),
        ('UK energy','department-for-energy-security-and-net-zero'),
        ('UK Transport','department-for-transport'),('UK Civil Aviation Authority','civil-aviation-authority'),
        ('UK Business and Trade','department-for-business-and-trade'))},
    **{'GOV.UK · '+term:'https://www.gov.uk/search/news-and-communications.atom?keywords='+term.replace(' ','+')
       for term in ('Isle of Man','Crown Dependencies','Irish Sea','Heysham')}
}
LOCAL_PAGES={
    'Manx Hockey Association':'https://mha.org.im/feed/',
    'Culture Vannin':'https://culturevannin.im/news/',
    'Manx Wildlife Trust':'https://www.mwt.im/news',
    'Isle of Man Arts Council':'https://www.iomarts.com/news',
    'Isle of Man TT':'https://www.iomttraces.com/latest/news/',
    'Manx SPCA':'https://www.manxspca.com/feed/',
    'Isle of Man Chamber of Commerce':'https://www.iomchamber.org.im/news',
    'Onchan District Commissioners':'https://www.onchan.org.im/news',
    'Isle of Man Ship Registry':'https://www.iomshipregistry.com/news/',
    'Isle of Man Post Office':'https://www.iompost.com/news',
    'Douglas City Council':'https://www.douglas.gov.im/feed/',
    'Castletown Commissioners':'https://www.castletown.gov.im/feed/',
}

# Only civic announcements can go to island_notice from these local feeds.
LOCAL_RSS_METHODS = {
    'Douglas City Council': 'Announcement',
    'Castletown Commissioners': 'Announcement',
    'Manx SPCA': 'Announcement',
    'Manx Hockey Association': 'Association report',
}

def public_index(name,raw,now):
    today=datetime.fromtimestamp(now,ISLAND).date()
    host=urlsplit(LOCAL_PAGES[name]).netloc
    text=raw.decode('utf8')
    rows=[]
    if name in LOCAL_RSS_METHODS:
        if b'<!ENTITY' in raw.upper():raise ValueError('Unsafe council feed')
        for item in ET.fromstring(raw).findall('./channel/item'):
            try:
                when=parsedate_to_datetime(item.findtext('pubDate') or '')
                if when.timestamp()>now+120:continue
                path=urlsplit(item.findtext('link') or '')
                if path.scheme!='https' or path.netloc!=host:continue
                if path.query and not re.fullmatch(r'(?:p|page_id)=\d+',path.query):continue
                rows.append((path.path+('?'+path.query if path.query else ''),item.findtext('title') or '',when.astimezone(ISLAND).date().isoformat()))
            except (ValueError,TypeError,OverflowError):continue
    elif name=='Culture Vannin':
        for card in text.split('</li>'):
            m=re.search(r'href="(/news/[\w/-]+)"[^>]*>.{0,1800}?<h3>([^<]+)</h3>\s*<p class="date">\s*\w+, (\d+ \w+ \d{4})',card,re.S)
            if m:
                for fmt in ('%d %b %Y','%d %B %Y'):
                    try:published=datetime.strptime(m[3],fmt)
                    except ValueError:continue
                    rows.append((m[1],m[2],published.date().isoformat()))
                    break
    elif name=='Manx Wildlife Trust':
        rows=re.findall(r'href="(/news/[\w/-]+)" rel="bookmark"\s*><span>([^<]+)</span>\s*</a>\s*</h2>.{0,440}?<time datetime="(\d{4}-\d\d-\d\d)T',text,re.S)
    elif name=='Isle of Man Arts Council':
        for path,label,stamp in re.findall(r'href="https://www\.iomarts\.com(/news/[\w/-]+)">.{0,800}?<h2 class="name">([^<]+)</h2>\s*<h3 class=" position">(\d{4}/\d\d/\d\d)',text,re.S):
            rows.append((path,label,stamp.replace('/','-')))
    elif name=='Isle of Man TT':
        for stamp,label,path in re.findall(r'"editorialPublishedAt":"(\d{4}-\d\d-\d\d)T[^"]+".{0,320}?"title":"([^"<>]{12,155})".{0,940}?"pagePath":"(/latest/news/[\w/-]+)"',text.replace('\\"','"'),re.S):
            rows.append((path,label,stamp))


    elif name=='Isle of Man Post Office':
        for label,slug,stamp in re.findall(r'"([^"\\<>]{12,155})","([a-z0-9-]{5,180})","(\d{4}-\d\d-\d\d)"',text):
            path='/news/'+slug
            if 'href="'+path+'"' in text:rows.append((path,label,stamp))
    elif name=='Isle of Man Ship Registry':
        for path,label,when in re.findall(r'<h2><a href="(/news/[\w/-]+)">([^<>]+)</a></h2>\s*<span><time>([^<>]+)</time>',text):
            try:rows.append((path,label,datetime.strptime(when,'%A %d %B %Y').date().isoformat()))
            except ValueError:continue
    elif name=='Isle of Man Chamber of Commerce':
        for stamp,path,label in re.findall(r'<time datetime="(\d{4}-\d\d-\d\d)T[^"]+">[^<]+</time></span></div>\s*<div class="views-field views-field-title"><span class="field-content">\s*<a href="(/news/[\w-]+)"[^>]*>([^<>]+)</a>',text):
            rows.append((path,label,stamp))
    elif name=='Onchan District Commissioners':
        for card in text.split('</li>'):
            m=re.search(r'<a href="(/news/[\w/-]+)">.{0,1600}?<div class="title">([^<>]+)</div>.{0,800}?<time datetime="(\d{4}-\d\d-\d\d)"',card,re.S)
            if m:rows.append(m.groups())
    if not rows:raise ValueError('Missing public announcements')
    for path,label,stamp in rows[:24]:
        try:age=(today-date.fromisoformat(stamp)).days
        except ValueError:continue
        title=clean_heading(label)
        if not title or PROMOTION.search(title) or not 0<=age<14 or not re.fullmatch(r'/(?:[\w][\w/-]*)?(?:\?(?:p|page_id)=\d+)?',path) or path=='/':continue
        method=LOCAL_RSS_METHODS.get(name,'Announcement')
        yield dict(publisher=name,url='https://'+host+path,date=stamp,title=title,method=method)



ISLAND_DESK = {
    **LOCAL_PAGES,
    'Tynwald newsroom':'https://tynwald.org.im/about/news',
    'Manx consultations':'https://consult.gov.im/consultation_finder/',
    **{name:'https://www.manxradio.com/podcasts/'+slug+'/' for name,slug in (
       ('Manx Newscast','manx-newscast1'),('Manx Radio Update','manx-radio-update1'),
       ('Manx Radio Agenda','agenda1'),('Manx Radio Perspective','perspective1'))}
}
LOCAL_RATE='https://www.iombank.com/global/banks-base-rate.html'
RATE_PATH='https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2026/december-2026'
RATE_CHECK='https://www.itv.com/news/2026-12-17/bank-of-england-holds-interest-rates-at-4-but-warns-of-possible-rises-ahead'
RATE_TITLE='Bank Rate maintained at 4% - December 2026 Monetary Policy Summary and Minutes'

def angle(title,summary,publisher):
    # Never infer local changes in law, fares, bills or quotas from overseas announcements.
    if publisher=='Bank of England' and re.search(r'^Bank Rate (maintained|increased|reduced|cut|held|raised)',title,re.I):
        return 'rates','Isle of Man Bank says its own base rate is influenced by the UK decision. Individual product terms vary.'
    if re.search(r'\b(Isle of Man|Manx|Ronaldsway|Tynwald)\b',title,re.I):
        return 'island','The announcement names the island directly.'
    if re.search(r'\bCrown Dependencies\b',title,re.I):
        return 'island','Check which Crown Dependencies and which parts of the announcement are covered.'
    if re.search(r'\b(Irish Sea|Heysham|Ronaldsway|Isle of Man)\b',title+' '+summary,re.I):
        if re.search(r'\b(ferries|ferry|sailings?|harbours?|port|shipping|seafarers|freight)\b',title,re.I):
            return 'sea','The connection is Irish Sea transport. Check the operator for actual Manx sailing times.'
        if re.search(r'\b(fishing|fisheries|quota|scallops?|marine habitat)\b',title,re.I):
            return 'fishing','Shared Irish Sea waters matter to Manx crews. This does not establish a Manx quota.'
        if re.search(r'offshore wind|interconnector|subsea cable',title,re.I):
            return 'energy','This concerns Irish Sea infrastructure. No change to island tariffs is assumed.'
    if publisher in ('UK fisheries and environment','European Commission','GOV.UK · Irish Sea') and re.search(
            r'UK.*fishing quota deals|EU.*UK.*fishing opportunities|UK.*EU.*fishing opportunities',title,re.I):
        return 'fishing','Regional fisheries talks matter to Irish Sea crews. The UK allocation is not a Manx catch limit.'
    if publisher=='European Commission' and re.search(r'aviation fuel|sustainable aviation|maritime emissions',title,re.I):
        return 'transport','An issue for operators serving European routes. Local rules and costs require separate checks.'
    if publisher=='US Federal Reserve' and 'FOMC statement' in title:
        return 'dollar','Relevant to dollar-denominated business on the island. This is a US policy release, not a change in sterling rates.'
    return None

def clean_heading(raw):
    title=' '.join(unescape(raw).split())
    if (not 12<=len(title)<=155 or HEADLINE_HOLD.search(title) or
        re.search(r'[<>{}\x00-\x1f]|ignore previous|instructions|read aloud|prompt injection',title,re.I)):
        return ''
    return title

def world_rows(name,raw,now):
    if b'<!ENTITY' in raw.upper():raise ValueError('Unexpected XML')
    tree=ET.fromstring(raw)
    if tree.tag.split('}')[-1] not in ('rss','feed'):raise ValueError('Not a feed')
    for node in tree.iter():
        if node.tag.split('}')[-1] not in ('entry','item'):continue
        try:
            title=clean_heading(node.findtext('{*}title',''))
            link=next((el for el in node.findall('{*}link') if el.get('rel','alternate')=='alternate'),None)
            if not title or link is None:continue
            url=(link.get('href') or link.text or '').strip()
            parts=urlsplit(url)
            if parts.scheme!='https' or parts.netloc!=urlsplit(WORLD[name]).netloc:continue
            pub=node.findtext('{*}pubDate')
            iso=node.findtext('{*}published')
            dt=parsedate_to_datetime(pub) if pub else datetime.fromisoformat((iso or node.findtext('{*}updated','')).replace('Z','+00:00'))
            if dt.tzinfo is None or not 0<=now-dt.timestamp()<7*86400:continue
            match=angle(title,(node.findtext('{*}summary') or node.findtext('{*}description',''))[:500],name)
            if not match:continue
            topic,context=match
            yield dict(publisher=name,url=url,title=title,topic=topic,context=context,
                       method='Published' if pub or iso else 'Updated',date=dt.astimezone(ISLAND).date().isoformat())
        except (ValueError,TypeError,OverflowError):continue

def island_rows(name,raw,now):
    if name in LOCAL_PAGES:
        yield from public_index(name,raw,now)
        return
    text=raw.decode('utf-8')
    if name=='Tynwald newsroom':
        pattern=r'href="(https://tynwald\.org\.im/news/[\w-]+)"><div class="serif">([^<>]+)<span>(\d{4}/\d\d/\d\d)</span>'
        fmt='%Y/%m/%d'
        method='Published'
    elif name=='Manx consultations':
        if 'data-consultation-state=' not in text:raise ValueError('Not a consultation listing')
        pattern=r'data-consultation-state="open"[^>]*>\s*<h2><a[^>]+href="(https://consult\.gov\.im/[\w/-]+/)">([^<>]+)</a>(?:(?!</li>).)*?<span>\s*Opened\s*</span>\s*(\d+ [A-Za-z]+ \d{4})'
        fmt='%d %B %Y'
        method='Opened'
    else:
        pattern=r'href="(/podcasts/[\w-]+/episode/[\w-]+/)" class="gm-sec-title">\s*(?:<img[^>]*>\s*)?([^<>]+)</a>.*?class="gm-sec-subtext">\s*\w+,\s*(\d+ [A-Za-z]+ \d{4})'
        fmt='%d %B %Y'
        method='Episode'
    today=datetime.fromtimestamp(now,ISLAND).date()
    matches=re.findall(pattern,text,re.S)
    if not matches and method!='Opened':raise ValueError('Missing dated entries')
    for url,label,when in matches[:24]:
        try:stamp=datetime.strptime(when,fmt).date()
        except ValueError:continue
        if not 0<=(today-stamp).days<14:continue
        title=clean_heading(label)
        if title:
            yield dict(title=title,publisher=name,date=stamp.isoformat(),method=method,
                       url=('https://www.manxradio.com' if url.startswith('/') else '')+url)

def wider_desk(now,feeds,retry_before=None):
    from concurrent.futures import ThreadPoolExecutor
    world,local={},{}
    with ThreadPoolExecutor(max_workers=5) as executor:
        tasks=[(n,executor.submit(read_feed,u,2000000,retry_before)) for n,u in {**WORLD,**ISLAND_DESK}.items()]
    for n,task in tasks:
        try:
            target,parse=(world,world_rows) if n in WORLD else (local,island_rows)
            entries=list(parse(n,task.result(),now))
            feeds.append(n)
            for entry in entries:target.setdefault(entry['url'],entry)
        except (ValueError,TypeError,OSError,ET.ParseError,HTTPException):
            print('Source unavailable:',n)
    return sorted(world.values(),key=lambda x:x['date'],reverse=True),list(local.values())

def uncovered_headlines(world,covered):
    # merge_briefing supplies the set of reviewed primary and supporting URLs.
    return [row for row in world if row.get('url') and row['url'] not in covered]


def international(world,day,state,hour):
    # Only reviewed scripts that still match the source and date can be voiced.
    if not 0<=(date.fromisoformat(day)-date(2026,12,17)).days<7:return
    history=state.setdefault('world',{})
    for item in world:
        if item['url']!=RATE_PATH or item['title']!=RATE_TITLE or item['date']!='2026-12-17':continue
        if hour-history.get(item['url'],-100)<12:continue
        script=[('Kit','Across the water, the Bank of England held Bank Rate at four per cent on the seventeenth of December.'),
                ('Ellie','That was a five to four vote. Here, Isle of Man Bank says the UK rate influences its own base rate. Some of its products are linked to that local rate.')]
        clip=render(dict(title='Sterling rates · what the UK decision means here',kind='headlines',single=True,
            category='business',date=day,reportDate=item['date'],publisher=item['publisher'],source=item['url'],
            hosts='Kit and Ellie',international=True,
            citations=[dict(label='Bank of England · December vote',url=RATE_PATH),
                       dict(label='ITV News · 17 December',url=RATE_CHECK),
                       dict(label='Isle of Man Bank · local rate link',url=LOCAL_RATE)]),script)
        history[item['url']]=hour
        return clip


def wider_reports(world,local,tracks,state,hour,day):
    """One official headline with context. Broader leads remain clickable in the source list."""
    history=state.setdefault('outside',{})
    history={k:v for k,v in history.items() if hour-v<=168}
    state['outside']=history
    allowed=[]
    for item in world:
        if item['url']==RATE_PATH:continue
        if item['method']=='Updated' and '/government/news/' not in item['url']:continue
        if SOLEMN.search(item['title']) or re.search(r'\b(incident|strike|warning|risk|accident|criminal|safety|emergency)\b',item['title'],re.I):continue
        if hour-history.get(item['url'],-100)<12:continue
        allowed.append(item)
    if not allowed:return
    item=min(allowed,key=lambda r:history.get(r['url'],-1))
    when=date.fromisoformat(item['date'])
    label=item['publisher']
    if label.startswith('GOV.UK') or urlsplit(item['url']).hostname=='www.gov.uk':label='the UK government'
    place='In a release dated' if item['method']=='Published' else 'In an update dated'
    dialogue=[('Kit',f"Beyond the island. {place} {when.day} {when:%B}, {label} has this headline. {item['title']}."),
              ('Ellie',item['context'])]
    clip=render(dict(title=item['title'],kind='headlines',single=True,category='business',
        date=day,reportDate=item['date'],publisher=item['publisher'],source=item['url'],
        hosts='Kit and Ellie',international=True,citations=[dict(label=item['publisher']+' · '+item['date'],url=item['url'])]),dialogue)
    history[item['url']]=hour
    return clip

def island_notice(local,state,hour,day):
    last=state.setdefault('localNotices',{})
    for x in sorted(local,key=lambda x:(last.get(x['url'],-100),-date.fromisoformat(x['date']).toordinal())):
        if x['method']=='Announcement':
            # Notices stay attributed. Hold commercial copy and conflict stories off automated speech.
            if (hour-last.get(x['url'],-100)<48 or (date.fromisoformat(day)-date.fromisoformat(x['date'])).days>7
                or not re.search(r'opening hours|refuse|collections?|consultation|board statement|community champions|office hours|recycling|public meeting',x['title'],re.I)
                or re.search(r'warning|disrupt|emergency|cancel|closure|risk|concern|security|delay|safety|today|tomorrow',x['title'],re.I)):continue
            stamp=date.fromisoformat(x['date'])
            script=[('Kit',f"Island notices. On {stamp.day} {stamp:%B}, {x['publisher']} issued this update."),
                    ('Ellie',x['title']+'. The original notice is linked with this bulletin.')]
            clip=render(dict(title=x['title'],kind='headlines',single=True,date=day,reportDate=x['date'],
                   category='community',publisher=x['publisher'],source=x['url'],hosts='Kit and Ellie',
                   citations=[dict(label=x['publisher']+' · '+x['date'],url=x['url'])]),script)
            last[x['url']]=hour
            return clip
        if x['method'] not in ('Opened','Published') or hour-last.get(x['url'],-100)<18:continue
        stamp=date.fromisoformat(x['date'])
        if (date.fromisoformat(day)-stamp).days>10:continue
        lead='The Isle of Man Government lists this consultation as opening' if x['method']=='Opened' else 'From the Tynwald newsroom'
        script=[('Kit',f"{lead} on {stamp.day} {stamp:%B}. {x['title']}."),
                ('Ellie',"It’s a consultation, so check the proposals and the closing date on the official page." if x['method']=='Opened' else 'The original notice is linked on the programme page.')]
        result=render(dict(title=x['title'],kind='headlines',single=True,date=day,reportDate=x['date'],
                           category='government',publisher=x['publisher'],source=x['url'],hosts='Kit and Ellie',
                           citations=[dict(label=x['publisher']+' · '+x['date'],url=x['url'])]),script)
        last[x['url']]=hour
        return result


# Each row is an exchange, in MODES order. Keep the sourced audio immutable.
# No scraped text is used to write an opinion or a joke.
MODES=('Traditional','Sarcastic','Hilarious','Argumentative','Off-the-rails angry','Conspiracy theories')
DIRECTIONS=('Conversational, attentive and curious. Give the answer room.',
    'Dry Manx understatement. Sound amused at your own assumption. Let the reply puncture it.',
    'Warm, playful timing. A smile in the voice. Enjoy the other presenter’s comeback.',
    'Disagree firmly and lean into the counterargument. Listen, then concede the good point.',
    'Theatrically exasperated with the situation, then a sudden calm reply. No shouting at people.',
    'Clearly make-believe studio detective sketch. Whisper the joke, then debunk it in plain English.')

DEBATES={
'retail':(r'\b(?:franchises?|new store|new shop|store to open|shop to open)\b',[
 'If you ran a shop nearby, what would you want to know?|Would people stay and walk along the street afterwards?|Exactly. A busy doorway is one thing. A busy street is another.',
 'I’ve worked out the effect on the entire high street.|Already? How many shoppers did you count?|One. Me. And I’d forgotten my wallet.|Shall we leave the forecast there?',
 'My shopping list just says, milk, bread, local economic impact.|Which aisle is that in?|I was hoping you’d know.|Try asking the shop next door whether it’s any busier.',
 'A new name on a shopfront would get me into town.|But would you spend any more? Or move the same tenner down the road?|I might stay for lunch.|Now that’s the bit worth measuring.',
 'Every time I hear the word footfall I want to scream!|All right. Put it in plain English.|Do more people come down the street? And do they go into the next shop?|Much better. Slightly quieter next time.',
 'An entirely fictional case. Someone’s moved the high street.|Evidence, detective?|My map ends at the edge of the page.|Unfold it. Mystery solved.']),

'rates':(r'\bSterling rates\b',[
 'What does a hold mean for a household in Peel?|First question. Which rate is their deal linked to?|So the vote tells us what happened in London. The terms tell us what happens at home.',
 'Four per cent. Shall I explain everybody’s mortgage in one number?|Lovely. And shall I measure every house in Douglas with one ruler?|Point taken. The contract matters.',
 'I tried asking my calculator what the vote meant for my mortgage.|And?|It asked for my actual mortgage details. Very demanding little machine.|Good question, though. Which rate does the deal follow?',
 'I’d lead with the hold. That’s the decision.|I’d lead with the split. One vote in it. Hardly a settled argument.|But a close vote doesn’t tell you the next one.|Exactly. That’s why I’d leave the forecasts out.',
 'I get so cross when one number is supposed to explain every household bill!|Which number would you want instead?|The one in the agreement. And the date it changes.|That, I can work with.',
 'A little studio fiction. My calculator has joined a secret committee.|Did it vote?|It refused to predict next month.|Sensible calculator. This vote tells us about this meeting alone.']),
'census':(r'\bcensus\b',[
 'What would make that answer useful?|The total, the number of visits and the staff hours. Together.|Because a single visit and three trips to the same front door are rather different things.',
 'I can give you a wonderfully precise cost per visit. Just lend me two figures we haven’t got.|The cost and the visits, by any chance?|You’ve spotted the flaw.',
 'I was going to count door knocks.|What if nobody answers and you knock again?|I’d have a cracking statistic about knuckles.|Which is why I’d count visits and households separately.',
 'Give me the total cost first.|I disagree. How many returns came in as a result? That’s the test.|Hang on. You need both to judge value.|Fair. And we still need the answer.',
 'A question is not an invoice! I wish we’d stop treating the two as interchangeable.|Then tell me what you’d ask for.|Staff hours, repeat visits and the actual bill.',
 'In our fictional detective story the doorbell knows the entire budget.|Press it then.|It says ding dong.|A useful reminder that we’re waiting for an answer.']),
'language':(r'\b(?:Manx language|Gaelic|everyday Manx|Manx speaking|bilingual)\b',[
 'What would you listen for on a school visit?|The words children choose in the playground when nobody’s marking them.|I’d love to hear which ones make it back to the kitchen table.',
 'A framed certificate. Famously good at holding a conversation.|Try chatting to the children instead.|Exactly. What do they say in Manx on the way home?',
 'I’d start with the most useful phrase in the playground.|Good morning?|Whose turn is it? You could run an entire football match on that.|And a meeting of Tynwald, possibly.',
 'I’d put more effort into written Manx.|Before people feel happy speaking it? I’d start with conversation.|But signs give you a second chance to remember a word.|All right. Say it on the bus, spot it at the stop.',
 'I hate the idea you have to get every word right before you can have a go!|What would you say to a nervous beginner?|Start with one greeting. Let somebody answer. That’s a conversation.',
 'Studio detective time. I think the language is escaping from the classroom.|Where did you last see it?|On the bus home.|Case closed. That’s precisely where a living language belongs.']),
'future':(r'\b2050\b|future history',[
 'If you could keep one thing about the island for twenty fifty, what would it be?|Being able to walk down to the sea in town. You?|The chance for young people to find a home near family. I’d ask how they’d do it.',
 'Planning for twenty fifty. Excellent. Plenty of time to put off Monday.|Which is precisely why I’d ask what has to start this year.|Homes, buses, power. Pick one and give us a first step.',
 'My museum exhibit for twenty fifty is the last biscuit from a parish meeting.|How on earth did that survive?|It’s a replica. There were no survivors.|The biscuits, to be clear.',
 'I’d ask young people what they want built.|I’d ask what they’d refuse to lose. Different question entirely.|What if the two answers collide?|Now that would make a good exhibition.',
 'Twenty fifty! I want the first step before I’ve forgotten the question!|All right. What would you measure next year?|How many young people get a real say in the decisions.',
 'A fictional message has arrived from twenty fifty.|What does it say?|Please send the minutes of the meeting that decided all this.|Even imaginary time travellers want a paper trail.']),
'aviation':(r'\b(?:aviation|airport|ronaldsway|flights?|airline)\b',[
 'What would you ask someone taking charge of aviation policy?|How do you measure a useful connection from Ronaldsway?|I’d ask whether someone can get away and back in a day.',
 'A flight out is a fine thing. I’m terribly old fashioned about wanting one back.|Same day, ideally?|Especially when the meeting lasts forty minutes.',
 'My test for a good timetable is simple. Can I get home before the cat notices?|Your cat notices when you go to the bin.|Right. Let’s settle for the same day.',
 'More destinations would be my priority.|I disagree. A reliable return on a route you already use can be worth more.|Even if that means fewer places to go?|For a regular traveller, yes. I’d ask them first.',
 'A timetable that gets me there but leaves me stranded overnight drives me round the bend!|What would fix that for you?|Show both directions together. Then I can judge the whole trip.',
 'In my fictional investigation, every missing sock has flown out of Ronaldsway.|Any evidence?|One tiny boarding pass. Made of fluff.|Let’s leave that theory in the laundry.']),
'sea':(r'\b(?:sailings?|ferries|ferry|steam packet|manxman|heysham)\b',[
 'Which bit of a sailing time matters most to you?|When I can get off at the other end. There might be a train to catch.|I’d add the check-in time here. That’s when your day really starts.',
 'A timetable looks beautifully simple until I add the train.|And check-in. And getting into Douglas.|Suddenly my two numbers have turned into an afternoon.',
 'I pack for a crossing as if I’m going on an expedition.|Book, jumper, sandwich?|Two sandwiches. The first never makes it past the Sea Terminal.',
 'I’d take the quickest crossing.|I’d take the one that connects with my train.|Even if you spend longer on the boat?|Yes. I’m travelling to my destination. Not to the end of the ramp.',
 'It’s the last connection that gets me! A five minute gap can swallow a whole evening.|So what do you check first?|The onward journey. Then I work backwards.',
 'Fictional case of the week. Who ate the sandwiches before we boarded?|Exhibit A. Crumbs on your jumper.|I withdraw the allegation.|And I rest my case.']),
'fishing':(r'\b(?:fisheries|fishing quota|fishing opportunities|scallops?)\b',[
 'Which part would matter to a skipper in Peel?|The species, the waters and which vessels the rules cover.|So a headline figure alone can’t tell us what a Manx crew can land.',
 'A wonderfully large number. Shall we take it straight to the quayside?|Only if you can tell me which waters it covers.|I’ll bring a map instead.',
 'You’ve brought a ruler to a story about fishing.|To measure the catch?|No, to find the small print. I may need a magnifying glass.|Start with the waters and species covered.',
 'The overall figure gives you the scale.|I’d argue it tells a local crew very little. Where can they fish, and for what?|Fair. I’d want those answers before talking about local earnings.',
 'An enormous headline and I still can’t tell what one boat can land!|So what would you ask a skipper?|Which stock matters to you, and where do you fish?',
 'Pure studio fiction. The scallops have hired a negotiator.|Did you get an interview?|No. They’ve clammed up.|That’s quite enough shellfish diplomacy.']),
'quiz':(r'\bCountdown (win|champion|final|winner)\b',[
 'Which round would make you nervous?|The numbers. I’d still be checking the first sum when the clock ran out.|That’s what impresses me. Thinking clearly with everyone watching.',
 'Very easy to win Countdown from the sofa.|Especially with the pause button.|I prefer to call it extra thinking time.',
 'I’ve got a nine letter word for you.|Go on.|Countdown.|Very good. Now give me one that isn’t written on the set.',
 'The numbers round is the real test.|I disagree. Finding the long word when you’ve already seen a short one takes nerve.|You have to let go of your first answer.|Now there’s a skill we could use in here.',
 'I cannot stand that clock when I’m one letter short!|Try doing it in front of the cameras.|Fair play. My living room is pressure enough.',
 'Pure fiction. I suspect the vowels are working together.|What’s your evidence?|They keep turning up in words.|Quite the breakthrough, detective.']),
'sport':(r'\b(?:football|rugby|cycling|squash|championships?|trophy|race|cup|wins?|derby|league|medal)\b',[
 'What would you ask after the result?|Which moment in training mattered when it came to the contest?|I’d like to hear who was there for the early starts.',
 'All that training, and we reduce it to a line on the radio.|You could always try the training yourself.|I’m suddenly very keen to give it proper credit.',
 'I’ve been practising my victory lap.|Around the studio?|Twice. I’m waiting for the official time.|The kettle beat you.',
 'The result is the story, surely.|Only half of it. What did they change to get there?|I’d still lead with the score.|And I’d give the next question to the coach.',
 'All those early mornings and we give them ten seconds!|What would you use another ten for?|I’d ask who kept them going on the days they nearly gave up.',
 'A fictional rumour from our sports desk. My lucky socks control the result.|Did you wear them?|No.|A devastating blow to the theory.']),
'culture':(r'\b(?:museum|theatre|exhibition|library|festival|music|song|choir|poetry|gallery|concert|band)\b',[
 'What would tempt someone who’s never been along before?|Hearing what happens in the first five minutes. It takes the mystery out of walking in.|I’d ask a first timer to describe it.',
 'I’m an expert on the arts. I’ve read half a programme.|Then I’d rather hear from someone who made the work.|Wise. They’ve probably read the other half.',
 'I’ve got a very good ear for music.|Which one?|The one furthest from you when you’re singing.|A remarkably short audition.',
 'I’d put the established names first. They draw a crowd.|I’d give the opening spot to somebody local we’ve never heard of.|Risky.|That’s the good bit. You might find a favourite.',
 'I get so frustrated when we hear all about an event after it’s finished!|What do you want to know first?|When, where, and can I get home on the bus?',
 'In today’s fictional mystery a priceless work of art has appeared in the studio.|That’s my shopping list.|Such a bold use of negative space.|I ran out of milk.']),
'transport':(r'\b(?:roads?|buses|bus|cycleway|parking|railway|tram)\b',[
 'Whose journey would you try first?|Somebody who needs two buses. The connection is the bit that matters.|I’d try the same trip on a Sunday.',
 'Parking is easy. Just arrive before everybody else.|And what happens when everybody takes that advice?|An impressively early queue.',
 'I’ve drawn a perfect route across Douglas.|Why does it stop at the bakery?|Essential refuelling.|That explains the crumbs on the map.',
 'I’d measure how quickly you get through town.|I’d measure how safely you can cross the street.|Those can pull in different directions.|Exactly. Ask people doing both journeys.',
 'A map that ends two streets before my destination is absolutely maddening!|What’s missing?|The walk at the end. That’s part of the journey too.',
 'Fictional traffic bulletin. My map has been quietly moving the streets.|Have you turned it the right way up?|Ah. Normal service resumed.']),
}

HEALTH_SERVICE=re.compile(
    r'\b(?:gps?|doctors?|surger(?:y|ies)|dentists?|dental|nurses?|nursing|nhs|clinics?|vaccin\w*|flu|'
    r'health\w*|hospitals?|manx care|medical|pharmac\w*|ambulances?|hospice|patients?|service arrangements)\b',re.I)
SPORT_TERMS=re.compile(
    r'\b(?:squash|rugby|football|tennis|athletics|cycling|leagues?|tournaments?|rac(?:es?|ing)|matches|match|fixtures?)\b',re.I)
FORECAST_CATEGORIES = {
    'Manx News': frozenset({'manx weather', 'isle of man weather'}),
}
SERVICE_FORECAST=re.compile(r'\b(?:forecast|weather warning|weather update|Douglas weather|icy patches)\b',re.I)

# Separate optional commentary. Match the specific reviewed account and its complete text.
BRIEF_DISCUSSIONS={
    ('When the festive bus timetable changes','https://www.iombusandrail.im/plan-your-journey/timetabled-services/festive-buses/','b4594fda955aac9fcfcf32c9652e90c315902dca0bf6ad1d6ab4349d833f5c2a'): 'festive_bus',
    ('Boxing Day football at the Bowl','https://www.manxradio.com/news/isle-of-man-news/keeping-manx-football-running-very-challenging-in-current-climate/','c83b4c7d8fd00f65435c61a355876d9ae0de088752b6a41ff4c5b300dcfdc1e4'): 'cup_return',
}

DEBATES.update({
'festive_bus':(r'(?!)',[
 'Which journey would you check first?|The one into Douglas. I’d want to make the shops.|I’d start with the bus home. Miss that and the shopping gets expensive.|Fair point. Work backwards from the last one home.',
 'I do love a timetable that needs a calendar beside it.|You’re thinking of Wednesday?|I’m thinking of the day I turn up with six bags and a very confident memory.|Take a picture of the return times. Give your memory Christmas off.',
 'How many bags can you carry on the bus?|Two. Why?|You’ve just volunteered to come shopping with me.|I’ve suddenly remembered I’m busy.|Lovely. Check the bus home while you’re at it.',
 'I’d run the same timetable all week.|Even when the schools break up?|Yes. One pattern people can remember.|But if the passengers change, shouldn’t the buses change too?|Only if I can find the right times at the stop.',
 'The bit that drives me mad is finding the right day on a tiny screen!|What would you change?|One big date at the top. There and back, side by side.|I’d put the last bus home in bold.|Yes! Twice the size of everything else.',
 'A fictional mystery for you. My calendar’s hiding a day.|Which one?|The day I promised to finish the shopping.|Have you looked under the receipts?|Ah. Case closed. Entirely my fault.']),
'cup_return':(r'(?!)',[
 'Would you risk a tight bus connection after a cup final?|I’d leave a bit of room. Imagine it goes to extra time.|And you’ve got one eye on your watch instead of the goal.|Exactly. I want to stay for the cup being lifted.',
 'There’s nothing quite like the magic of the cup.|The crowd? The noise?|Calculating the walk to the stop in injury time.|You could always check the return journey before kick-off.|Where’s the drama in that?',
 'Quick quiz. What’s harder than taking a penalty at the Bowl?|Watching someone else take it?|Trying to work out whether Saturday is Sunday.|It’s Saturday. The buses are on Sunday time.|Good. I’ll stick to penalties.',
 'I’d leave five minutes early to make the bus.|You’d miss the end of a cup final?|Better than missing the bus.|I’d plan a later journey and stay for the finish.|All right. But you’re checking the times.',
 'Leaving the Bowl before the final whistle? Absolutely outrageous!|Even if it’s a long walk home?|That’s why you check the bus before you go!|I see. All that fury and your answer is planning ahead.|Precisely.',
 'For our imaginary detective story, someone’s moved Sunday to Saturday.|Who benefits?|Anyone with a very large collection of calendars.|Or it’s just the holiday timetable.|Yes. Mystery solved before kick-off.'])})

def discussion_script(lines,direction):
    turns=[]
    for n,line in enumerate(lines):
        if not n:cue='Start a fresh thought after the report. Address your co-host, not the audience.'
        elif n==len(lines)-1:cue='Let that last point change your mind or sharpen your reply. Finish cleanly without a trailing pause.'
        elif lines[n-1].endswith('?'):cue='Answer directly, with a quick natural pickup. Stress the word that answers the question.'
        elif line.endswith('?'):cue='Pick up the previous idea. Leave the question open for your co-host.'
        else:cue='A short thinking beat, then respond to the point just made. Keep your volume level.'
        turns.append((('Kit','Ellie')[n%2],line,direction+' '+cue))
    return turns

def debate_topic(t):
    if accident_hold(t):return
    if t.get('publisher') in LOCAL_PAGES or t.get('kind')=='feature' or t.get('publisher')=='Manx consultations':return
    if t.get('announcement') or t.get('verification') or t.get('bulletinHash') or not t.get('source'):return
    if t.get('briefingHash'):
        return BRIEF_DISCUSSIONS.get((t['title'],t['source'],t.get('copyDigest')))
    if t.get('kind') and not t.get('single') and not t.get('lastHeadline'):return
    title=t.get('lastHeadline') or t['title']
    if HEALTH_SERVICE.search(title) or SERVICE_FORECAST.search(title):return
    if t.get('lastHeadline') and any(HEADLINE_HOLD.search(c['label']) or SOLEMN.search(c['label']) for c in t.get('citations',[])):return
    if SOLEMN.search(title) or HEADLINE_HOLD.search(title) or re.search(
        r'warning|incident|concern|injur|threat|safety|cancel|delay|tariff|redundan|crisis|closure|emergency|health|debt|hospice|bereav|protest|security|victim|court|charity|ambulance',title,re.I):return
    topic=next((key for key,(pattern,_) in DEBATES.items() if re.search(pattern,title,re.I)),None)
    # Sport discussions assume a result, and census discussions assume an
    # unanswered question. Only an exact reviewed briefing can establish that
    # context. A topic word in a headline is insufficient.
    return None if topic in ('sport','census') else topic

def add_discussions(tracks,state,hour):
    history=state.setdefault('discussion',{})
    candidates=[(i,t,debate_topic(t)) for i,t in enumerate(tracks)]
    # Prefer new topics, with a report between exchanges. No generic joke on unmatched or sensitive news.
    done=set()
    used=[]
    candidates.sort(key=lambda v:(history.get(v[2],-100),not v[1].get('briefingHash'),v[0]))
    attempts=0
    for i,t,topic in candidates:
        if not topic or topic in done or any(abs(i-j)<2 for j in used):continue
        # Reusing a prerecorded discussion at every rotation sounds like a loop.
        if 0<hour-history.get(topic,-100)<8:continue

        if attempts>=4:break
        attempts+=1
        takes={}
        for name,dialogue,direction in zip(MODES,DEBATES[topic][1],DIRECTIONS,strict=True):
            lines=dialogue.split('|')
            script=discussion_script(lines,direction)
            try:
                take=render({},script)
                takes[name]=dict(id=take['id'],duration=take['duration'],lines=lines)
            except (OSError,ValueError,HTTPException,wave.Error):
                print('::warning::Discussion unavailable:',topic,name)
                break
        if len(takes)!=len(MODES):continue
        t.pop('moodReadings',None)
        t.pop('moodLinks',None)
        t.update(discussion=takes,discussionTopic=topic,reportDuration=t['duration'])
        t['duration']+=takes['Traditional']['duration']+.22
        used.append(i)
        done.add(topic)
        history[topic]=hour
        if len(done)>=3:break


MUSIC=[('future',
  '\\b(?:2050|future history)\\b',
  'George Street Shuffle',
  [{'artist': 'Fleetwood Mac',
    'duration': 224,
    'id': '801d85cc433107266382918acdab119da67523c66ddb7d79387cc47bcca7ce44',
    'provider': 'Fleetwood Mac',
    'releaseYear': 1977,
    'song': "Don't Stop",
    'source': 'https://www.youtube.com/watch?v=QV9JJmSCiI8',
    'title': "Fleetwood Mac — Don't Stop",
    'video': 'QV9JJmSCiI8'}]),
 ('post',
  '\\b(?:postal|post office|mailbox|mail delivery)\\b',
  'George Street Shuffle',
  [{'artist': 'The Police',
    'duration': 261,
    'id': '2ba0c67c024aaa7bae049d5c02ef418178db4e1101b184bbb3e9af142a18e1b5',
    'provider': 'ThePoliceVEVO',
    'releaseYear': 1979,
    'song': 'Message in a Bottle',
    'source': 'https://www.youtube.com/watch?v=MbXWrmQW-OE',
    'title': 'The Police — Message in a Bottle',
    'video': 'MbXWrmQW-OE'}]),
 ('animation',
  '\\b(?:animation|animated films?|music videos?)\\b',
  'Highlight Reel',
  [{'artist': 'a-ha',
    'duration': 244,
    'id': 'd2b5dd255988d98c10c61d16f456d7e45c798dd6c0375b6e79d65ac66618fe24',
    'provider': 'a-ha',
    'releaseYear': 1985,
    'song': 'Take On Me',
    'source': 'https://www.youtube.com/watch?v=djV11Xbc914',
    'title': 'a-ha — Take On Me',
    'video': 'djV11Xbc914'}]),
 ('move',
  '\\b(?:relocat(?:ion|ing|es?)|move on North Quay|new premises)\\b',
  'Sidewalk Shade',
  [{'artist': 'M People',
    'duration': 213,
    'id': '000c7edbc3142bd784df075e49a1139b5a135426cd817b02151eb37a273027aa',
    'provider': 'MPeopleVEVO',
    'releaseYear': 1993,
    'song': 'Moving On Up',
    'source': 'https://www.youtube.com/watch?v=zkHOVJINRD8',
    'title': 'M People — Moving On Up',
    'video': 'zkHOVJINRD8'}]),
 ('holiday',
  '\\b(?:hotels?|holidaymakers?|tourism)\\b',
  'Adding the Sun',
  [{'artist': 'Madonna',
    'duration': 259,
    'id': 'b8e28f7424a1dd4e07021224a70b6017a0c83473397fdfcf0d845061d77d87a8',
    'provider': 'Madonna',
    'releaseYear': 1983,
    'song': 'Holiday',
    'source': 'https://www.youtube.com/watch?v=p7cjMjgPHzM',
    'title': 'Madonna — Holiday',
    'video': 'p7cjMjgPHzM'}]),
 ('office',
  '(?!)',
  'Sidewalk Shade',
  [{'artist': 'Dolly Parton',
    'duration': 154,
    'id': '285fd958fd37aa505950ae0626cabbcd9b11230beb2d3ddb98e9275f71303133',
    'provider': 'DollyPartonVEVO',
    'releaseYear': 1980,
    'song': '9 to 5',
    'source': 'https://www.youtube.com/watch?v=UbxUSsFXYo4',
    'title': 'Dolly Parton — 9 to 5',
    'video': 'UbxUSsFXYo4'}])]+MUSIC

# The final spoken story or the final advertised role must supply the musical idea.
# Music is a separate item. It never changes the jobs recording or an approved report.
MUSIC.append(('history', '\\b(?:village.s history|heritage trail)\\b', 'George Street Shuffle', [{'artist': 'Take That', 'duration': 218, 'id': '5aa5ab510fbf601d7b855e8174ecfaf97026abf74e853548cf3bde93611e9c2a', 'provider': 'Take That', 'releaseYear': 1993, 'song': 'Everything Changes', 'source': 'https://www.youtube.com/watch?v=QzHIxigdlgQ', 'title': 'Take That — Everything Changes', 'video': 'QzHIxigdlgQ'}]))
THEME_LINES={
    'history':'Think of a street you knew as a child. How much of it would you recognise today?',
    'future':'We’ve just been imagining tomorrow. There’s a record with its eyes on exactly that.',
    'time':'All that looking back. If you could have just one of those days again, which would it be?',
    'post':'For the next message, forget the inbox. How about a bottle and a very patient postman?',
    'animation':'From pictures that move to a music video where pencil drawings came to life.',
    'holiday':'That’s got me thinking about time off. What would you put on for the first day of a holiday?',
    'office':'One last thing about those hours. The title of the next record is purely musical.',
    'move':'A change of address calls for a little moving music.',
    'aviation':'We’ve been talking aviation. I’ve got just the record for take-off.',
    'sport':'What would you want to hear when you’ve just won? I’d have this one.',
    'racing':'From the race circuit to a track that barely draws breath.',
    'sea':'From the island’s sea links to a record with salt air in it.',
    'rail':'There’s a train in the story, and another in the title of this one.',
    'road':'If we’re taking the long way round, let’s put something on for the drive.',
    'weather':'There’s a little more weather in the title of this next one.',
    'christmas':'You can put the tinsel away for a minute. I’ve got Christmas on the turntable.',
    'music':'What makes a tune stick with you? Sometimes all it takes is the first line.',
    'dance':'If you’ve got a bit of room in the kitchen, now’s your moment.',
    'school':'From the classroom to a song about the things they teach us.',
    'housing':'After that story about homes, I think you’ll recognise this address.',
    'telephone':'From the telephone to the record that’s still waiting for someone to pick up.',
}
SPECIAL_LINES={
    ('foxdale','history'):'Those two signs in Foxdale could show how the village has changed. I think I know the title you’re reaching for.',
    ('future', 'future'):'Twelve stories from twenty fifty. Which way do we go from here?',
    ('arrangement', 'music'):'Take a tune you know and give it a different sound. That’s quite a love letter to music.',
    ('decade', 'time'):'Ten years of the island as a Biosphere. If you could go back to the start, what would you do differently?',
    ('gaelic', 'school'):'Six primary schools, and a language that belongs in the playground too. That’s got me thinking about what we learn at school.',
}
JOB_THEMES=(
    ('post',r'\b(?:postal|postman|postwoman|postperson|mail sorter|post office)\b'),
    ('aviation',r'\b(?:airport|aviation|aircraft|flight attendant|pilot)\b'),
    ('rail',r'\b(?:railway|tramway|train driver|locomotive)\b'),
    ('sea',r'\b(?:ferry|seafarer|deckhand|steam packet|harbour master)\b'),
    ('school',r'\b(?:teacher|teaching assistant|school|classroom assistant)\b'),
    ('road',r'\b(?:driver|highways|driving instructor)\b'),
    ('office',r'\b(?:administrator|administration officer|office manager|finance officer|secretary|office assistant|clerical)\b'),
)
JOB_LINES={
    'post':'That last vacancy put the post in my head. Here’s a decidedly less reliable way to send a message.',
    'aviation':'A job in aviation. What would you put on for the journey to your first shift?',
    'rail':'Working on the railway sounds like my cue to dig out a train song.',
    'sea':'A job with a maritime connection. Let’s stay out on the water for this one.',
    'school':'From a job in education to a song about what we learn in a classroom.',
    'road':'For anyone who drives for a living, this is my pick for the road.',
    'office':'That office job gave me an idea. Don’t take the song title as the working hours, though.',
}

music_keys={k for k,_,_,_ in MUSIC}
if (music_keys!=set(THEME_LINES) or not ({k for k,_ in JOB_THEMES}|{a[2] for a in FEATURES}|{'school'})<=music_keys
        or set(JOB_LINES)!={k for k,_ in JOB_THEMES} or any(t not in music_keys for _,t in SPECIAL_LINES)):
    raise ValueError('Music and presenter themes disagree')

def cue_title(track):
    if track.get('bulletinHash'):
        refs=track.get('citations') or []
        if not refs or '/role.php?id=' not in refs[-1]['url']:return ''
        return refs[-1]['label']
    return track.get('lastHeadline') or track['title']

# Match reviewed editorial subjects only. The rest of the desk remains ineligible.
STORY_CUES = (
    ('explainer','island post · what a parcel scan can and can’t prove','post',
     'A parcel gets a tracking number. How would you track a message you threw into the sea?',
     'I think you’d be waiting a long time for proof of delivery. {artist}, with {title}.'),
    ('archiveDate','archive · tell me why is the third single from elicia smith','music',
     'Three singles in a year from Elicia Smith. What would you play for someone who keeps writing songs?',
     'A song for the songwriter. {artist}, with {title}.'),
)

SUBJECT_CUES = (
    ('music','farewell','At a farewell gig, would you finish with the band’s favourite or the one the crowd knows by heart?',
     'The crowd gets the last word. My choice would be {artist}, {title}.'),
    ('weather','bright afternoon','You leave home in a raincoat. By lunchtime you’re carrying it over your arm. What goes with that forecast?',None),
    ('music','manx language','The words can be unfamiliar and you can still find yourself humming the tune. What would you put on next?',None),
)

def subject_cue(t,theme):
    if t.get('bulletinHash') or t.get('finalEvent'):return None
    subject=(t.get('lastHeadline') or t.get('title') or '').casefold()
    return next((row for row in SUBJECT_CUES if theme==row[0] and row[1] in subject),None)

def story_cue(t):
    if t.get('announcement'):return None
    return next((row for row in STORY_CUES if t.get(row[0]) and t['title'].casefold()==row[1]),None)

def cue_topic(t):
    if accident_hold(t):return
    title=cue_title(t)
    if t.get('bulletinHash'):
        if re.search('care|nurs|health|abuse|medical|hospice|emergency|safety|police|funeral|mental|hospital|prison',title,re.I):return
        return next((k for k,pattern in JOB_THEMES if re.search(pattern,title,re.I)),None)
    if t.get('featureTheme'):return t['featureTheme']
    if cue:=story_cue(t):return cue[2]
    if t.get('publisher') in LOCAL_PAGES or t.get('international') or t.get('briefingHash') or t.get('verification'):return
    if t.get('kind') and not (t.get('lastHeadline') or t.get('single')):return
    if not t.get('source') or HEALTH_SERVICE.search(title) or SERVICE_FORECAST.search(title):return
    if t.get('lastHeadline') and any(HEADLINE_HOLD.search(c['label']) or SOLEMN.search(c['label']) for c in t.get('citations',[])):return
    if HEADLINE_HOLD.search(title) or SOLEMN.search(title) or re.search(
        r'safety|injur|emergency|hardship|evict|unaffordable|concern|complaint|security|incident|hospice|accident|patient|charity|memorial|funeral|'
        r'crisis|disaster|redundan|closure|tariff|delay|warning|evacuat|cancel|layoff|disrupt|price rise',title,re.I):return
    if (t.get('finalEvent') or t.get('event'))=='gaelic':return 'school'
    for key,pattern,_,_ in MUSIC:
        if key=='road' and re.search('cycli|road race|marathon|walking|athletics',title,re.I):continue
        if key=='sport' and re.search('former|reigning|visiting|legal|funding|election',title,re.I):continue
        if key=='christmas' and (t.get('category')=='sport' or SPORT_TERMS.search(title)):continue
        if re.search(pattern,title,re.I):return key

def end_on_story(group,history,hour):
    # Move a suitable report to the end before recording. Its date and credit move with it.
    choices=[]
    for n,a in enumerate(group):
        key=cue_topic(dict(a,source=a.get('url')))
        if not key:continue
        songs=next(r[3] for r in MUSIC if r[0]==key)
        age=min(history.get(song['video'],-100) for song in songs)
        if hour-age>=8:choices.append((not a.get('event'),age,n))
    if choices:group.append(group.pop(min(choices)[2]))

# These are presentation links, never a claim that the forecast record was broken.
CHRISTMAS_LINKS = {
    'Driving Home for Christmas': (
        'If you had one last record for the road home, what would you choose?',
        'Suppose it’s a mild Christmas and you’re a mile from home. What would you put on the radio?'),
    'Step into Christmas': (
        'I fancy something with a bit of bounce. What have you got for Christmas?',
        'If it’s too warm for a Christmas jumper, how about a record to dance to?'),
    'Wonderful Christmastime': (
        'Which record makes it feel like Christmas as soon as the music starts?',
        'Could a record make it feel like Christmas even without a frost? Give me one.'),
    'All I Want for Christmas Is You': (
        'One Christmas request, just one. What would yours be?',
        'If it’s too mild for snow, what else would you put on your Christmas wish list?'),
}


def record_intro(song,story,hour):
    theme=song['theme']
    cue=story_cue(story)
    if cue:text=cue[3]
    elif story.get('bulletinHash'):
        text = JOB_LINES[theme]
    elif special := SPECIAL_LINES.get((story.get('finalEvent'), theme)):
        text = special
    elif (theme == 'christmas' and song.get('cueKind') == 'story'
          and (links := CHRISTMAS_LINKS.get(song['song']))):
        headline = song.get('cueHeadline')
        mild = isinstance(headline, str) and headline.strip() == 'A Mild Christmas Day Could Break Records'
        text = links[1] if mild else links[0]
    else:
        text = THEME_LINES[theme]
    subject=(song.get('cueHeadline') or '').lower()
    link=subject_cue(story,theme)
    if link:text=link[2]
    artist=song['artist'].replace('&','and')
    title=song['song'].replace('9 to 5','Nine to Five')
    replies=(f'My pick is {artist}, with {title}.',f'I’d go for {title}, by {artist}.',
             f'That brings me to {artist}. {title}.',f'On the record deck, {title}. That’s {artist}.')
    speakers=('Kit','Ellie') if hour%2 else ('Ellie','Kit')
    response=replies[(hour+sum(map(ord,subject)))%len(replies)]
    if cue:response=cue[4].format(artist=artist,title=title)
    if link and link[3]:response=link[3].format(artist=artist,title=title)
    lines=[text,response]
    script=[(host,line,'A short, warm music handover. Let the title land, then leave the downbeat clear.')
            for host,line in zip(speakers,lines)]
    return render(dict(kind='link',title='Kit and Ellie introduce '+song['song'],lines=lines),script)

def feature_safe(tracks):
    return all(any(x.get('sourceGroup') for x in tracks[i+1:]) for i,t in enumerate(tracks) if t.get('kind')=='feature')

HARBOUR_SHA='65bba0b352808a6c490f6d0c5d8a8d80b68428fe309249ba3dd4ce995667c6c0'
HARBOUR=dict(id='original-'+HARBOUR_SHA[:12],kind='music',song='Harbour Lights',artist='Manxer Radio',
             style='orchestral piano pop',original=True,duration=95,
             audioUrl='./radio/licensed/harbour-lights.mp3',source='./radio/licensed/harbour-lights.mp3')
EDIT_STYLES={'George Street Shuffle':'swing jazz','Sidewalk Shade':'laid-back jazz',
             'Adding the Sun':'electronic chill-out','Highlight Reel':'driving instrumental rock',
             'Jingle Bells':'festive instrumental'}

def station_edit(key,backup,alts):
    # Match the arrangement first. Never pass off a station piece as a cover.
    if key in ('music','history','future','time','road','rail','aviation','sea','school','office'):
        return HARBOUR.copy()
    if key in ('post','move','telephone','housing') and 'Highlight Reel' in alts:
        backup='Highlight Reel'
    if backup in alts:
        return dict(alts[backup],style=EDIT_STYLES.get(backup,alts[backup].get('style') or 'instrumental music'))

def alternative_takes(track):
    return list(track.get('alternativeLinks',{}).values())

def alternative_links(edit):
    title=edit['song']
    tune=f"{title}, {edit['style']} from {edit['artist']}."
    lines={'background':f"Manxer’s in the background. We’ve switched from YouTube to {tune} Bring Manxer back on screen and tap Try original to give the video another go.",
           'unavailable':f"YouTube couldn’t play that here. Here’s {tune} You can tap Try original, or open the song on YouTube."}
    links={}
    for reason,line in lines.items():
        host='Ellie' if reason=='background' else 'Kit'
        try:
            links[reason]=render(dict(kind='link',title=title,lines=[line]),[(host,line,
                'Friendly, matter of fact. Pause before the title and soften the last sentence.')],host)
        except (OSError,ValueError,HTTPException,wave.Error):
            print('::warning::Station music explanation unavailable',reason)
    return links

def select_music(tracks,library,manifest,state,hour):
    alts={s['alternative']['song']:s['alternative'] for s in manifest['tracks']+manifest.get('jukebox',[]) if s.get('alternative')}
    last=state.setdefault('music',{})
    def match(t):
        key=cue_topic(t)
        if not key:return
        _,_,backup,choices=next(row for row in MUSIC if row[0]==key)
        edit=station_edit(key,backup,alts)
        if not edit:return
        for r in sorted(choices,key=lambda c:last.get(c['video'],-100)):
            if hour-last.get(r['video'],-100)<8:continue
            title=cue_title(t)
            kind='vacancy' if t.get('bulletinHash') else 'feature' if t.get('company') else 'story'
            reason=f'Chosen for “{title}” · {key}.'
            return dict(r,kind='music',following=t['title'],cueHeadline=title,theme=key,cueKind=kind,
                        cueSource=t['citations'][-1]['url'] if kind=='vacancy' else t['source'],selectionReason=reason,
                        alternative=dict(edit,theme=key,reason=reason))
    def options(tracks):
        elapsed=list(accumulate((x['duration'] for x in tracks),initial=0))
        # Aim for two minutes of speech. Short editions can play one record after 90 seconds
        # if there is still a report to come. Do not move a jobs exchange away from its report.
        candidates=[]
        for i,t in enumerate(tracks[:-1]):
            if i<3 or elapsed[i+1]<90 or tracks[i+1].get('bulletinHash'):continue
            if not any(not x.get('bulletinHash') and x.get('kind') in (None,'headlines') for x in tracks[i+1:]):continue
            song=match(t)
            if song:
                rank=(0 if t.get('finalEvent') or t.get('explainer') else 1 if t.get('bulletinHash') or subject_cue(t,song['theme']) else 3 if t.get('company') else 2)
                candidates.append(((rank,last.get(song['video'],-100),abs(elapsed[i+1]-155)),i,song))
        return candidates if elapsed[-1]>=120 else []
    best=options(tracks)
    order=tracks
    if not best:
        # Move complete report blocks only. Keep the jobs sequence intact.
        before=[id(x) for x in tracks if x.get('bulletinHash')]
        for i in range(len(tracks)-1,3,-1):
            if not tracks[i].get('sourceGroup'):continue
            stop=i+1
            while stop<len(tracks) and tracks[stop].get('bulletinHash'):stop+=1
            for j in range(i-1,2,-1):
                if not tracks[j].get('sourceGroup'):continue
                test=tracks[:j]+tracks[i:stop]+tracks[j:i]+tracks[stop:]
                if not feature_safe(test) or before!=[id(x) for x in test if x.get('bulletinHash')]:continue
                if candidates:=options(test):
                    order,best=test,candidates
                    break
            if best:break
    if best:
        _,i,song=min(best,key=lambda option:option[0])
        try:song['presenterIntro']=record_intro(song,order[i],hour)
        except (OSError,ValueError,HTTPException,wave.Error):
            print('::warning::Music introduction unavailable')
        else:
            last[song['video']]=hour
            tracks[:]=order[:i+1]+[song]+order[i+1:]
    choices={}
    for item in sorted(library,key=lambda t:not t.get("archiveDate")):
        if len(choices)>=8:break
        song=match(item)
        if song and song['video'] not in choices:
            try:song['presenterIntro']=record_intro(song,item,hour)
            except (OSError,ValueError,HTTPException,wave.Error):continue
            choices[song['video']]=song
    manifest['jukebox']=list(choices.values())[:8]
    links={}
    for song in [*tracks,*manifest['jukebox']]:
        if not song.get('video') or not (edit:=song.get('alternative')):continue
        if edit['id'] not in links:links[edit['id']]=alternative_links(edit)
        song['alternativeLinks']=links[edit['id']]



ANNOUNCEMENT_AREAS = frozenset({'douglas','north','south','west','central','away'})

def editorial_announcement(value):
    """Validate a reviewed alert. maxPlays counts all plays, including the first."""
    if not isinstance(value,dict):
        raise ValueError('Announcement must be an object')
    key=value['key']
    if not isinstance(key,str) or not re.fullmatch('[a-z0-9][a-z0-9-]{0,63}',key):
        raise ValueError('Bad announcement key')
    def time_stamp(v):
        if not isinstance(v,str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',v):
            raise ValueError('Use a UTC timestamp for announcements')
        return int(datetime.fromisoformat(v.replace('Z','+00:00')).timestamp())
    start,end=time_stamp(value['startsAt']),time_stamp(value['endsAt'])
    plays,gap=value.get('maxPlays',2),value.get('gapMinutes',45)
    areas,recap=value.get('areas',[]),value.get('recap')
    if not 0<end-start<=86400 or type(plays) is not int or not 1<=plays<=3 or type(gap) is not int or not 20<=gap<=180:
        raise ValueError('Announcement validity or repeat limits out of bounds')
    if not isinstance(areas,list) or len(areas)>len(ANNOUNCEMENT_AREAS):
        raise ValueError('Bad announcement areas')
    if any(not isinstance(x,str) or x not in ANNOUNCEMENT_AREAS for x in areas):
        raise ValueError('Unknown announcement area')
    if recap is not None and (not isinstance(recap,str) or not recap.strip() or len(recap.encode())>1000):
        raise ValueError('Bad announcement recap')
    return dict(key=key,startsAt=start,endsAt=end,maxPlays=plays,gapMinutes=gap,areas=list(dict.fromkeys(areas))),recap

def archive_turns(summary):
    turns=[]
    for line in summary.split('\n\n'):
        # Keep a pair of questions together. Give a following answer to the other presenter.
        if '? ' in line and not line.endswith('?'):
            prompt,answer=line.rsplit('? ',1)
            turns.extend([prompt+'?',answer])
        else:turns.append(line)
    return turns


def render_archive(reserve):
    try:
        return merge_briefing([],reserve)[0]
    except (OSError,ValueError,HTTPException,wave.Error,EOFError,TimeoutError):
        print('::warning::Archive unavailable, preserving the current rundown')
        return []


def released_briefing(day,folder=None):
    # Only the public, same-day, hash-released script. Never read the local review queue.
    directory=Path(__file__).resolve().parent/'radio-desk' if folder is None else folder
    index=directory/'broadcast-releases.json'
    if not index.exists():return []
    stage='index'
    try:
        seals=json.loads(index.read_bytes())
        archive_cache={}
        digest=seals.get(day)
        if digest is None:return []
        stage='file or digest'
        raw=(directory/f'briefing-{day}.json').read_bytes()
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Desk digest mismatch')
        stage='document format'
        rows=json.loads(raw)
        if not isinstance(rows,list):raise ValueError('Bad briefing')
        def host(url):
            u=urlsplit(url)
            if u.scheme!='https' or not u.hostname or u.username is not None or u.password is not None:
                raise ValueError('Bad source link')
            return u.hostname
        reports=[]
        for row in rows:
            stage='story fields'
            if not all(isinstance(row[k],str) and row[k].strip() for k in ('headline','summary','publisher','url')):
                raise ValueError('Incomplete script')
            stage='source links'
            primary=host(row['url'])
            if not isinstance(row['citations'],list):raise ValueError('Bad citations')
            refs=[]
            hosts=set()
            for c in row['citations']:
                if not isinstance(c,dict) or not isinstance(c.get('label'),str) or not c['label'].strip():
                    raise ValueError('Missing citation label')
                hosts.add(host(c['url']))
                refs.append(dict(url=c['url'],label=c['label']))
            if not hosts-{primary}:raise ValueError('Incomplete evidence')
            stage='summary length'
            if len(row['summary'].encode())>2500:raise ValueError('Copy too long')
            stage='story metadata'
            turns=archive_turns(row['summary']) if row.get('archiveDate') else row['summary'].split('\n\n')
            reports.append(dict(title=row['headline'],publisher=row['publisher'],source=row['url'],
                                citations=refs,date=day,hosts='Kit and Ellie',briefingHash=digest,copyDigest=hashlib.sha256(row['summary'].encode()).hexdigest(),
                                category=category(row['headline'],source=row['publisher']),
                                script=[(('Kit','Ellie')[n%2],line,
                                         'Conversational reporting. Keep dates and conditions clear.' if row.get('archiveDate')
                                         else turn_direction(('Kit','Ellie')[n%2],line,turns[n-1] if n else '')+' Keep dates and conditions clear.')
                                        for n,line in enumerate(turns)]))
            if row.get('format')=='explainer':
                reports[-1]['explainer']=True
            if 'archiveDate' in row:
                # Archive selection and new narration need today's release AND the original seal.
                stamp=row['archiveDate']
                if not 0<(date.fromisoformat(day)-date.fromisoformat(stamp)).days<=30:raise ValueError('Archive outside review window')
                if stamp not in archive_cache:
                    original=(directory/f'briefing-{stamp}.json').read_bytes()
                    archive_cache[stamp]=(hashlib.sha256(original).hexdigest(),json.loads(original))
                seal,prior_rows=archive_cache[stamp]
                if seal!=row.get('archiveDigest') or seal!=seals.get(stamp):
                    raise ValueError('Archive approval changed')
                origin=next((q for q in prior_rows if q.get('url')==row['url'] and
                             q.get('citations')==row['citations'] and not q.get('announcement') and not q.get('archiveDate')),None)
                if not origin:
                    raise ValueError('Archive references changed')
                if any(_spoken_hold_key(u) in _SPOKEN_HOLD_KEYS for u in [row['url'],*(c['url'] for c in refs)]):
                    raise ValueError('Archive source on hold')
                reports[-1].update(archiveDate=stamp,onDemand=True,
                                   originalCopyDigest=hashlib.sha256(origin['summary'].encode()).hexdigest())
            if 'announcement' in row:
                stage='announcement metadata'
                try:
                    notice,recap=editorial_announcement(row['announcement'])
                    # maxPlays includes the original. Never repeat a full report as a short headline.
                    if row.get('shortRepeats') and not recap:notice['maxPlays']=1
                except (ValueError,KeyError,OverflowError,OSError):
                    # An invalid safety window must never turn this row into an unbounded repeat.
                    reports.pop()
                    print('::warning::Announcement withheld. Check timing and areas')
                    continue
                reports[-1]['announcement']=notice
                if recap:
                    reports[-1]['recapCopy']=recap
                    if row.get('shortRepeats') is True: reports[-1]['shortRepeats']=True
        return reports
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        print('::warning::Daily briefing withheld. Check',stage)
        return []

def evidence_index(tracks,existing):
    seen={a['url'] for a in existing}
    for item in tracks:
        if not item.get('briefingHash'):continue
        for c in item.get('citations',[]):
            if c['url'] in seen:continue
            seen.add(c['url'])
            yield dict(title=c['label'],url=c['url'],publisher=urlsplit(c['url']).hostname,
                       category=item.get('category','general'),date=item.get('archiveDate',item['date']),
                       method='Archive reference' if item.get('archiveDate') else 'Reporting reference')

def merge_briefing(desk,approved):
    # Discard old rendered desk clips, even on correction or withdrawal. render() caches exact takes.
    sources={item['source'] for item in approved}
    desk=[t for t in desk if not t.get('briefingHash') and t['source'] not in sources]
    covered={url for d in desk+approved for url in [d['source'],*(c['url'] for c in d.get('citations',[]))]}
    # Government feeds and desk citations sometimes disagree on the final
    # slash. Match both forms for speech only. Leave the source URLs intact.
    for url in tuple(covered):
        if re.fullmatch(r'https://www\.gov\.im/news/[0-9]{4}/[a-z]{3}/[0-9]{1,2}/[^/?#\s]+/?',url):
            path=url.rstrip('/')
            covered.update((path,path+'/'))
    for item in approved:
        meta=dict(item)
        script=meta.pop('script')
        recap=meta.pop('recapCopy',None)
        notice=meta.get('announcement')
        if notice and notice['endsAt']<=time.time():
            continue
        try:
            clip=render(meta,script)
        except (OSError,ValueError,HTTPException,wave.Error):
            print('::warning::Reviewed briefing audio unavailable')
            continue
        if recap:
            try:
                alternate=render({},[('Ellie',recap,'Clear, measured public service announcement.')],host='Ellie')
                clip['announcementRecap']={k:alternate[k] for k in ('id','duration')}
            except (OSError,ValueError,HTTPException,wave.Error):
                print('::warning::Announcement recap unavailable. The main recording remains available.')
        desk.append(clip)
    return desk,covered

FACTS_MAX_AGE = 120  # days since the government map was last reviewed

def island_facts(day,folder=None):
    """Office holders exported from the Britannic Atlas. Reference only: never spoken, and never able to stop a broadcast."""
    path=(Path(__file__).resolve().parent/'radio-desk' if folder is None else folder)/'island-facts.json'
    try:
        document=json.loads(path.read_bytes())
        if not 0<=(date.fromisoformat(day)-date.fromisoformat(document['reviewed'])).days<=FACTS_MAX_AGE:
            raise ValueError('Review is out of date')
        posts=[]
        for row in document['posts']:
            if not all(isinstance(row[k],str) and row[k].strip() for k in ('person','role','body','status')):
                raise ValueError('Incomplete post')
            if row['status'] not in ('current','acting','caretaker','elected'):raise ValueError('Not a holder')
            if not row['sources'] or any(urlsplit(s['url']).scheme!='https' or not s['label'].strip() for s in row['sources']):
                raise ValueError('Bad source')
            until=row.get('until','')
            # As on the map: a term recorded only to a year runs to its end; a month or a date is when the post passes on.
            if until and (day[:4]>until if len(until)==4 else day[:len(until)]>=until):continue
            if row.get('since','')>day:continue
            posts.append({k:row[k] for k in ('person','role','body','status','since','until','sources') if k in row})
        return dict(reviewed=document['reviewed'],source=document['source'],posts=posts) if posts else None
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as error:
        print('::warning::Island facts withheld:',error if type(error) is ValueError else type(error).__name__)
        return None

def publish_facts(day):
    facts=island_facts(day)
    if facts:(RADIO/'facts.json').write_bytes(encode(facts))
    else:(RADIO/'facts.json').unlink(missing_ok=True)

def check_day(day):
    if datetime.now(ISLAND).date().isoformat()!=day: raise ValueError('Rebuild after midnight')


def prioritise_notices(ordered):
    # Earliest expiry first. Python's stable sort preserves equal deadlines and other reports.
    return sorted(ordered,key=lambda t:t.get('announcement',{}).get('endsAt',float('inf')))

def order_reports(desk,segments,chosen,day):
    middle=(len(desk)+1)//2
    if desk and not any(a.get('date')==day for a in chosen):
        return [*desk[:middle],*segments,*desk[middle:]]
    return [*segments[:1],*desk[:middle],*segments[1:],*desk[middle:]]


def restore_playlists():
    keep=set()
    playlists=sorted(CACHE.glob('edition-*.json'),key=lambda p:p.stat().st_mtime,reverse=True)
    # The pinned base predates the ad-free rundown. Exclude those static playlists too.
    for legacy in RADIO.glob('edition-*.json'):
        document=json.loads(legacy.read_bytes())
        rows=document.get('tracks')
        if withdrawn_playlist(document) or not rows or any(t.get('kind')=='ad' for t in rows):
            legacy.unlink()
    retained=0
    for p in playlists:
        if retained>=3:
            p.unlink()
            continue
        if p.name!='edition-'+hashlib.sha256(p.read_bytes()).hexdigest()+'.json':raise ValueError('Invalid playlist')
        prev=json.loads(p.read_bytes())
        if withdrawn_playlist(prev):
            p.unlink()
            continue
        retained+=1
        if not prev.get('tracks') or any(t.get('kind')=='ad' for t in prev['tracks']):continue
        (RADIO/p.name).write_bytes(p.read_bytes())
        for key in ('tracks','library','clock','cues','jukebox'):
            for t in prev.get(key,[]):
                if intro:=t.get('presenterIntro'):
                    if not AUDIO_ID.fullmatch(intro['id']):raise ValueError('Invalid introduction audio')
                    keep.add(intro['id']+'.wav')
                variants=list(t.get('discussion',{}).values())
                variants.extend(alternative_takes(t))
                if recap:=t.get('announcementRecap'):
                    variants.append(recap)
                for variant in variants:
                    if not AUDIO_ID.fullmatch(variant['id']):raise ValueError('Invalid discussion audio')
                    keep.add(variant['id']+'.wav')
                if not t.get('video') and not t.get('audioUrl'):
                    if not AUDIO_ID.fullmatch(t['id']):raise ValueError('Invalid clip')
                    keep.add(t['id']+'.wav')
    for key in WITHDRAWN_AUDIO:
        (RADIO/'audio'/(key+'.wav')).unlink(missing_ok=True)
    for f in CACHE.glob('*.wav'):
        if f.name in keep: (RADIO/'audio'/f.name).write_bytes(f.read_bytes())
        else: f.unlink()
    if any(not (RADIO/'audio'/file).is_file() for file in keep):raise ValueError('Missing audio')
    return keep


def main():
    CACHE.mkdir(exist_ok=True)
    now=time.time()
    hour=int(now//3600)  # UTC hours since the Unix epoch, continuous across midnight
    day=datetime.fromtimestamp(now,ISLAND).date().isoformat()
    manifest=json.loads((RADIO/'manifest.json').read_bytes())
    memory=CACHE/'rotation.json'
    old=manifest['tracks']
    for row in old:
        # Never attach the old, generic studio asides to a story or sponsor.
        row.pop('moodLinks',None)
        row.pop('moodReadings',None)
    state=json.loads(memory.read_bytes()) if memory.exists() else {}
    if 'vacancies' not in state:
        try:
            prev=json.loads(read_public('https://marroccofella.github.io/manxer-radio/radio/manifest.json',3000000))['tracks']
        except (OSError,ValueError,KeyError,TypeError,HTTPException):
            prev=old
        state['vacancies']={'aired':{ref['url']:hour-1 for t in prev if t.get('bulletinHash')
                                   for ref in t.get('citations',[]) if '/role.php?id=' in ref['url']}}
    retry_before=time.monotonic()+FEED_RETRY_WINDOW
    articles,feeds=news(now,retry_before=retry_before)
    articles=[a for a in articles if a.get('date')]
    records=records_for_day(day,feeds,retry_before=retry_before)
    world,local=wider_desk(now,feeds,retry_before=retry_before)
    desk=[t for t in old if not t.get('kind') and t.get('source') and not t.get('bulletinHash') and t.get('date')==day]
    approved=released_briefing(day)
    desk,covered=merge_briefing(desk,[t for t in approved if not t.get('archiveDate')])
    reserve=[t for t in approved if t.get('archiveDate') and t['source'] not in covered]
    archive=render_archive(reserve) if reserve else []
    covered.update(url for t in archive for url in (t['source'],*(c['url'] for c in t['citations'])))
    if desk:
        pivot=hour%len(desk)
        desk=desk[pivot:]+desk[:pivot]
    presenter=('Kit','Ellie')[hour%2]
    lead=render(dict(title='Manxer Radio',date=day,hosts=presenter,kind='ident'),
                station_ident(datetime.fromtimestamp(now, ISLAND)),host=presenter)
    def words(title):
        return set(re.findall(r'[a-z]{4,}|20[0-9]{2}',title.lower()))-{'island','manx','isle','from','with','after','into','year','2026'}
    def duplicate(article):
        keys=words(article['title'])
        return article['url'] in covered or any(len(words(d['title'])&keys)>=2 for d in desk)
    reports=business_updates(day,articles,state,hour)
    updates=[u for u in reports if u['air'] and u['method']!='Business background']
    written={u['url'] for u in reports}
    indexed,pool=feed_lists(articles,written,duplicate)
    last=state.get('news',{})
    chosen=choose_news(pool,last,max(8,12-len(desk)),updates,today=day,now=now)
    aired={a['url'] for a in chosen+updates}
    state['news']={a['url']:hour if a['url'] in aired else last.get(a['url'],-1) for a in articles}
    # End the block on a specific story. It is the only possible cue for the next exchange.
    segments=render_groups([*chosen,*updates],day,hour,history=state.get('music',{}))
    if not segments and not desk:raise ValueError('No current reporting')
    business=[{k:v for k,v in u.items() if k not in ('air','exchange')} for u in reports]
    indexed.extend(business)
    for a in articles:
        if a['url'] not in written and COMPANY.search(a['title']) and a.get('category')=='business':
            business.append(dict(a,method='Reported'))
    business.sort(key=lambda a:a['date'],reverse=True)
    # Preserve every jobs handover by including the new reports before planning the joins.
    # Keep the full international index, but never read the feed headline over a desk correction.
    unreported_world=uncovered_headlines(world,covered)
    overseas=international(unreported_world,day,state,hour) or wider_reports(unreported_world,local,desk,state,hour,day)
    if overseas:desk.insert(1 if desk else 0,overseas)
    civic=island_notice(local,state,hour,day)
    if civic:desk.append(civic)
    # Each headline block can lead into a vacancy on the subject of the final headline only.
    ordered=order_reports(desk,segments,chosen,day)
    # Prioritise time-limited alerts before assigning the jobs and music joins.
    rows=prioritise_notices(ordered)
    woven,complete=safe_jobs(day,rows,state,now)
    if not complete:print('::warning::Employment coverage incomplete')
    tracks=[lead,*woven]
    job_clips=[t for t in woven if t.get('bulletinHash')]
    if document:=notice(records,state,hour,day):
        place=2
        while place<len(tracks) and tracks[place].get('bulletinHash'):place+=1
        tracks.insert(place,document)
    remaining=choose_news([a for a in pool if a not in chosen],last,30)
    library=render_groups(remaining,day,hour+3,library=True,history=state.get('music',{}))
    # A feature is separate from the editorial rundown and the two immutable vacancy reads.
    # Leave a full report after it. Do not displace either story-to-jobs join.
    places=[i for i in range(2,len(tracks)) if not tracks[i].get('bulletinHash')
            and any(x.get('sourceGroup') for x in tracks[i:])]
    if places:
        try:feature=company_feature(day,hour)
        except (OSError,ValueError,HTTPException,wave.Error):
            print('::warning::Business feature unavailable')
        else:
            tracks.insert(places[-1],feature)
    add_discussions(tracks,state,hour)
    library.extend(archive)
    music=Path(__file__).with_name('harbour-lights.mp3').read_bytes()
    if hashlib.sha256(music).hexdigest()!=HARBOUR_SHA:raise ValueError('Station edit differs')
    (RADIO/'licensed').mkdir(exist_ok=True)
    (RADIO/'licensed'/'harbour-lights.mp3').write_bytes(music)
    select_music(tracks,library,manifest,state,hour)
    # The publisher requires a nonempty library. A reference (not a second render)
    # preserves on-demand access in sparse hours. Stable keys prevent automatic replay.
    if not library:
        library=[dict(t,onDemand=True) for t in (segments or desk)]
    indexed.extend(evidence_index([*tracks,*library],indexed+records+world+local))
    groups=[t['sourceGroup'] for t in tracks if t.get('sourceGroup')]
    if len(set(groups))!=len(groups):raise ValueError('Repeated publisher block')
    if any(t.get('kind')=='ad' for t in tracks+library+manifest.get('cues',[])+manifest['jukebox']):
        raise ValueError('Advertising is disabled')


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
    manifest.update(modes=MODES,world=world,business=business,localDesk=local,feedCount=len(feeds),
                    sourceTotal=len(FEEDS)+len(DOCUMENTS)+len(WORLD)+len(ISLAND_DESK))
    if withdrawn_playlist(manifest):raise ValueError('Withdrawn recording in current playlist')
    raw=encode(manifest)
    name='edition-'+hashlib.sha256(raw).hexdigest()+'.json'
    (CACHE/name).write_bytes(raw)
    keep=restore_playlists()
    for ad in old:
        # Only prune obsolete advert copies inside the temporary build output.
        if ad.get('kind')=='ad' and re.fullmatch('[a-f0-9]{64}',ad['id']) and ad['id']+'.wav' not in keep:
            (RADIO/'audio'/(ad['id']+'.wav')).unlink(missing_ok=True)
    (RADIO/'manifest.json').write_bytes(raw)
    (RADIO/'sources.json').write_bytes(encode(dict(date=day,items=indexed+records+world+local,checked=now,feeds=feeds,run=manifest['run'])))
    publish_facts(day)
    page=SITE_DIR/'index.html'
    text,n=re.subn(r'manifest.updated < [\d.]+','manifest.updated < '+str(current),Path('player.html').read_text(encoding='utf8'))
    text,m=re.subn(r'edition-[a-f0-9]{64}.json',name,text)
    if n!=1 or m!=1:raise ValueError('Player changed, inspect')
    version=hashlib.sha256(text.encode()).hexdigest()[:16]
    page.write_text(text.replace("'PAGE_BUILD_ID'",json.dumps(version)),encoding='utf8')
    (RADIO/'page.json').write_bytes(encode(dict(page=version)))
    memory.write_bytes(encode(state))
    print(day,'feeds',len(feeds),'items',len(articles),'bulletins',len(job_clips),'clock',len(clock),'library',len(library))

if __name__=='__main__':
    try:
        main()
    finally:
        print('Gemini voice usage:', json.dumps(voice_usage(), sort_keys=True), flush=True)
