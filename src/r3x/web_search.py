"""Looking something up on the web when a person asks (owner, November 28).

Run 9a1c31ab: told of a 5.0 earthquake in Los Angeles and asked to "search the web", Rex re-read
the morning's fetched stories (news_today) five times, said "proper search this time" over a
search that never ran, and at last said he could not search. V2 had this
(`intelligence/web_search.py`, see V2_REFERENCE.md); V3 had ported only its daily news.

V2's search model also wrote Rex's spoken answer. Here the one conversation model asks
(search_web) and answers: this module runs one hosted search for the question, returns a few
plain sentences with where they came from, and keeps them only when a page the search returned
backs them. Nothing is saved or spoken here.
"""
from datetime import datetime
import re
import threading
import time

from .providers import Capability

TIMEOUT_SECONDS = 20       # V2 WEB_SEARCH_TIMEOUT_SECS: bounded, so a hung search cannot hold the turn.
REUSE_SECONDS = 600        # The same question again within ten minutes reads the last answer, unpaid.
LOOKUPS_PER_DAY = 40       # A runaway loop costs at most this many paid searches a local day.
ANSWER_CHARACTERS = 700

ANSWER_SCHEMA = {"type": "object", "additionalProperties": False,
                 "required": ["found", "answer", "event_date", "sources"], "properties": {
    "found": {"type": "boolean"}, "answer": {"type": "string"}, "event_date": {"type": ["string", "null"]},
    "sources": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                "required": ["outlet", "url"], "properties": {"outlet": {"type": "string"}, "url": {"type": "string"}}}}}}

_LINK = re.compile(r'\[([^\]]+)\]\([^)]*\)|\(?\bhttps?://\S+\)?|\bwww\.\S+')   # V2 strip_links: never read a URL aloud.


def capability(model: str) -> Capability:
    return Capability('web_search', 'hosted web search', 'a web search when someone asks Rex to look something up',
                      model, ('httpx',), (f'network; one paid search per question, {TIMEOUT_SECONDS} s timeout, '
                                          f'at most {LOOKUPS_PER_DAY} a day',), required=False)


def prompt(query: str, now: datetime, home: str) -> str:
    when = now.strftime('%A, %B %-d, %Y, %-I:%M %p')
    return (f"It is {when} local time in {home}. A person asked a home robot to look this up on the web: {query}\n"
            "Search the web, again if the first results do not settle it, and answer in at most three short "
            "plain sentences that will be read aloud: the concrete facts (names, numbers, places) and when it "
            "happened. A question about today or something recent needs a report from that time; an older "
            "report does not answer it, so say what the newest one you found is. found is true only when the "
            "pages you found answer the question; otherwise false, and answer says briefly what the search did "
            "turn up. No links, citations or markdown in answer. event_date: YYYY-MM-DD of the event the answer "
            "is about, or null when it is not one event or the pages do not say. sources: the pages you "
            "actually used, each with outlet (who published it) and url.")


def grounded(answer: dict, sources: list[str], searches: int, today) -> dict:
    """The result the conversation model sees: what the search found, only as far as its pages back it."""
    from .news import _host, timing
    from .observations import Plain, https_url
    hosts = {_host(u) for u in sources if isinstance(u, str)}
    used = []
    for item in answer.get('sources') or []:
        try:
            url = https_url(item['url'])
        except (KeyError, TypeError, ValueError):
            continue
        if url in sources or _host(url) in hosts:
            used.append(Plain.text(str(item.get('outlet') or ''))[:80] or _host(url))
    text = ' '.join(_LINK.sub(lambda m: m.group(1) or '', Plain.text(str(answer.get('answer') or ''))).split())
    text = text[:ANSWER_CHARACTERS]
    when = answer.get('event_date')
    try:
        when_said = timing(when, today) if when and abs((datetime.fromisoformat(when).date() - today).days) <= 3660 else None
    except (TypeError, ValueError):
        when_said = None
    if not searches:
        return {'found': False, 'answer': '', 'sources': [],
                'meaning': 'The search did not run, so you found nothing. Say the search came up empty this time; '
                           'never answer it from memory as if you had looked it up.'}
    if answer.get('found') is True and text and used:
        return {'found': True, 'answer': text, 'sources': list(dict.fromkeys(used))[:4],
                **({'when': when_said} if when_said else {}),
                'meaning': 'You searched the web just now and this is what those pages say. Answer from it in your own '
                           'words, naming where you found it (an outlet, never a link); it is a report, not something '
                           'you saw. Do not add facts it does not have.'}
    return {'found': False, 'answer': text if used else '', 'sources': list(dict.fromkeys(used))[:4],
            'meaning': 'You searched the web just now and it did not settle this. Say so plainly, with what it did '
                       'turn up if anything; never that you cannot search, and never fill the gap from memory as if '
                       'you had found it. If they know something you did not find, it may simply be too new.'}


class WebSearch:
    """search_web's lookups: one hosted search per question, reused for ten minutes, budgeted per day."""

    def __init__(self, search, settings, clock=time.time):
        self.search, self.settings, self.clock, self.trace = search, settings, clock, None
        self.capability = capability(search.capability.model)
        self.lock = threading.Lock()
        self.recent, self.day = {}, (None, 0)

    def start(self):
        self.search.start()

    def cancel(self):
        self.search.cancel()

    def close(self):
        self.search.close()

    def lookup(self, query: str, cancel=None) -> dict:
        from .observations import Plain
        query = ' '.join(Plain.text(query or '').split())[:200]
        if len(query) < 3:
            raise ValueError('SearchQueryRequired')
        now = self.clock()
        local = datetime.fromtimestamp(now).astimezone()
        key = query.casefold()
        with self.lock:
            seen = self.recent.get(key)
            if seen and now - seen[0] < REUSE_SECONDS:
                return {**seen[1], 'query': query, 'searched': 'a few minutes ago; this is the same search'}
            day, count = self.day
            if day == local.date() and count >= LOOKUPS_PER_DAY:
                raise ValueError('SearchDailyLimitReached')
            self.day = (local.date(), (count if day == local.date() else 0) + 1)
        started = time.monotonic()
        answer, sources, usage = self.search.search(prompt(query, local, self.settings.weather_location),
                                                    ANSWER_SCHEMA, 'lookup')
        result = grounded(answer, sources, usage.get('web_search_calls', 0), local.date())
        with self.lock:
            self.recent = {k: v for k, v in self.recent.items() if now - v[0] < REUSE_SECONDS}
            self.recent[key] = (now, result)
        if self.trace:
            self.trace.emit('web_search', query=query, found=result['found'], sources=result['sources'],
                            pages=len(sources), searches=usage.get('web_search_calls', 0),
                            seconds=round(time.monotonic() - started, 2),
                            usage={k: v for k, v in usage.items() if isinstance(v, (int, float))})
        if cancel is not None:
            cancel.check()   # Paid for and kept for reuse; a newer turn still wins.
        return {**result, 'query': query, 'searched': 'just now'}
