"""The throttle hand (owner, November 19): wrist twist on channel 14, pincher on 15.

Synthetic pulse transport only; the hand is not assembled and its channels are not yet set up
on the Maestro, so nothing here says how it looks or whether its range is right.
"""
import random
import unittest

from r3x.contracts import Cancellation
from r3x.servo_poses import (HAND_IDLE_REACH, HAND_PARK, HAND_TALK_REACH, HELD_PARTS, IdlePhrase, LIMITS,
                             SENTRY_STANCE, THROTTLE, THROTTLE_HAND, TIPS_PARK, ARM_HOLD, TIPS_IDLE_REACH, TIPS_TALK_REACH, UNPOWERED_REST, hand_span, idle_lanes, _lane_seconds,
                             joint_percents, joint_targets, JOINTS, lifecycle_lanes, talking_lanes)
from tests.test_servos import Clock, PulsePort, ServoOwner, ServoRequest


def awake():
    """Where a woken Rex stands, from the simulated board's rest after a startup."""
    port, clock = PulsePort(), Clock()
    owner = ServoOwner(lambda: port, medium='simulation', clock=clock, wait=clock.wait)
    owner.start()
    owner.execute(ServoRequest('wake', owner.version, 'startup', clock() + 120.), Cancellation())
    pose = dict(port.pose)
    owner.close()
    return pose


def hand_targets(lanes):
    return [dict(beat.targets) for lane in lanes for beat in lane if set(dict(beat.targets)) & set(THROTTLE_HAND)]


class HandRangeTests(unittest.TestCase):
    def test_conservative_range_and_middle_park(self):
        self.assertEqual({ch: LIMITS[ch] for ch in THROTTLE_HAND}, {14: (2240, 7424), 15: (6000, 7900)})   # 560-1856, 1500-1975 us.
        self.assertEqual(dict(HAND_PARK), {14: 5804, 15: 6824})   # Wrist level at 1451 us; fingers' mid 1706 us.
        self.assertEqual({ch: dict(UNPOWERED_REST)[ch] for ch in THROTTLE_HAND}, dict(HAND_PARK))
        self.assertEqual({ch: SENTRY_STANCE[ch] for ch in THROTTLE_HAND}, dict(HAND_PARK))
        self.assertIn(('throttle_hand', {14, 15}), HELD_PARTS)

    def test_the_joint_tool_reaches_both_ends(self):
        positions = {name: None for name in JOINTS}
        targets = joint_targets({**positions, 'throttle_wrist': 0, 'throttle_fingers': 100})
        self.assertEqual(targets, {14: 2240, 15: 7900})
        self.assertEqual({k: v for k, v in joint_percents(dict(HAND_PARK)).items()},
                         {'throttle_wrist': 69, 'throttle_fingers': 43})   # Level wrist 1451 us; fingers 1706 us (of 1500-1975).

    def test_the_servo_menu_mirrors_the_limits(self):
        from tests.test_servo_wiring import servo_menu
        menu = servo_menu()
        table = {cfg['ch']: cfg for cfg in menu._SERVO_DEFAULTS.values()}
        self.assertEqual((table[8]['min'], table[8]['max']), (4280, 5994))
        self.assertEqual(sorted(table), sorted(LIMITS))
        for ch in THROTTLE_HAND:
            self.assertEqual((table[ch]['min'], table[ch]['max'], table[ch]['neutral']), (*LIMITS[ch], dict(HAND_PARK)[ch]))
        for ch, value in TIPS_PARK:
            self.assertEqual((table[ch]['min'], table[ch]['max'], table[ch]['neutral']), (*LIMITS[ch], value))
        self.assertEqual(set(menu._HAND_DIRECTIONS),
                         {'throttle_wrist', 'throttle_fingers', 'poker_wrist', 'hero_fingers'})


class HandMotionTests(unittest.TestCase):
    def setUp(self):
        self.current = awake()

    def within(self, targets, reach):
        for pose in targets:
            for ch, value in pose.items():
                low, high = hand_span(ch, reach)
                self.assertTrue(low <= value <= high, (ch, value, low, high))

    def test_theatrical_talking_moves_more_than_idle_and_ends_where_it_began(self):
        talk_spread, idle_spread = [], []
        for seed in range(40):
            rng = random.Random(seed)
            lanes = talking_lanes(self.current, rng=rng, flair=True)
            for ch in THROTTLE_HAND:   # The wrist and the fingers each in a lane of their own.
                hand = [lane for lane in lanes if set(dict(lane[0].targets)) == {ch}]
                self.assertEqual(len(hand), 1)
                targets = [dict(beat.targets) for beat in hand[0]]
                self.within(targets[:-1], HAND_TALK_REACH)
                self.assertEqual(targets[-1], {ch: self.current[ch]})   # Repeats smoothly.
                talk_spread += [abs(t[ch] - dict(HAND_PARK)[ch]) for t in targets[:-1]]
            phrase = IdlePhrase((('throttle', 0.),))
            idle = hand_targets(idle_lanes(self.current, random.Random(seed), phrase=phrase))
            self.assertTrue({14, 15} <= {ch for pose in idle for ch in pose})
            self.within(idle, HAND_IDLE_REACH)
            idle_spread += [abs(value - dict(HAND_PARK)[ch]) for t in idle for ch, value in t.items()]
        self.assertGreater(max(talk_spread), max(idle_spread))
        self.assertGreater(sum(talk_spread) / len(talk_spread), sum(idle_spread) / len(idle_spread))

    def test_fingers_gesture_through_the_arm_move_and_use_their_range_talking(self):
        # Owner, November 24: more expressive fingers. Idle, they keep working while their arm moves
        # instead of one glide; talking, they curl and flick across most of their range.
        low, high = LIMITS[15]
        reached, idle_moves, flicks = set(), [], 0
        for seed in range(40):
            lanes = talking_lanes(self.current, rng=random.Random(seed), flair=True)
            fingers = next(lane for lane in lanes if set(dict(lane[0].targets)) == {15})
            values = [dict(beat.targets)[15] for beat in fingers]
            reached |= set(values)
            self.assertGreaterEqual(len(fingers), 6)
            flicks += sum(beat.seconds < .45 for beat in fingers)
            idle = idle_lanes(self.current, random.Random(seed), phrase=IdlePhrase((('hero', 0.),), swing=True))
            arm = next(lane for lane in idle if 4 in dict(lane[0].targets))
            tips = next(lane for lane in idle if set(dict(lane[0].targets)) == {17})
            idle_moves.append(len(tips))
            self.assertLess(_lane_seconds(tips, self.current), _lane_seconds(arm, self.current) + 1.5)
        self.assertGreater(max(reached) - min(reached), .75 * (high - low))
        self.assertGreater(flicks, 40)
        self.assertGreater(sum(idle_moves) / len(idle_moves), 3)   # The hero swing lasts several seconds.

    def test_ordinary_speech_staggers_both_arms_and_hands_without_looping(self):
        leaders, starts = set(), []
        for seed in range(80):
            lanes = talking_lanes(self.current, rng=random.Random(seed))
            by_channel = {ch: lane for lane in lanes for ch, _ in lane[0].targets}
            hero, throttle = by_channel[4][0].wait, by_channel[8][0].wait
            leaders.add(hero < throttle)
            starts.append(min(hero, throttle))
            self.assertGreater(abs(hero - throttle), 1.3)
            self.assertLess(max(hero, throttle), 3.9)
            for ch in (4, 5, *THROTTLE, *THROTTLE_HAND, 17):
                out, back = by_channel[ch]
                self.assertEqual(out.wait, hero if ch in (4, 5, 17) else throttle)
                self.assertLessEqual(abs(dict(out.targets)[ch] - self.current[ch]), 1050)
                self.assertEqual(dict(back.targets)[ch], self.current[ch])
        self.assertEqual(leaders, {True, False})
        self.assertGreater(sum(t < .5 for t in starts), len(starts) / 2)
        self.assertGreater(max(starts), 1.)

    def test_free_arm_leads_when_the_other_is_held(self):
        for held, free in (((4, 5, 17), 8), ((*THROTTLE, *THROTTLE_HAND), 4)):
            lanes = talking_lanes(self.current, held=held, rng=random.Random(5))
            by_channel = {ch: lane for lane in lanes for ch, _ in lane[0].targets}
            self.assertFalse(set(held).intersection(by_channel))
            self.assertLess(by_channel[free][0].wait, 1.6)

    def test_held_hand_stays_still(self):
        lanes = talking_lanes(self.current, held=frozenset(THROTTLE_HAND), rng=random.Random(1))
        self.assertEqual(hand_targets(lanes), [])
        idle = idle_lanes(self.current, random.Random(1), held=frozenset(THROTTLE_HAND),
                          phrase=IdlePhrase((('throttle', 0.),)))
        self.assertEqual(hand_targets(idle), [])

    def test_resting_arm_relaxes_the_hand_to_the_middle(self):
        moved = {**self.current, 14: 6400, 15: 6300}
        lanes = idle_lanes(moved, random.Random(3), phrase=IdlePhrase((('throttle', 0.),), throttle_rest=True))
        self.assertEqual(hand_targets(lanes), [dict(HAND_PARK)])

    def test_park_brings_the_hand_back_and_a_kept_arm_leaves_it(self):
        moved = {**self.current, 14: 7000, 15: 7600}
        self.assertIn(dict(HAND_PARK), hand_targets(lifecycle_lanes('shutdown', moved)))
        self.assertEqual(hand_targets(lifecycle_lanes('park', self.current)), [])   # Already at its park.
        self.assertEqual(hand_targets(lifecycle_lanes('startup', moved, keep=frozenset({'throttle'}))), [])
        self.assertIn(dict(HAND_PARK), hand_targets(lifecycle_lanes('startup', moved)))


class HandDriveTests(unittest.TestCase):
    def setUp(self):
        self.port, self.clock = PulsePort(), Clock()
        self.owner = ServoOwner(lambda: self.port, medium='simulation', clock=self.clock, wait=self.clock.wait)
        self.addCleanup(self.owner.close)
        self.owner.start()
        self.assertEqual(self.execute('startup').status, 'pulses_reached')

    def execute(self, kind, **kwargs):
        return self.owner.execute(ServoRequest(kind, self.owner.version, kind, self.clock() + 120., **kwargs),
                                  Cancellation())

    def test_drive_centres_the_hand_and_leaves_it_free(self):
        # Owner, November 20: the twist and fingers move freely with the arm folded.
        self.assertEqual(self.execute('pose', pose={14: 3000, 15: 7200}, hold_pose=False).status, 'pulses_reached')
        self.assertEqual(self.execute('base_park').status, 'pulses_reached')
        self.assertEqual({ch: self.port.pose[ch] for ch in THROTTLE_HAND}, dict(HAND_PARK))
        self.assertTrue(set(THROTTLE) <= self.owner.held_channels)
        self.assertFalse(set(THROTTLE_HAND) & self.owner.held_channels)
        self.owner.begin_arm_return()
        self.assertFalse(set(THROTTLE_HAND) & self.owner.held_channels)   # Free while its arm walks back.
        self.assertEqual(self.owner.return_arm().status, 'pulses_reached')

    def test_a_kept_throttle_arm_leaves_its_hand_free_to_idle(self):
        self.assertEqual(self.execute('base_park').status, 'pulses_reached')
        self.owner.begin_arm_return()
        self.owner.return_arm(keep={'throttle'})
        self.assertTrue(set(THROTTLE) <= self.owner.held_channels)
        self.assertFalse(set(THROTTLE_HAND) & self.owner.held_channels)
        import random
        from r3x.servo_poses import IdlePhrase, idle_lanes
        current = dict(self.port.pose)
        lanes = idle_lanes(current, random.Random(3), frozenset(self.owner.held_channels),
                           IdlePhrase((('throttle', 0.),)))
        moved = {ch for lane in lanes for beat in lane for ch, _ in beat.targets}
        self.assertTrue(moved and moved <= set(THROTTLE_HAND), moved)   # The arm stays; the hand moves.

    def test_hold_arms_holds_the_hand(self):
        self.assertEqual(self.execute('pose', pose='hold_arms').status, 'pulses_reached')
        self.assertTrue(set(THROTTLE_HAND) <= self.owner.held_channels)


if __name__ == '__main__':
    unittest.main()


class OtherHandsTests(unittest.TestCase):
    """The poker hand's twist (16, 496-2496 us) and the hero fingers (17, 1242-1748 us), owner, November 22."""

    def test_hero_hand_wrist_range_and_rest(self):
        self.assertEqual(LIMITS[5], (3072, 8400))   # 768-2100 us.
        self.assertEqual(dict(UNPOWERED_REST)[5], 5744)   # Its mid, 1436 us.
        positions = {name: None for name in JOINTS}
        self.assertEqual(joint_targets({**positions, 'hero_wrist': 100}), {5: 8400})
        self.assertIn(('hero_wrist', {5}), HELD_PARTS)

    def test_range_rest_and_joint_tool(self):
        self.assertEqual({ch: LIMITS[ch] for ch in (16, 17)}, {16: (2000, 10000), 17: (4968, 6992)})   # 16: 500-2500 us (December 9); 17: 1242-1748 us.
        self.assertEqual(dict(TIPS_PARK), {16: 6000, 17: 6000})   # The twist's neutral 1500 us (December 9) and the fingers' mid, 1500 us.
        self.assertEqual({ch: dict(UNPOWERED_REST)[ch] for ch in (16, 17)}, dict(TIPS_PARK))
        self.assertIn(('poker_wrist', {16}), HELD_PARTS)
        self.assertIn(('hero_fingers', {17}), HELD_PARTS)
        self.assertTrue({16, 17} <= set(ARM_HOLD))
        positions = {name: None for name in JOINTS}
        self.assertEqual(joint_targets({**positions, 'poker_wrist': 0, 'hero_fingers': 100}), {16: 2000, 17: 6992})
        self.assertEqual(joint_percents(dict(TIPS_PARK)), {'poker_wrist': 50, 'hero_fingers': 51})

    def test_wake_and_shutdown_bring_them_to_rest(self):
        pose = awake()
        self.assertEqual({ch: pose[ch] for ch in (16, 17)}, dict(TIPS_PARK))
        moved = {**pose, 16: 2400, 17: 6900}
        for kind in ('startup', 'shutdown'):
            final = {}
            for lane in lifecycle_lanes(kind, moved):
                for beat in lane:
                    final.update(dict(beat.targets))
            self.assertEqual({ch: final[ch] for ch in (16, 17)}, dict(TIPS_PARK), kind)

    def test_they_move_with_their_arms_idle_and_more_while_talking(self):
        current = awake()
        tips = lambda lanes, ch: [dict(beat.targets) for lane in lanes for beat in lane if ch in dict(beat.targets)]
        for seed in range(30):
            for part, ch, other in (('hero', 17, 16), ('poker', 16, 17)):
                idle = tips(idle_lanes(current, random.Random(seed), phrase=IdlePhrase(((part, 0.),))), ch)
                self.assertTrue(idle, part)
                low, high = hand_span(ch, TIPS_IDLE_REACH)
                self.assertTrue(all(low <= pose[ch] <= high for pose in idle))
                self.assertEqual(tips(idle_lanes(current, random.Random(seed), phrase=IdlePhrase(((part, 0.),))), other), [])
                self.assertEqual(tips(idle_lanes(current, random.Random(seed), held=frozenset({ch}),
                                                 phrase=IdlePhrase(((part, 0.),))), ch), [])
            for ch in (16, 17):
                talk = [lane for lane in talking_lanes(current, rng=random.Random(seed), flair=True) if set(dict(lane[0].targets)) == {ch}]
                self.assertEqual(len(talk), 1)
                targets = [dict(beat.targets) for beat in talk[0]]
                low, high = hand_span(ch, TIPS_TALK_REACH)
                self.assertTrue(all(low <= pose[ch] <= high for pose in targets[:-1]))
                self.assertEqual(targets[-1], {ch: current[ch]})   # Back where it began.
        held = talking_lanes(current, held=frozenset({17}), rng=random.Random(2))
        self.assertTrue(all(17 not in dict(beat.targets) for lane in held for beat in lane))
        self.assertTrue(any(16 in dict(beat.targets) for lane in held for beat in lane))
