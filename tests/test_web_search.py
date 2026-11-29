"""Searching the web when someone asks (owner, November 28; V2's web search). Run 9a1c31ab: asked to
"search the web" about a quake in Los Angeles, Rex re-read the morning's stories five times and said he
had searched. Synthetic data, scripted providers and a fake search only; no network."""
from datetime import date
import json
import unittest

from r3x.contracts import Cancellation, Cancelled, ProviderFailure, ToolCall, Transcript
from r3x.output import TextOutput
from r3x.semantics import grounded_tools
from r3x.session import Session
from r3x.settings import Settings
from r3x.web_search import LOOKUPS_PER_DAY, WebSearch, grounded
from tests.test_memory_core import MemoryFixture, observation

QUAKE = {'found': True, 'event_date': '2026-11-28', 'sources': [{'outlet': 'Los Angeles Times', 'url': 'https://www.latimes.com/quake'}],
         'answer': 'A magnitude 5.0 earthquake hit near Los Angeles this afternoon [source](https://www.latimes.com/quake), '
                   'shaking much of the basin; no serious damage was reported.'}
PAGES = ['https://www.latimes.com/quake', 'https://earthquake.usgs.gov/x']


class FakeSearch:
    """A paid hosted search stand-in: records each prompt and returns a scripted answer."""

    def __init__(self, answer=QUAKE, pages=PAGES, searches=1, failure=None):
        from r3x.providers import Capability
        self.capability = Capability('web_search', 'fake', 'test', 'fake-model')
        self.answer, self.pages, self.searches, self.failure = answer, pages, searches, failure
        self.prompts, self.schemas = [], []

    def start(self): pass
    def cancel(self): pass
    def close(self): pass

    def search(self, prompt, schema=None, name='stories'):
        self.prompts.append(prompt)
        self.schemas.append((name, schema))
        if self.failure:
            raise ProviderFailure(self.failure)
        return self.answer, list(self.pages), {'input_tokens': 900, 'web_search_calls': self.searches}


class Trace:
    def __init__(self): self.events = []
    def emit(self, event, **fields): self.events.append((event, fields))


class GroundingTests(unittest.TestCase):
    TODAY = date(2026, 11, 28)

    def test_a_backed_answer_is_kept_without_links_and_with_its_day(self):
        result = grounded(QUAKE, PAGES, 1, self.TODAY)
        self.assertTrue(result['found'])
        self.assertEqual(result['sources'], ['Los Angeles Times'])
        self.assertNotIn('http', result['answer'])
        self.assertIn('this afternoon source, shaking', result['answer'])
        self.assertIn('which is today', result['when'])

    def test_an_answer_no_searched_page_backs_is_not_offered_as_found(self):
        made_up = {**QUAKE, 'sources': [{'outlet': 'Somewhere', 'url': 'https://invented.example/q'}]}
        result = grounded(made_up, PAGES, 1, self.TODAY)
        self.assertEqual((result['found'], result['answer'], result['sources']), (False, '', []))
        self.assertIn('never fill the gap from memory', result['meaning'])

    def test_no_search_means_nothing_found_even_with_an_answer(self):
        result = grounded(QUAKE, [], 0, self.TODAY)
        self.assertEqual((result['found'], result['answer']), (False, ''))
        self.assertIn('never answer it from memory', result['meaning'])

    def test_not_found_keeps_what_the_search_did_turn_up(self):
        older = {'found': False, 'event_date': None, 'answer': 'The newest report is a 3.1 near Ridgecrest on Tuesday.',
                 'sources': [{'outlet': 'USGS', 'url': 'https://earthquake.usgs.gov/x'}]}
        result = grounded(older, PAGES, 2, self.TODAY)
        self.assertEqual((result['found'], result['sources']), (False, ['USGS']))
        self.assertIn('Ridgecrest', result['answer'])
        self.assertIn('never that you cannot search', result['meaning'])

    def test_a_far_off_or_broken_date_is_left_out(self):
        for when in ('1977-05-25', 'May 25', None):
            self.assertNotIn('when', grounded({**QUAKE, 'event_date': when}, PAGES, 1, self.TODAY))


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_795_900_000.   # November 28, 2026.
        self.search = FakeSearch()
        self.web = WebSearch(self.search, Settings(), clock=lambda: self.now)
        self.web.trace = Trace()

    def test_one_search_for_the_question_with_the_home_city_and_date(self):
        result = self.web.lookup('magnitude 5.0 earthquake Los Angeles today')
        self.assertTrue(result['found'])
        self.assertEqual((result['query'], result['searched']), ('magnitude 5.0 earthquake Los Angeles today', 'just now'))
        prompt = self.search.prompts[0]
        self.assertIn('magnitude 5.0 earthquake Los Angeles today', prompt)
        self.assertIn('Sacramento, CA', prompt)
        self.assertIn('2026', prompt)
        self.assertEqual(self.search.schemas[0][0], 'lookup')
        event, fields = self.web.trace.events[-1]
        self.assertEqual((event, fields['found'], fields['searches'], fields['pages']), ('web_search', True, 1, 2))

    def test_the_same_question_within_ten_minutes_is_not_paid_for_again(self):
        self.web.lookup('Star Wars 50th anniversary events')
        self.now += 300
        again = self.web.lookup('star wars 50th anniversary events')
        self.assertEqual(len(self.search.prompts), 1)
        self.assertIn('same search', again['searched'])
        self.now += 400
        self.web.lookup('Star Wars 50th anniversary events')
        self.assertEqual(len(self.search.prompts), 2)

    def test_a_daily_limit_stops_a_runaway_loop(self):
        for n in range(LOOKUPS_PER_DAY):
            self.web.lookup(f'question number {n}')
        with self.assertRaisesRegex(ValueError, 'SearchDailyLimitReached'):
            self.web.lookup('one more question')
        self.now += 86_400
        self.web.lookup('one more question')   # A new day.

    def test_an_empty_query_is_rejected_unpaid(self):
        with self.assertRaisesRegex(ValueError, 'SearchQueryRequired'):
            self.web.lookup('  ')
        self.assertEqual(self.search.prompts, [])

    def test_a_newer_turn_cancels_after_the_search_but_keeps_it_for_reuse(self):
        cancel = Cancellation()
        cancel.event.set()
        with self.assertRaises(Cancelled):
            self.web.lookup('who won the Kings game', cancel)
        self.assertTrue(self.web.lookup('who won the Kings game')['found'])
        self.assertEqual(len(self.search.prompts), 1)


class SearchRequestTests(unittest.TestCase):
    """The lookup search must search; the daily news request is unchanged."""

    class Client:
        def __init__(self): self.sent = []
        def post(self, url, json=None, **kwargs):
            self.sent.append(json)
            body = {'output': [{'type': 'web_search_call', 'action': {'sources': [{'url': PAGES[0]}]}},
                               {'type': 'message', 'content': [{'type': 'output_text', 'text': '{"found": false}'}]}],
                    'usage': {'input_tokens': 5}}
            return type('Response', (), {'status_code': 200, 'json': lambda self: body})()

    def test_only_the_lookup_forces_a_search(self):
        from r3x.adapters.hosted import OpenAINewsSearch
        from r3x.web_search import ANSWER_SCHEMA, capability
        lookup = OpenAINewsSearch('key', capability=capability('gpt-6-luna'), timeout=20, always_search=True)
        daily = OpenAINewsSearch('key')
        for provider in (lookup, daily):
            provider.client = self.Client()
        answer, sources, usage = lookup.search('find it', ANSWER_SCHEMA, 'lookup')
        self.assertEqual((answer, sources, usage['web_search_calls']), ({'found': False}, [PAGES[0]], 1))
        sent = lookup.client.sent[0]
        self.assertEqual((sent['tool_choice'], sent['text']['format']['name']), ('required', 'lookup'))
        daily.search('stories please')
        self.assertNotIn('tool_choice', daily.client.sent[0])
        self.assertEqual(daily.client.sent[0]['text']['format']['name'], 'stories')
        self.assertEqual(lookup.capability.name, 'web_search')


class SearchConversationTests(MemoryFixture):
    def turn(self, text, call, answer_text):
        class Brain:
            def __init__(self): self.snapshots = []
            def reply(self, snapshot, cancel):
                self.snapshots.append(snapshot)
                yield answer_text if snapshot.continuation else call
        brain = Brain()
        self.begin(text)
        session = Session('session', brain, TextOutput(self.state.trace), self.state.trace, self.state)
        self.addCleanup(session.close)
        result = session.process_turn(self.state.current[1], Transcript(text, 0, True), 0, observation())
        output = next(json.loads(r['output']) for r in brain.snapshots[-1].continuation
                      if r.get('type') == 'function_call_output')
        return brain, result, output

    def test_asked_to_search_the_web_he_searches_and_answers_from_it(self):
        search = FakeSearch()
        self.state.web_search = WebSearch(search, Settings())
        brain, result, output = self.turn('Search the web for the earthquake in LA today.',
            ToolCall('s', 'search_web', {'say_first': 'Ooh, hang on.', 'query': 'earthquake Los Angeles today'}),
            'The LA Times says a 5.0 hit near Los Angeles this afternoon.')
        self.assertIn('search_web', {d['name'] for d in grounded_tools(brain.snapshots[0].context)})
        self.assertEqual((output['outcome'], output['data']['found']), ('ok', True))
        self.assertEqual(output['data']['sources'], ['Los Angeles Times'])
        self.assertEqual(len(search.prompts), 1)
        self.assertEqual(result.completed_text, ['Ooh, hang on.', 'The LA Times says a 5.0 hit near Los Angeles this afternoon.'])

    def test_offered_on_a_persons_turn_only_when_the_search_is_running(self):
        self.begin('Hello there.')
        self.assertNotIn('search_web', {d['name'] for d in grounded_tools(self.state.context())})
        self.assertIn('search_web', {d['name'] for d in grounded_tools({**self.state.context(), 'web_search_available': True})})
        self.assertNotIn('search_web', {d['name'] for d in grounded_tools(
            {'trigger': 'conversation_lull', 'web_search_available': True})})

    def test_a_failed_or_missing_search_is_a_structured_result(self):
        self.begin('Look up who won the World Series.')
        missing = self.call('search_web', {'say_first': 'Hmm.', 'query': 'World Series winner'})
        self.assertEqual((missing.outcome, missing.reason), ('rejected', 'WebSearchUnavailable'))
        self.state.web_search = WebSearch(FakeSearch(failure='OpenAIReadTimeout'), Settings())
        self.begin('Look up who won the World Series.')
        failed = self.call('search_web', {'say_first': 'Hmm.', 'query': 'World Series winner'})
        self.assertEqual((failed.outcome, failed.reason), ('failed', 'ProviderFailure'))

    def test_the_news_list_now_points_to_the_search(self):
        from r3x.semantics import TOOLS
        news = next(t for t in TOOLS if t['name'] == 'news_today')['description']
        self.assertIn('search_web', news)
        self.assertNotIn('no web search', news)


class SettingTests(unittest.TestCase):
    def test_the_switch_is_on_by_default_and_validated(self):
        self.assertTrue(Settings().web_search_enabled)
        with self.assertRaises(ValueError):
            Settings(web_search_enabled='yes')


if __name__ == '__main__':
    unittest.main()
