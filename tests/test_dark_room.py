"""A dark room he could light (owner, December 4): "Rex has control of the lights for certain rooms that have
IoT controls. Could he notice that a room is dark and offer to turn the light on in that room?" An offer only;
quiet when a TV is on; once a room an evening. The production room evidence owner with synthetic views and a
scripted darkness reading, the production House against a fake Homebridge, fake clocks; no I/O."""
import time
import unittest
from types import SimpleNamespace

from r3x.dark_room import DarkRoomOffer, OFFER_REST_S, RECHECK_S
from r3x.places import DARK_HOLD_S
from tests import test_agency_plan as plans
from tests import test_memory_core as memory_tests
from tests.test_house_devices import FakeHomebridge, characteristic, eventually, service, started
from tests.test_places import FromAnyDirectionTests, PlaceFixture

DARK, LAMPS, DAYLIGHT = (16., .81), (41., .49), (150., .1)    # (median grey, share darker than 40) from his photos.


class DarkSenseTests(PlaceFixture):
    name_here = FromAnyDirectionTests.name_here

    def setUp(self):
        super().setUp()
        self.building()

    def lit(self, reading):
        self.encoder.darkness = lambda frame: reading

    def test_the_room_he_was_told_he_is_in_dark_for_a_while_is_a_dark_room(self):
        self.lit(DAYLIGHT)
        self.look(5)
        kitchen = self.name_here('kitchen')
        self.assertIsNone(self.places.dark_room())
        self.lit(DARK)
        self.look(4)
        self.assertIsNone(self.places.dark_room())                # A few seconds is a shadow passing.
        self.look(int(DARK_HOLD_S / 1.5) + 1)
        self.assertEqual(self.places.dark_room(), {'room_id': kitchen, 'room': 'kitchen'})
        self.lit(LAMPS)                                           # An evening room with its lamps on is not dark.
        self.look(1)
        self.assertIsNone(self.places.dark_room())

    def test_rolling_a_room_only_guessed_at_and_something_dark_up_close_are_not_dark_rooms(self):
        self.lit(DARK)
        self.look(20)
        self.assertIsNone(self.places.dark_room())                # Nobody has said which room this is.
        kitchen = self.name_here('kitchen')
        self.look(2)
        self.assertEqual(self.places.dark_room()['room_id'], kitchen)
        self.moving[0] = True
        self.look(1)
        self.moving[0] = False
        self.assertIsNone(self.places.dark_room())                # He rolled: the count starts again.
        self.look(20)
        self.assertIsNotNone(self.places.dark_room())
        self.places.depth = lambda: {'front_m': .3}               # Nose against a dark sofa back.
        self.look(1)
        self.assertIsNone(self.places.dark_room())

    def test_a_dark_room_seen_long_ago_no_longer_counts(self):
        self.lit(DARK)
        self.look(5)
        self.name_here('kitchen')
        self.look(20)
        self.clock.now += 60                                      # The camera has shown him nothing since.
        self.assertIsNone(self.places.dark_room())


def television(name, on):
    return service(name.lower().replace(' ', '-'), 'Television', name, [characteristic('Active', int(on), 'uint8')], 20 + len(name))


class HouseLightsTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeHomebridge()

    def test_the_lights_named_for_the_room_when_they_read_off_and_nothing_is_written(self):
        house = started(self.fake)
        self.assertEqual(house.lights_off_in('kitchen'), {'lights': [], 'why': 'light_on'})
        self.fake.services['kitchen']['values']['On'] = False     # Switched off at the wall since the list was read.
        self.assertEqual(house.lights_off_in('Kitchen'), {'lights': ['Kitchen Light']})
        self.assertEqual(house.lights_off_in('bedroom'), {'lights': [], 'why': 'no_light'})
        self.assertEqual(self.fake.writes, [])

    def test_a_tv_on_in_the_room_or_in_no_room_he_knows_means_dark_on_purpose(self):
        self.fake.services['kitchen']['values']['On'] = False
        for name, on, why in (('Living Room TV', True, None), ('Kitchen TV', True, 'tv_on'), ('LG TV', True, 'tv_on'),
                              ('LG TV', False, None)):
            fake = FakeHomebridge()
            fake.services['kitchen']['values']['On'] = False
            tv = television(name, on)
            fake.services[tv['uniqueId']] = tv
            answer = started(fake).lights_off_in('kitchen', ['kitchen', 'living room'])
            self.assertEqual(answer.get('why'), why, name)

    def test_a_house_that_does_not_answer_offers_nothing(self):
        house = started(self.fake)
        self.fake.down = True
        self.assertEqual(house.lights_off_in('kitchen'), {'lights': [], 'why': 'unreachable'})


class OfferTests(memory_tests.MemoryFixture):
    def setUp(self):
        super().setUp()
        self.now, self.wall = [100.], [1.7e9]
        self.dark = {'room_id': 'k', 'room': 'kitchen'}
        self.answers, self.asked = [{'lights': ['Kitchen Light']}], []
        def lights_off_in(room, rooms):
            self.asked.append(room)
            return self.answers.pop(0)
        self.places = SimpleNamespace(dark_room=lambda: self.dark, room_names=lambda: ['kitchen'])
        self.house = SimpleNamespace(lights_off_in=lights_off_in)
        self.offer = self.new()

    def new(self):
        return DarkRoomOffer(self.places, self.house, self.store, lambda: self.now[0], lambda: self.wall[0])

    def due(self, offer=None):
        offer = offer or self.offer
        first = offer.poll()                                      # Never waits: the house is read on its own thread.
        if first is None and eventually(lambda: offer.found is not None, .5):
            return offer.poll()
        return first

    def test_one_offer_a_room_an_evening_even_after_a_restart(self):
        self.assertEqual(self.due(), {'room_id': 'k', 'room': 'kitchen', 'lights': ['Kitchen Light']})
        self.offer.made('k')
        self.answers = [{'lights': ['Kitchen Light']}] * 3
        self.assertIsNone(self.due())                             # Yes or no, it is not asked again...
        self.assertIsNone(self.due(self.new()))                   # ...nor by the next run that evening.
        self.assertEqual(self.asked, ['kitchen'])
        self.wall[0] += OFFER_REST_S + 1
        self.assertIsNotNone(self.due())                          # Tomorrow is another evening.

    def test_a_light_already_on_a_tv_or_no_answer_is_asked_again_later_not_at_once(self):
        self.answers = [{'lights': [], 'why': 'tv_on'}, {'lights': ['Kitchen Light']}]
        self.assertIsNone(self.due())
        self.assertIsNone(self.due())
        self.assertEqual(len(self.asked), 1)
        self.now[0] += RECHECK_S + 1
        self.assertIsNotNone(self.due())

    def test_a_room_that_is_not_dark_asks_the_house_nothing(self):
        self.dark = None
        self.assertIsNone(self.due())
        self.assertEqual(self.asked, [])


class OfferBeatTests(memory_tests.MemoryFixture):
    setup_owner, tick = plans.PlanTests.setup_owner, plans.PlanTests.tick

    def room(self, dark=True):
        state = {'dark': dark}
        self.state.places = SimpleNamespace(
            view_context=lambda: None, woke_context=lambda: None, context=lambda: None,
            change_to_mention=lambda: None, change_said=lambda text: None,
            dark_room=lambda: {'room_id': 'k', 'room': 'kitchen'} if state['dark'] else None)
        made = []
        self.runtime.dark_room = SimpleNamespace(
            poll=lambda: None if made else {'room_id': 'k', 'room': 'kitchen', 'lights': ['Kitchen Light']},
            made=made.append)
        return state, made

    def test_the_offer_is_his_next_beat_and_switches_nothing(self):
        from r3x.session import DARK_ROOM_BEAT, dark_room_beat
        self.setup_owner()
        self.tick(100)
        goal = self.state.agency.record['id']
        state, made = self.room()
        self.tick(self.trace.at + 9)
        record = self.state.agency.record
        step = record['steps'][record['cursor'] - 1]
        self.assertEqual(step['instruction'], DARK_ROOM_BEAT.format(room='kitchen', lights='Kitchen Light', reads='reads', it='it'))
        self.assertEqual((step['dark_room'], made), ('k', ['k']))
        self.assertEqual(record['outcomes'][-1]['status'], 'completed')
        self.assertEqual(record['id'], goal)
        self.assertIn('read off', dark_room_beat({'room': 'workshop', 'lights': ['workshop lights', 'bench lamp']}))

    def test_lit_before_he_gets_to_it_the_offer_is_let_go(self):
        from r3x.session import dark_room_beat
        self.setup_owner()
        self.tick(100)
        state, made = self.room(dark=False)
        made.append('k')
        self.assertTrue(self.state.agency.insert_beat(dark_room_beat({'room': 'kitchen', 'lights': ['Kitchen Light']}),
                                                      self.trace.at, dark_room='k'))
        self.tick(self.trace.at + 9)
        self.assertIn('room_lit', [o.get('revision_reason') for o in self.state.agency.record['outcomes']])
