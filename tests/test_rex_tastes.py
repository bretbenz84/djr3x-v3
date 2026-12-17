"""Rex's own tastes, his rapport with people and the daily reflection (docs/REX_PREFERENCES_PLAN.md,
December 12). "Someone who lives with Rex should gradually come to know what he loves, what he dreads and
what he can't resist investigating", and someone who does not like him is a goal (owner, October 20).

Production Session, state owner and store with fake clocks, a scripted reply model and a scripted
reflection model; temporary databases; no I/O. Synthetic people and conversations throughout: none of
this shows how the opinions sound, how a greeting feels, or what a real reflection model proposes."""
import json
from types import SimpleNamespace
from uuid import uuid4

from r3x import jokes, preferences, rapport, reflection
from r3x.contracts import ProviderFailure
from tests import test_memory_core as memory_tests
from tests.test_curiosity import CuriosityFixture, say

DAY = 86400.
T0 = 1.78e9      # A wall-clock moment; each test moves its own clock from here.


def no_change(facts):
    return {'rapport': {'change': 'none', 'read_revision': 0, 'warmth': 'unknown', 'teasing': 'unknown',
                        'what_works': '', 'reason': '', 'sources': []}, 'tastes': [], 'goals': []}


def taste(kind, topic, supporting=(), conflicting=(), preference_id='', revision=0, stance='like',
          interest='high', view='Drawn to how the thing is put together.', favorite=''):
    return {'kind': kind, 'preference_id': preference_id, 'read_revision': revision, 'topic': topic, 'aliases': [],
            'stance': stance, 'interest': interest, 'view': view, 'reason': 'It kept pulling him in.',
            'traits': ['mechanical_curiosity'], 'supporting': list(supporting), 'conflicting': list(conflicting),
            'favorite_category': favorite}


class Reflector:
    """The reflection model: answers each batch with what the test scripts, and reports its tokens."""
    def __init__(self, answer=no_change, model='gpt-5.6-terra'):
        self.answer, self.calls, self.trace = answer, [], None
        self.capability = SimpleNamespace(name='reflection', model=model)

    def reflect(self, facts, cancel):
        self.calls.append(json.loads(facts))
        if isinstance(self.answer, BaseException):
            raise self.answer
        if self.trace:
            self.trace.emit('model_usage', model=self.capability.model, turn_id='reflection',
                            input_tokens=9000, output_tokens=400)
        return self.answer(self.calls[-1])


class TasteFixture(CuriosityFixture):
    def setUp(self):
        super().setUp()
        self.wall = T0
        self.state.wall_clock = lambda: self.wall

    def exchange(self, person, they, rex='Heh.', basis='voice', seen=None, session='visit', other_voice=None):
        """One saved exchange with its evidence, written as the conversation record would have."""
        turn = uuid4().hex
        speaker = ({'person_id': person, 'state': 'supported'} if basis == 'voice' else
                   {'person_id': None, 'state': 'unresolved'})
        audience = {'voice': 'supported_speaker', 'alone': 'recognized_visible_person',
                    'carried': 'recently_recognized_person'}[basis]
        seen = [person] if seen is None and basis != 'carried' else (seen or [])
        self.at += 5
        with self.store.transaction() as conn:
            conn.execute('INSERT INTO turns VALUES(?,?,?,?,?,?)', (turn, session, uuid4().hex, they, json.dumps(
                {'attribution': speaker}), self.at))
            if other_voice:
                conn.execute('INSERT INTO turns VALUES(?,?,?,?,?,?)', (uuid4().hex, session, uuid4().hex, 'Hi.', json.dumps(
                    {'attribution': {'person_id': other_voice, 'state': 'supported'}}), self.at + 30))
            conn.execute('INSERT INTO conversation_exchanges VALUES(?,?,?,?,?,?,?,?,?)',
                         (turn, session, person, turn, self.wall, they, rex, 'completed', 'human_turn'))
            conn.execute('INSERT INTO conversation_exchange_evidence VALUES(?,?)', (turn, json.dumps(
                {'speaker': speaker, 'audience_basis': audience, 'visible_people': [{'identity': p} for p in seen]})))
        self.wall += 60
        return turn

    def reflect(self, answer=no_change, monthly=2.5, model='gpt-5.6-terra'):
        self.reflector = Reflector(answer, model)
        self.review = reflection.Reflection(self.state, self.reflector, monthly, emit=self.state.trace.emit,
                                            wall_clock=lambda: self.wall)
        return self.review.at_shutdown('visit')

    def tomorrow(self):
        self.wall += DAY

    def opinions(self, snapshot):
        return [view['topic'] for view in (snapshot.context.get('rex_opinions') or {}).get('views', [])]


class EverydayOpinionTests(TasteFixture):
    def test_a_subject_he_has_a_view_on_reaches_the_reply_and_nothing_else_does(self):
        self.enroll('Bret')
        self.start(say('Pooey.'), say('Fine.'), say('Go on.'))
        self.hear("We're going camping again this weekend.")
        offered = self.brain.snapshots[0].context['rex_opinions']
        self.assertEqual([(v['topic'], v['stance'], v['interest'], v['voiced']) for v in offered['views']],
                         [('camping', 'dislike', 'moderate', 'never')])
        self.assertIn('never wording', offered['meaning'])
        self.assertEqual(len(self.brain.snapshots), 1)                       # One generation for the reply.
        self.assertEqual(self.store.rows('SELECT * FROM rex_preferences'), [])   # Offering a view writes no taste.
        self.hear('How was your afternoon?')
        self.assertEqual(self.opinions(self.brain.snapshots[1]), ['camping'])    # Still the talk around it.
        for _ in range(4):
            self.hear('Anyway, the dishwasher broke.')
        self.assertNotIn('rex_opinions', self.brain.snapshots[-1].context)       # The subject has gone by.

    def test_a_view_counts_as_voiced_only_when_his_line_was_heard(self):
        self.start(say('A tent. You own a house.'), say('Still a tent.'))
        self.hear('We bought a new tent.')
        self.assertEqual([dict(r) for r in self.store.rows('SELECT topic_key, times FROM rex_preference_said')],
                         [{'topic_key': 'camping', 'times': 1}])
        self.assertIn({'event': 'taste_voiced', 'topics': ['camping']},
                      [{k: r[k] for k in ('event', 'topics')} for r in self.trace.rows if r['event'] == 'taste_voiced'])
        self.hear('It is a very nice tent.')
        self.assertEqual(self.brain.snapshots[1].context['rex_opinions']['views'][0]['voiced'], 'just now')

    def test_a_line_that_never_mentions_it_is_not_counted(self):
        self.start(say('Sounds like a plan.'))
        self.hear('I was thinking about the gym.')
        self.assertEqual(self.opinions(self.brain.snapshots[0]), ['physical exercise'])
        self.assertEqual(self.store.rows('SELECT * FROM rex_preference_said'), [])

    def test_asked_about_himself_he_has_his_own_tastes_in_front_of_him(self):
        # December 12: "Tell me about your interests" names no subject, so no view was offered and he
        # claimed one of the asker's saved interests.
        bret = self.enroll('Bret')
        self.start(say('Sports cars and cats.'), say('Vacuum cleaners.'))
        self.hear('Tell me about your interests.')
        context = self.brain.snapshots[0].context
        self.assertNotIn('rex_opinions', context)
        mine = context['rex_tastes']
        self.assertEqual([t['topic'] for t in mine['drawn_to']], ['sports cars', 'vacuum cleaners', 'cats'])
        self.assertEqual([t['topic'] for t in mine['not_for_you']], ['camping', 'gardening', 'physical exercise'])
        self.assertIn('theirs', mine['meaning'])
        self.assertEqual(len(self.brain.snapshots), 1)
        self.assertEqual(self.store.rows('SELECT * FROM rex_preferences'), [])
        self.assertEqual({r['topic_key']: r['times'] for r in self.store.rows('SELECT * FROM rex_preference_said')},
                         {'sports_cars': 1, 'cats': 1})
        exchange = reflection.batch(self.store, bret, self.wall)['exchanges'][0]
        self.assertEqual(set(exchange['had_view_in_front']), preferences.SEED_KEYS)
        self.hear('What else?')
        more = self.brain.snapshots[1].context['rex_tastes']['drawn_to']
        self.assertEqual([(v['topic'], v['voiced']) for v in more],
                         [('vacuum cleaners', 'never'), ('sports cars', 'just now'), ('cats', 'just now')])

    def test_the_owner_can_switch_his_opinions_off(self):
        self.start(say('Sure.'))
        self.session.tastes_enabled = False
        self.hear('We are going camping.')
        self.assertNotIn('rex_opinions', self.brain.snapshots[0].context)
        self.assertNotIn('rex_tastes', self.brain.snapshots[0].context)
        self.assertNotIn('rapport', self.brain.snapshots[0].context)

    def test_at_most_three_views_and_a_word_two_topics_share_chooses_neither(self):
        tastes = preferences.current(self.store, T0)
        found = preferences.relevant(tastes, 'Camping, cats, the gym, and a vacuum in a sports car.')
        self.assertEqual(len(found), preferences.OFFERED)
        self.assertEqual(preferences.relevant(tastes, 'The political camps are scattered.'), [])   # Whole words only.
        shared = {'a': {'aliases': ('track',), 'label': 'a'}, 'b': {'aliases': ('track',), 'label': 'b'}}
        self.assertEqual(preferences.relevant(shared, 'A track day.'), [])

    def test_the_view_he_was_handed_is_kept_with_the_exchange(self):
        self.enroll('Bret')
        self.start(say('Cats run this house.'))
        self.hear('The cat knocked my coffee over.')
        exchange = self.store.rows('SELECT id FROM conversation_exchanges')[0]['id']
        self.assertEqual({r['topic_key'] for r in self.store.rows(
            'SELECT topic_key FROM rex_preference_shown WHERE exchange_id=?', (exchange,))}, preferences.SEED_KEYS)
        self.assertEqual(self.store.rows('SELECT times FROM rex_preference_said WHERE topic_key="cats"')[0]['times'], 1)

    def test_the_owner_can_correct_remove_and_add_opinions(self):
        with self.store.transaction() as conn:
            preferences.owner_set(conn, 'camping', 'like', 'high', 'Has come round to a good campfire.', T0)
            preferences.owner_remove(conn, 'cats', T0)
            preferences.owner_set(conn, 'model trains', 'like', 'high', 'Loves a small machine doing a big job.', T0,
                                  ['train set'])
        tastes = preferences.current(self.store, T0)
        self.assertEqual(tastes['camping']['stance'], 'like')
        self.assertIn('tent', tastes['camping']['aliases'])            # The reviewed words still find it.
        self.assertNotIn('cats', tastes)
        self.assertEqual([t['label'] for t in preferences.relevant(tastes, 'He got a train set and a kitten.')],
                         ['model trains'])
        listed = {t['topic_key']: t for t in preferences.listing(self.store, T0)}
        self.assertEqual((listed['cats']['status'], listed['cats']['guides_replies']), ('retired', False))
        self.assertTrue(listed['camping']['pinned'])


class RapportEvidenceTests(TasteFixture):
    def test_which_exchanges_count(self):
        bret, jeremy = self.enroll('Bret'), self.enroll('Jeremy', memory_tests.B)
        row = lambda turn: self.store.rows('SELECT * FROM conversation_exchanges WHERE id=?', (turn,))[0]
        self.assertEqual(rapport.basis(self.store, row(self.exchange(bret, 'Good one.'))), rapport.MATCHED)
        # The owner's ruling of December 12: alone with one recognized person counts, voice unsure.
        self.assertEqual(rapport.basis(self.store, row(self.exchange(jeremy, 'Ha.', basis='alone', session='his visit'))),
                         rapport.ALONE)
        # Somebody else in view, a carried audience, or another known voice around: it does not.
        self.assertIsNone(rapport.basis(self.store, row(self.exchange(jeremy, 'Ha.', basis='alone', seen=[jeremy, bret],
                                                                      session='his visit'))))
        self.assertIsNone(rapport.basis(self.store, row(self.exchange(jeremy, 'Ha.', basis='carried', session='his visit'))))
        self.assertIsNone(rapport.basis(self.store, row(self.exchange(jeremy, 'Ha.', basis='alone', session='party',
                                                                      other_voice=bret))))

    def test_the_report_says_how_many_people_the_alone_rule_reaches(self):
        bret, jeremy = self.enroll('Bret'), self.enroll('Jeremy', memory_tests.B)
        for _ in range(2):
            self.exchange(bret, 'Hello.', session='morning')
            self.exchange(jeremy, 'Hey.', basis='alone', session='evening')
            self.tomorrow()
        report = rapport.evidence_report(self.store)
        self.assertEqual((report['people_with_enough_by_voice'], report['people_with_enough_with_alone_rule']), (1, 2))
        self.assertEqual({r['name']: r['alone_with_person'] for r in report['people']}['Jeremy'], 2)


class RapportTests(TasteFixture):
    def warm(self, facts, what='Teasing about his cars got him going; shop talk fell flat.'):
        ids = [e['id'] for e in facts['experiences'] if e['counts_for_rapport']]
        return {**no_change(facts), 'rapport': {
            'change': 'update', 'read_revision': facts['person']['rapport_so_far']['revision'], 'warmth': 'warm',
            'teasing': 'enjoys_it', 'what_works': what, 'reason': 'He kept topping the jokes.', 'sources': ids}}

    def test_an_impression_changes_a_greeting_only_after_two_separate_days(self):
        jeremy = self.enroll('Jeremy', memory_tests.B)
        self.exchange(jeremy, 'Oh, you again. Nice paint job.', basis='alone')
        done = self.reflect(self.warm)
        self.assertEqual((done['status'], done['rapport']['status']), ('finished', 'tentative'))
        self.assertIsNone(rapport.arrival(self.store, jeremy, self.wall))
        self.tomorrow()
        self.exchange(jeremy, 'There he is. Still crooked.', basis='alone')
        self.assertEqual(self.reflect(self.warm)['rapport']['status'], 'accepted')
        cue = rapport.arrival(self.store, jeremy, self.wall)
        self.assertEqual((cue['warmth'], cue['teasing']), ('warm', 'enjoys_it'))
        self.assertIn('shop talk fell flat', cue['what_works'])
        self.assertNotIn('win_over', cue)

    def test_the_reply_and_the_goal_planner_see_it_only_with_that_person(self):
        bret, jeremy = self.enroll('Bret'), self.enroll('Jeremy', memory_tests.B)
        for _ in range(2):
            self.exchange(jeremy, 'Good one, bucket.')
            self.reflect(self.warm)
            self.tomorrow()
        self.start(say('There he is.'), say('Evening.'))
        self.hear('Hey Rex.', memory_tests.B)                     # Jeremy's own voice.
        self.assertEqual(self.brain.snapshots[0].context['rapport']['warmth'], 'warm')
        self.hear('Hello Rex.', memory_tests.A)                   # Bret speaks: nothing of Jeremy's is offered.
        self.assertNotIn('rapport', self.brain.snapshots[1].context)

    def test_cool_means_win_them_over_and_old_caution_fades(self):
        jeremy = self.enroll('Jeremy', memory_tests.B)
        cool = lambda facts: {**self.warm(facts, 'Car jokes went nowhere; he did laugh at the dog story.'),
                              'rapport': {**self.warm(facts)['rapport'], 'warmth': 'cool', 'teasing': 'careful',
                                          'what_works': 'Car jokes went nowhere; he did laugh at the dog story.'}}
        for _ in range(2):
            self.exchange(jeremy, 'Mm.')
            self.reflect(cool)
            self.tomorrow()
        cue = rapport.arrival(self.store, jeremy, self.wall)
        self.assertEqual((cue['warmth'], cue['win_over']), ('cool', True))
        self.assertIn('never a reason to back off', cue['meaning'])
        later = rapport.arrival(self.store, jeremy, self.wall + (rapport.COOL_FADES_DAYS + 2) * DAY)
        self.assertNotIn('warmth', later)                         # Faded to no impression; what worked is kept.
        self.assertNotIn('win_over', later)
        self.assertIn('dog story', later['what_works'])

    def test_a_proposal_must_stand_on_exchanges_that_count(self):
        jeremy = self.enroll('Jeremy', memory_tests.B)
        self.exchange(jeremy, 'Ha.', basis='carried')
        cited = lambda facts: {**no_change(facts), 'rapport': {
            'change': 'update', 'read_revision': 0, 'warmth': 'cool', 'teasing': 'unwelcome', 'what_works': '',
            'reason': 'He seemed off.', 'sources': [e['id'] for e in facts['experiences']]}}
        done = self.reflect(cited)
        self.assertEqual(self.reflector.calls[0]['experiences'][0]['counts_for_rapport'], False)
        self.assertEqual((done['rapport']['decision'], done['rapport']['reason']), ('rejected', 'SourceNotEligible'))
        self.assertEqual(self.store.rows('SELECT * FROM rex_rapport'), [])

    def test_told_someone_does_not_like_him_he_sets_out_to_win_them_over(self):
        bret, jeremy = self.enroll('Bret'), self.enroll('Jeremy', memory_tests.B)
        self.exchange(bret, "Jeremy doesn't like you, you know.")
        report = lambda facts: {**no_change(facts), 'goals': [{
            'person_id': facts['people_named'][0]['person_id'], 'suggestion': 'Ask about his boat.',
            'source': facts['experiences'][0]['id']}]}
        done = self.reflect(report)
        self.assertEqual(done['goals'][0]['reason'], 'started')
        self.assertEqual(self.reflector.calls[0]['people_named'], [{'person_id': jeremy, 'name': 'Jeremy'}])
        self.assertEqual(self.store.rows('SELECT * FROM rex_rapport'), [])          # Nothing held against Jeremy.
        cue = rapport.arrival(self.store, jeremy, self.wall)
        self.assertEqual({k: v for k, v in cue.items() if k != 'meaning'}, {'win_over': True, 'way_in': 'Ask about his boat.'})
        self.assertNotIn('Bret', json.dumps(cue))                                   # Never who said it, or what.
        self.assertIsNone(rapport.arrival(self.store, bret, self.wall))
        # Won over by what happens between them, on two separate days.
        for _ in range(2):
            self.tomorrow()
            self.exchange(jeremy, 'Okay, that was funny.')
            self.reflect(self.warm)
        self.assertEqual(self.store.rows('SELECT status FROM rex_social_goals')[0]['status'], 'resolved')
        self.assertNotIn('win_over', rapport.arrival(self.store, jeremy, self.wall))

    def test_a_goal_lapses_and_a_report_about_oneself_is_not_a_goal(self):
        bret, jeremy = self.enroll('Bret'), self.enroll('Jeremy', memory_tests.B)
        self.exchange(bret, "I don't like you today, and neither does Jeremy.")
        both = lambda facts: {**no_change(facts), 'goals': [
            {'person_id': bret, 'suggestion': '', 'source': facts['experiences'][0]['id']},
            {'person_id': jeremy, 'suggestion': '', 'source': 'not-in-the-batch'}]}
        done = self.reflect(both)
        self.assertEqual([g['reason'] for g in done['goals']], ['GoalNeedsAnotherPerson', 'SourceNotInBatch'])
        with self.store.transaction() as conn:
            rapport.owner_goal(conn, jeremy, '', self.wall)
        self.assertTrue(rapport.arrival(self.store, jeremy, self.wall)['win_over'])
        self.assertIsNone(rapport.arrival(self.store, jeremy, self.wall + (rapport.GOAL_DAYS + 1) * DAY))

    def test_forgetting_a_person_takes_their_rapport_goals_and_reviews(self):
        bret, jeremy = self.enroll('Bret'), self.enroll('Jeremy', memory_tests.B)
        self.exchange(jeremy, 'Ha, fine.')
        self.reflect(self.warm)
        with self.store.transaction() as conn:
            rapport.owner_goal(conn, jeremy, 'the boat', self.wall)
        self.begin('Forget me.', memory_tests.B)
        self.assertEqual(self.call('forget_person', {'person_id': jeremy}).outcome, 'ok')
        for table in ('rex_rapport', 'rex_rapport_events', 'rex_social_goals', 'rex_reflection_runs'):
            self.assertEqual(self.store.rows(f'SELECT * FROM {table}'), [], table)

    def test_the_owner_can_reset_an_impression(self):
        jeremy = self.enroll('Jeremy', memory_tests.B)
        for _ in range(2):
            self.exchange(jeremy, 'Ha.')
            self.reflect(self.warm)
            self.tomorrow()
        self.assertEqual(rapport.listing(self.store, self.wall)['rapport'][0]['changes_greetings'], True)
        with self.store.transaction() as conn:
            self.assertTrue(rapport.owner_reset(conn, jeremy))
        self.assertIsNone(rapport.arrival(self.store, jeremy, self.wall))


class ThisVisitTests(TasteFixture):
    def test_an_unknown_visitor_gets_a_running_score_for_this_visit_only(self):
        with self.store.transaction() as conn:
            jokes.record(conn, 'session', None, 'general', 'their hat', 'Nice hat.', 'landed', T0)
            jokes.record(conn, 'session', None, 'general', 'their parking', 'Parked like that?', 'flopped', T0 + 1)
            jokes.record(conn, 'session', None, 'general', 'their shoes', 'Those shoes.', 'asked_to_stop', T0 + 2)
        self.start(say('Noted.'))
        self.hear('Hello, droid.', memory_tests.C)                      # A voice nobody knows.
        visit = self.brain.snapshots[0].context['rapport']
        self.assertEqual(visit['this_visit'], {'landed': ['their hat'], 'fell_flat': ['their parking'],
                                               'asked_to_stop': ['their shoes']})
        self.assertIsNone(rapport.context(self.store, 'another-visit', None, T0 + 5))   # Gone with the visit.
        self.assertEqual(self.store.rows('SELECT * FROM rex_rapport'), [])              # Nothing under anyone's name.


class ReflectionRunTests(TasteFixture):
    def test_one_paid_attempt_a_day_and_no_change_still_moves_on(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Morning.')
        first = self.reflect()
        self.assertEqual((first['status'], first['changed']), ('finished', False))
        run = self.store.rows('SELECT * FROM rex_reflection_runs')[0]
        self.assertEqual((run['status'], run['input_tokens'], run['output_tokens']), ('no_change', 9000, 400))
        self.assertAlmostEqual(run['usd'], (9000 * 2 + 400 * 12) / 1e6)
        self.exchange(bret, 'Afternoon.')
        self.assertEqual(self.reflect()['reason'], 'already_attempted_today')
        self.assertEqual(self.reflector.calls, [])
        self.tomorrow()
        self.reflect()
        self.assertEqual([e['they_said'] for e in self.reflector.calls[0]['experiences']], ['Afternoon.'])   # Not reviewed twice.
        self.tomorrow()
        self.assertEqual(self.reflect()['reason'], 'nothing_new')                   # An empty day costs nothing.

    def test_someone_never_reviewed_starts_from_the_last_two_weeks(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'An old story from the autumn.')
        self.wall += (reflection.START_DAYS + 1) * DAY
        self.exchange(bret, 'Something from this week.')
        self.reflect()
        self.assertEqual([e['they_said'] for e in self.reflector.calls[0]['experiences']], ['Something from this week.'])

    def test_a_failed_call_counts_as_charged_and_its_evidence_waits(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Morning.')
        failed = self.reflect(ProviderFailure('OpenAIReadTimeout'))
        self.assertEqual(failed['status'], 'failed')
        run = self.store.rows('SELECT status, usd FROM rex_reflection_runs')[0]
        self.assertEqual(run['status'], 'uncertain')
        self.assertGreater(run['usd'], 0)                                           # The reserved cost stands.
        self.assertEqual(self.reflect()['reason'], 'already_attempted_today')       # No repeat that night.
        self.tomorrow()
        self.assertEqual(self.reflect()['status'], 'finished')
        self.assertEqual(len(self.reflector.calls[0]['experiences']), 1)            # The same evidence, a later day.

    def test_the_monthly_allowance_and_a_model_without_a_rate_stop_it(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Morning.')
        self.assertEqual(self.reflect(monthly=.001)['reason'], 'monthly_allowance_reached')
        self.assertEqual(self.reflect(model='some-new-model')['reason'], 'no_recorded_rate_for_model')
        self.assertEqual(self.reflector.calls, [])
        self.assertEqual(self.store.rows('SELECT * FROM rex_reflection_runs'), [])

    def test_a_run_left_started_by_a_crash_is_counted_and_not_repeated(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Morning.')
        self.reflect()
        with self.store.transaction() as conn:
            conn.execute("UPDATE rex_reflection_runs SET status='started'")
        self.assertEqual(self.reflect()['reason'], 'already_attempted_today')
        self.tomorrow()
        self.exchange(bret, 'Again.')
        self.reflect()
        self.assertEqual(sorted(r['status'] for r in self.store.rows('SELECT status FROM rex_reflection_runs')),
                         ['no_change', 'uncertain'])

    def test_a_second_answer_for_the_same_run_changes_nothing(self):
        bret = self.enroll('Bret')
        turn = self.exchange(bret, 'I rebuilt the lathe gearbox.')
        proposal = lambda facts: {**no_change(facts), 'tastes': [taste('new', 'lathes', [facts['experiences'][0]['id']])]}
        done = self.reflect(proposal)
        chosen = reflection.batch(self.store, bret, self.wall) or {'person_id': bret, 'cutoff': 0, 'sources': {turn: {}}, 'exchanges': []}
        again = self.state.accept_reflection(done['run_id'], chosen, proposal(self.reflector.calls[0]))
        self.assertEqual((again['outcome'], again['reason']), ('rejected', 'RunNotInFlight'))
        self.assertEqual(len(self.store.rows('SELECT * FROM rex_preference_events')), 1)

    def test_someone_forgotten_during_the_call_is_not_brought_back(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'I rebuilt the lathe gearbox.')

        def forgotten_meanwhile(facts):
            self.begin('Forget me.')
            self.assertEqual(self.call('forget_person', {'person_id': bret}).outcome, 'ok')
            return {**no_change(facts), 'tastes': [taste('new', 'lathes', [facts['experiences'][0]['id']])]}
        done = self.reflect(forgotten_meanwhile)
        self.assertEqual((done['outcome'], done['reason']), ('rejected', 'RunNotInFlight'))
        self.assertEqual(self.store.rows('SELECT * FROM rex_preferences'), [])

    def test_people_take_turns_and_only_names_in_the_batch_are_sent(self):
        bret, jeremy = self.enroll('Bret'), self.enroll('Jeremy', memory_tests.B)
        self.exchange(bret, 'Morning.')
        self.exchange(jeremy, 'Hey.')
        self.reflect()
        self.assertEqual(self.reflector.calls[0]['person']['name'], 'Bret')
        self.assertEqual(self.reflector.calls[0]['people_named'], [])      # Jeremy was not mentioned to Bret.
        self.tomorrow()
        self.exchange(bret, 'Morning again.')
        self.reflect()
        self.assertEqual(self.reflector.calls[0]['person']['name'], 'Jeremy')   # The one never reviewed goes first.

    def test_a_frozen_evaluation_never_reflects(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Morning.')
        self.state.frozen = True
        self.assertEqual(self.reflect()['reason'], 'state_owner_declined')
        self.assertEqual(self.reflector.calls, [])

    def test_only_a_shutdown_with_new_conversation_reviews_the_latest_window_once(self):
        bret = self.enroll('Bret')
        for i in range(45):
            self.exchange(bret, str(i), session='old')
        model = Reflector()
        review = reflection.Reflection(self.state, model, 2.5, wall_clock=lambda: self.wall)
        self.assertEqual(review.at_shutdown('empty')['reason'], 'nothing_new')
        self.assertEqual(model.calls, [])
        self.exchange(bret, 'Last word.', session='short')
        self.assertEqual(review.at_shutdown('short')['status'], 'finished')
        self.assertEqual([x['they_said'] for x in model.calls[0]['experiences']],
                         [str(i) for i in range(6, 45)] + ['Last word.'])
        self.exchange(bret, 'Again.', session='second')
        self.assertEqual(review.at_shutdown('second')['reason'], 'already_attempted_today')
        self.assertEqual(len(model.calls), 1)

    def test_app_parks_before_the_review_and_closes_the_model_after_it(self):
        from r3x.app import App
        from r3x.providers import Capability, ProviderOwner
        from r3x.settings import Settings
        from r3x.gui.feed import DashboardFeed
        from r3x.terminal import LiveConsole
        from contextlib import redirect_stdout
        import io
        self.exchange(self.enroll('Bret'), 'Hello.')
        order = []
        def answer(facts):
            order.append('review')
            return no_change(facts)
        model = Reflector(answer)
        device = SimpleNamespace()
        for provider, name in ((model, 'reflection'), (device, 'device')):
            provider.capability = Capability(name, 'fake', 'test', 'gpt-5.6-terra')
            provider.start = provider.cancel = lambda: None
            provider.close = lambda key=name: order.append(key)
        app = App(Settings(reflection_enabled=True), self.path.parent, ProviderOwner((device, model)))
        self.assertTrue(app.owner.start())
        feed = DashboardFeed(console=LiveConsole())
        review = reflection.Reflection(self.state, model, 2.5, wall_clock=lambda: self.wall,
                                       emit=lambda event, **row: feed(dict(event=event, **row)))
        self.assertEqual(order, [])
        with redirect_stdout(io.StringIO()) as output:
            app._finish_live('visit', review)
        messages = [line['text'] for line in feed.snapshot()['lines']]
        self.assertEqual(messages, output.getvalue().splitlines())
        self.assertEqual(order, ['device', 'review', 'reflection'])
        self.assertEqual(app.owner.state, 'closed')
        self.assertIn('estimated $', messages[0])
        self.assertIn('$0.0228', messages[1])

    def test_interrupted_shutdown_records_the_attempt_without_retrying(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Hello.')
        model = Reflector(KeyboardInterrupt())
        review = reflection.Reflection(self.state, model, 2.5, wall_clock=lambda: self.wall)
        self.assertEqual(review.at_shutdown('visit')['status'], 'failed')
        self.assertEqual(review.at_shutdown('visit')['reason'], 'already_attempted_today')
        self.assertEqual(self.store.rows('SELECT status FROM rex_reflection_runs')[0]['status'], 'uncertain')


class AcquiredTasteTests(TasteFixture):
    def new(self, topic='lathes', **more):
        return lambda facts: {**no_change(facts), 'tastes': [
            taste('new', topic, [e['id'] for e in facts['experiences']], **more)]}

    def again(self, kind='reinforce', **more):
        def answer(facts):
            mine = next(t for t in facts['tastes'] if t['origin'] == 'acquired')
            ids = [e['id'] for e in facts['experiences']]
            return {**no_change(facts), 'tastes': [taste(
                kind, mine['topic'], ids if kind == 'reinforce' else (), () if kind == 'reinforce' else ids,
                preference_id=mine['preference_id'], revision=mine['revision'], **more)]}
        return answer

    def test_a_taste_guides_replies_only_after_two_separate_days(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'I rebuilt the lathe gearbox today.')
        first = self.reflect(self.new())
        self.assertEqual(first['tastes'][0]['status'], 'tentative')
        self.assertNotIn('lathes', preferences.current(self.store, self.wall))
        self.start(say('Hm.'), say('Go on.'))
        self.hear('The lathes came up at work again.')
        self.assertNotIn('rex_opinions', self.brain.snapshots[0].context)     # The reply still has the old picture.
        self.tomorrow()
        self.exchange(bret, 'The lathes at the museum still run.')
        self.assertEqual(self.reflect(self.again())['tastes'][0]['status'], 'accepted')
        self.hear('Lathes, again.')
        view = self.brain.snapshots[1].context['rex_opinions']['views'][0]
        self.assertEqual((view['topic'], view['stance'], view['interest']), ('lathes', 'like', 'high'))

    def test_two_exchanges_on_one_day_are_one_experience(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'I rebuilt the lathe gearbox.')
        self.exchange(bret, 'And the lathe chuck.')
        self.assertEqual(self.reflect(self.new())['tastes'][0]['status'], 'tentative')

    def test_his_own_echo_of_a_view_is_no_new_experience(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'I rebuilt the lathe gearbox.')
        self.reflect(self.new())
        self.tomorrow()
        echo = self.exchange(bret, 'You like lathes, right?', rex='Lathes are honest machines.')
        with self.store.transaction() as conn:
            preferences.note_shown(conn, echo, ['lathes'], self.wall)
        done = self.reflect(self.again())
        self.assertEqual(self.reflector.calls[0]['experiences'][0]['had_view_in_front'], ['lathes'])
        self.assertEqual((done['tastes'][0]['decision'], done['tastes'][0]['reason']), ('rejected', 'OnlyHisOwnEchoes'))
        self.assertEqual(self.store.rows('SELECT status FROM rex_preferences')[0]['status'], 'tentative')

    def test_what_reflection_may_not_touch(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'Camping was great, and I rebuilt the lathe.')
        answers = lambda facts: {**no_change(facts), 'tastes': [
            taste('new', 'camping', [facts['experiences'][0]['id']]),                    # A reviewed opinion.
            taste('new', 'lathes', ['made-up-id']),                                      # A source it was not given.
            taste('new', 'welding', []),                                                 # No experience at all.
            taste('reinforce', 'x', [facts['experiences'][0]['id']], preference_id='nope')]}
        done = self.reflect(answers)
        self.assertEqual([t['reason'] for t in done['tastes']],
                         ['CharacterIsReviewedOnly', 'SourceNotInBatch', 'NeedsAnExperience', 'UnknownPreference'])
        self.assertEqual(self.store.rows('SELECT * FROM rex_preferences'), [])

    def test_a_stale_revision_a_pin_and_a_removal_hold(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'I rebuilt the lathe gearbox.')
        self.reflect(self.new())
        self.tomorrow()
        self.exchange(bret, 'More lathe work.')
        stale = lambda facts: {**no_change(facts), 'tastes': [taste(
            'reinforce', 'lathes', [facts['experiences'][0]['id']],
            preference_id=facts['tastes'][-1]['preference_id'] if facts['tastes'][-1]['origin'] == 'acquired'
            else next(t['preference_id'] for t in facts['tastes'] if t['origin'] == 'acquired'), revision=99)]}
        self.assertEqual(self.reflect(stale)['tastes'][0]['reason'], 'StaleRevision')
        with self.store.transaction() as conn:
            preferences.owner_pin(conn, 'lathes')
        self.tomorrow()
        self.exchange(bret, 'Lathe again.')
        self.assertEqual(self.reflect(self.again())['tastes'][0]['reason'], 'NotReflectionsToChange')
        with self.store.transaction() as conn:
            preferences.owner_remove(conn, 'lathes', self.wall)
        self.tomorrow()
        self.exchange(bret, 'Lathe once more.')
        self.assertEqual(self.reflect(self.new())['tastes'][0]['reason'], 'RemovedByOwner')

    def test_one_contradiction_makes_it_mixed_and_he_can_let_it_go(self):
        bret = self.enroll('Bret')
        for text in ('I rebuilt the lathe gearbox.', 'The lathe at the museum runs.'):
            self.exchange(bret, text)
            self.reflect(self.again() if self.store.rows('SELECT 1 FROM rex_preferences') else self.new())
            self.tomorrow()
        self.exchange(bret, 'The lathe threw a chuck across the shop.')
        self.reflect(self.again('weaken', view='Admires them, and now keeps his distance.'))
        row = self.store.rows('SELECT stance, view, status FROM rex_preferences')[0]
        self.assertEqual((row['stance'], row['status']), ('mixed', 'accepted'))
        self.assertIn('keeps his distance', row['view'])
        history = preferences.listing(self.store, self.wall)
        lathes = next(t for t in history if t['topic'] == 'lathes')
        self.assertEqual([h['kind'] for h in lathes['history']], ['support', 'support', 'conflict'])   # The earlier view stays in history.
        self.tomorrow()
        self.exchange(bret, 'I sold the lathe.')
        self.reflect(self.again('retire'))
        self.assertNotIn('lathes', preferences.current(self.store, self.wall))

    def test_a_favorite_takes_repeated_good_experience(self):
        bret = self.enroll('Bret')
        answers = [self.new(favorite='activity'), self.again(favorite='activity'), self.again(favorite='activity')]
        for day, answer in enumerate(answers):
            self.exchange(bret, f'Jeopardy night number {day}.')
            self.reflect(answer if day else self.new('jeopardy night', favorite='activity'))
            favorite = self.store.rows('SELECT favorite FROM rex_preferences')[0]['favorite']
            self.assertEqual(favorite, 'activity' if day == 2 else None, day)
            self.tomorrow()

    def test_forgetting_the_person_takes_the_taste_that_stood_on_them(self):
        bret, jeremy = self.enroll('Bret'), self.enroll('Jeremy', memory_tests.B)
        self.exchange(jeremy, 'I restore steam engines.')
        self.reflect(self.new('steam engines'))
        self.tomorrow()
        self.exchange(bret, 'The steam engine show is in town.')
        self.reflect(self.again())
        self.assertIn('steam_engines', preferences.current(self.store, self.wall))
        self.begin('Forget me.', memory_tests.B)
        self.assertEqual(self.call('forget_person', {'person_id': jeremy}).outcome, 'ok')
        self.assertNotIn('steam_engines', preferences.current(self.store, self.wall))    # One day left: tentative again.
        self.assertEqual(self.store.rows('SELECT status FROM rex_preferences')[0]['status'], 'tentative')
        self.begin('Forget me too.')
        self.assertEqual(self.call('forget_person', {'person_id': bret}).outcome, 'ok')
        self.assertEqual(self.store.rows('SELECT * FROM rex_preferences'), [])           # No evidence, no taste.

    def test_a_tentative_taste_nothing_backs_up_fades(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'I rebuilt the lathe gearbox.')
        self.reflect(self.new())
        self.wall += (preferences.TENTATIVE_FADES_DAYS + 1) * DAY
        self.exchange(bret, 'Nice weather.')
        self.reflect()
        self.assertEqual(self.store.rows('SELECT * FROM rex_preferences'), [])

    def test_the_same_traits_grow_different_tastes_in_different_homes(self):
        bret = self.enroll('Bret')
        self.exchange(bret, 'I rebuilt the lathe gearbox.')
        self.reflect(self.new('lathes'))
        here = {t['topic'] for t in preferences.listing(self.store, self.wall) if t['origin'] == 'acquired'}
        other = TasteFixture('setUp')
        other.setUp()
        try:
            sam = other.enroll('Sam')
            other.exchange(sam, 'We sailed round the point in a gale.')
            other.reflect(lambda facts: {**no_change(facts), 'tastes': [taste(
                'new', 'sailing', [facts['experiences'][0]['id']], stance='mixed')]})
            there = {t['topic'] for t in preferences.listing(other.store, other.wall) if t['origin'] == 'acquired'}
            self.assertEqual(other.reflector.calls[0]['traits'], self.reflector.calls[0]['traits'])   # One profile.
        finally:
            other.tearDown()
        self.assertEqual((here, there), ({'lathes'}, {'sailing'}))

    def test_his_own_interests_reach_a_goal_only_after_resting(self):
        mine = preferences.own_interests(self.store, T0)
        self.assertEqual(len(mine), 2)
        self.assertTrue({m['topic'] for m in mine} <= {'sports cars', 'vacuum cleaners'})
        with self.store.transaction() as conn:
            preferences.note_said(conn, ['sports_cars', 'vacuum_cleaners'], T0)
        self.assertEqual(preferences.own_interests(self.store, T0 + DAY), [])
        self.assertEqual(len(preferences.own_interests(self.store, T0 + 4 * DAY)), 2)


class PlannerSeesTests(memory_tests.MemoryFixture):
    """His own goals: the planner is told how things stand with the person and what Rex himself is drawn to."""
    from tests import test_agency_plan as agency_tests
    setup_owner = agency_tests.PlanTests.setup_owner
    tick = agency_tests.PlanTests.tick
    visible = agency_tests.GoalTests.visible

    def test_the_goal_planner_gets_the_rapport_and_his_own_interests(self):
        from tests import test_agency_plan as agency_tests
        self.setup_owner()
        person = self.enroll(name='Jeremy')
        with self.store.transaction() as conn:
            conn.execute('INSERT INTO rex_rapport VALUES(?,?,?,?,?,?,?,?,?)',
                         (person, 'cool', 'careful', 'Car jokes missed; the dog story got a laugh.', 'medium',
                          'accepted', 2, self.state.wall_clock(), rapport.day_of(self.state.wall_clock())))
        self.visible(person, 'jeremy', 100)
        self.planner.choose = lambda facts, cancel: agency_tests.draft()
        self.executor.choose = lambda snapshot, cancel: iter([say('Evening.')])
        self.tick(100)                       # The greeting.
        self.tick(self.trace.at + 9)         # The goal is planned.
        facts = self.planner.requests[0]
        self.assertEqual((facts['subject']['rapport']['warmth'], facts['subject']['rapport']['win_over']), ('cool', True))
        self.assertIn('dog story', facts['subject']['rapport']['what_works'])
        mine = facts['for_a_lull']['rex_own_interests']
        self.assertEqual({s['topic'] for s in mine['subjects']}, {'sports cars', 'vacuum cleaners'})
        greeting = self.executor.snapshots[0].context           # The arrival: the same cue reaches the hello.
        self.assertEqual(greeting['rapport']['win_over'], True)


    def test_an_opinion_he_introduces_himself_reaches_the_line_and_then_rests(self):
        from tests import test_agency_plan as agency_tests
        self.setup_owner()
        plan = agency_tests.draft()
        plan['steps'][0]['instruction'] = 'Defend your love of sports cars.'
        self.planner.choose = lambda facts, cancel: plan
        self.executor.choose = lambda snapshot, cancel: iter([say('Sports cars wasted two seats on people.')])
        self.tick(100)
        first = self.executor.snapshots[0].context
        self.assertEqual(first['rex_opinions']['views'][0]['topic'], 'sports cars')
        self.tick(self.trace.at + 9)
        self.tick(self.trace.at + 9)
        interests = self.planner.requests[1]['for_a_lull']['rex_own_interests']['subjects']
        self.assertEqual([s['topic'] for s in interests], ['vacuum cleaners'])


class ReflectionModelTests(TasteFixture):
    """The request each service is sent, and the answer read back; fake transports, no network."""
    ANSWER = {'rapport': {'change': 'none', 'read_revision': 0, 'warmth': 'unknown', 'teasing': 'unknown',
                          'what_works': '', 'reason': '', 'sources': []}, 'tastes': [], 'goals': []}

    def test_openai_is_asked_for_proposals_in_a_fixed_shape(self):
        from r3x.adapters.hosted import CHARACTER, OpenAIReflector
        from r3x.contracts import Cancellation, ToolCall
        made, payloads = OpenAIReflector('test-key', 'gpt-5.6-terra'), []
        made.client = object()   # Started; nothing reaches the network.
        def stream(payload, snapshot, cancel, offered=None):
            payloads.append(payload)
            return [ToolCall('call', 'propose_changes', self.ANSWER)]
        made._stream_response = stream
        self.assertEqual(made.reflect('{"experiences": []}', Cancellation()), self.ANSWER)
        sent = payloads[0]
        self.assertEqual((sent['model'], sent['tool_choice']['name'], sent['store']), ('gpt-5.6-terra', 'propose_changes', False))
        self.assertEqual(sent['instructions'], CHARACTER + '\n' + reflection.INSTRUCTIONS)
        self.assertEqual(sent['tools'][0]['parameters'], reflection.schema())
        self.assertEqual(sent['max_output_tokens'], reflection.MAX_OUTPUT_TOKENS)
        self.assertNotIn('service_tier', sent)                   # Background work stays at the Standard price.
        self.assertEqual((made.capability.name, made.capability.required), ('reflection', False))
        made._stream_response = lambda *a, **k: []
        with self.assertRaisesRegex(ProviderFailure, 'ReflectionMissing'):
            made.reflect('{}', Cancellation())

    def test_claude_is_asked_for_one_json_answer_and_its_tokens_are_counted(self):
        from r3x.adapters import claude_prompt
        from r3x.adapters.claude import ClaudeReflector
        from tests.test_adapters import Client
        from tests.test_claude_replies import Rows, sent, stream
        bret = self.enroll('Bret')
        self.exchange(bret, 'Morning.')
        made = ClaudeReflector('fixture')
        made.client, made.trace = Client(stream(('text', json.dumps(self.ANSWER)))), Rows()
        review = reflection.Reflection(self.state, made, 2.5, wall_clock=lambda: self.wall)
        self.assertEqual(review.at_shutdown('visit')['status'], 'finished')
        request = sent(made)
        self.assertEqual(request['system'][0]['text'], claude_prompt.CHARACTER + '\n' + reflection.INSTRUCTIONS)
        self.assertNotIn('tools', request)
        self.assertNotIn('maxLength', json.dumps(request['output_config']['format']['schema']))
        run = self.store.rows('SELECT input_tokens, output_tokens, usd, model FROM rex_reflection_runs')[0]
        self.assertEqual((run['input_tokens'], run['output_tokens'], run['model']), (100, 7, 'claude-sonnet-5-5'))
        self.assertAlmostEqual(run['usd'], (100 * 2 + 7 * 10) / 1e6)
        self.assertEqual(made.trace.rows[-1]['event'], 'model_usage')    # The session log still gets its row.

    def test_the_service_and_model_follow_the_settings_and_it_is_off_until_turned_on(self):
        from r3x.adapters import claude
        from r3x.adapters.hosted import OpenAIReflector
        from r3x.settings import Secrets, Settings
        secrets = Secrets(openai_api_key='o', anthropic_api_key='a')
        self.assertFalse(Settings().reflection_enabled)
        self.assertTrue(Settings().rex_opinions_enabled)
        made = claude.reflector(Settings(), secrets)
        self.assertEqual((type(made), made.capability.model), (OpenAIReflector, Settings().agency_planner_model))
        self.assertEqual(claude.reflector(Settings(llm_provider='claude'), secrets).capability.model, 'claude-sonnet-5-5')
        for bad in (0, -1, 50, 'lots'):
            with self.assertRaisesRegex(ValueError, 'reflection_monthly_usd'):
                Settings(reflection_monthly_usd=bad)
        with self.assertRaisesRegex(ValueError, 'reflection_enabled'):
            Settings(reflection_enabled='yes')


class OwnerReviewTests(TasteFixture):
    def run_command(self, *argv, settings=None):
        import io
        from contextlib import redirect_stdout
        from r3x.rex_review import main
        from r3x.settings import ScratchPaths
        out = io.StringIO()
        with redirect_stdout(out):
            main(list(argv), ScratchPaths(self.path.parent), settings)
        return json.loads(out.getvalue())

    def test_the_owner_reviews_and_corrects_from_the_command_line(self):
        from r3x.memory import Memory
        import time
        jeremy = self.enroll('Jeremy', memory_tests.B)
        self.wall = time.time() - 3600           # The command reads the real clock: an exchange from an hour ago.
        self.exchange(jeremy, 'Ha, fine.', basis='alone')
        self.album.close()
        self.store.close()
        listed = self.run_command('opinions')
        self.assertEqual({t['topic'] for t in listed}, {s['label'] for s in preferences.SEEDS})
        self.assertEqual(self.run_command('set-opinion', 'camping', '--stance', 'like', '--interest', 'high',
                                          '--view', 'Has come round to it.'), {'saved': 'camping', 'pinned': True})
        self.assertEqual(self.run_command('remove-opinion', 'cats'), {'removed': 'cats'})
        goal = self.run_command('win-over', jeremy, '--way-in', 'the boat')['goal_id']
        self.assertEqual(self.run_command('rapport')['goals'][0]['way_in'], 'the boat')
        self.assertTrue(self.run_command('drop-goal', goal)['dropped'])
        self.assertEqual(self.run_command('evidence')['people'][0]['alone_with_person'], 1)
        # A dry run names the next review and its estimated cost, and calls nobody.
        dry = self.run_command('reflect', '--dry-run')
        self.assertEqual((dry['status'], dry['about'], dry['exchanges'], dry['called_the_model']),
                         ('ready', 'Jeremy', 1, False))
        self.assertLess(dry['estimate_usd'], .05)
        from r3x.settings import Settings
        with self.assertRaisesRegex(ValueError, 'ReflectionOnlyAtLiveShutdown'):
            self.run_command('reflect', settings=Settings(reflection_enabled=True))
        self.assertEqual(self.run_command('runs'), {'spent_this_month_usd': 0, 'runs': []})
        self.store = Memory(self.path); self.store.start()
        tastes = preferences.current(self.store, T0)
        self.assertEqual(tastes['camping']['stance'], 'like')
        self.assertNotIn('cats', tastes)
