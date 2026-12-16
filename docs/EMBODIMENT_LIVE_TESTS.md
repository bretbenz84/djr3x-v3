# Body language: live tests, one feature at a time

December 12, 2026. The [embodiment plan](EMBODIMENT_PLAN.md) separates automated
checks from saved-session replay and live observations. Only the servo negotiator has
been watched on Rex, once, for four minutes. This is the order to check the rest.

Do each test as its own short run, then stop Rex ("shut down") so each run has its
own session log. After each one, the log rows named here say what the software did;
your eyes say whether it read correctly. Tell the coding session what looked wrong in
your own words and it can read the rows.

Before the first run, open the preview so you know what each posture is meant to be:

```sh
.venv/bin/python tools/expression_studio.py
```

Then open `local/studio/index.html`.

## 1. Gestures get through (5 minutes)

Chat normally and get him to react: tease him, praise him, tell him good news.

- **Looking for:** every gesture he chooses actually happens, and his head keeps
  moving while his arms settle.
- **Log rows:** `gesture_delivery` (status should be `pulses_reached`),
  `servo_conflict` (who waited for whom, in milliseconds).
- **Pass:** no more than one failed gesture in ten. The first run was 8 of 8.

## 2. Lasting postures (10 minutes)

One at a time, provoke each feeling and watch the seconds after the gesture.

| Say something like | He should choose | Then for a few seconds |
| --- | --- | --- |
| A friendly dig at him | skeptical | Leaning to one side, chin down, eye narrowed |
| Big good news | wiggle | Standing taller, eye wide |
| "You lost, Rex" | deflated | Head and eye lowered |
| A joke that lands | laugh | Riding a little high, chin up |
| "You were right" | proud | Tall, chin up |
| Something sad | sympathetic | A soft lean toward you |

- **Looking for:** the posture stays through the rest of the reply, holds about two
  seconds after he stops talking, then eases back over about four. No snap back.
- **Log rows:** `posture` with phases `started`, `speech`, `idle`, `released`,
  `ended` (the reason should be `faded`).
- **Tell me:** which postures you could not tell apart, and any that looked wrong
  or blocked his eye too long.

### Conversational arms

Start with the throttle relaxed. Compare a short answer, a longer explanation
and a reply in several phrases. Look for a small movement early, then a
smaller response from the other arm if the line continues. Check that the
lowered shoulder stays down during ordinary speech and the elbow still moves.
Interrupt a line and watch for a natural return to idle between replies. Repeat
with the arm already up. Compare [the seven feelings](EMBODIMENT_PLAN.md#arms-during-a-reply)
with the sound off. Check whether the quick amused bounce reads differently
from the sustained proud lift and whether disappointment leaves the arm lower.
Record any stiffness, chatter, repeated lift or movement that obscures a gesture.
The preview shows pulse targets. Only the robot can show actual travel and noise.

### Brief reactions

Tell Rex a joke that gives him the last word, then pause. Try a small piece of
news, a remark that needs only agreement, and a question that needs an answer.
Listen for variation. A reaction should end cleanly without a second sentence.
He should still answer the question and let other people talk to each other.

For playful dread, describe a harmless plan likely to go wrong. If Rex chooses
“I've got a very bad feeling about this!”, listen for the line on its own and
check that `signature_line_heard` records `bad_feeling` only after playback.

Check `tool_proposed` for `react`, then compare `speech_generated` with `delivery`.
For `[laughs]`, check for an audible laugh, a small head bounce and a return to
listening. Compare “Wow!” with a gasp and a dramatic gasp. Listen for distinct
sighs, snorts and groans. Record silence or a spoken tag separately. An audio
receipt alone cannot tell these apart.

## 3. Signature moves (5 minutes)

- Insult him and mean it. He should glare, turn his head aside, then check back.
  Insult him again within three minutes: the glare only, no look-away.
- Praise him properly. With the proud chin-up, his hero hand sweeps out once.
  Praise him again within four minutes: no hand sweep.
- If the wrist is already held, the proud posture can still run. Check for
  `mannerism` with `no_motion`. Once the hold ends, the next full proud gesture
  should be eligible immediately.
- **Log rows:** `mannerism` (`sent_with_gesture`, then `too_soon` after a repeat).
- **Tell me:** whether the look-away reads as offended or as distracted, and
  whether the hand sweep is too big or too small.

## 4. Where he looks when he answers (10 minutes, needs a second person)

Sit two people apart. Take turns talking to him. Have one person lean out of view
and speak.

- **Looking for:** he faces whoever just spoke, returns to them after his line, and
  waits on them longer after a question. He should not swing to the other person
  mid-answer.
- **Log rows:** `gaze_choice` (the `source` says why: `speaker_face`, `only_face`,
  `voice_picked_face`, `held_unclear_voice`, `waiting_for_view` and so on).
- **Known limit:** when the speaker is out of view and someone else is in view, he
  looks at the person he can see. The replay found this in 6% of past replies.

## 5. Glances and the double take (10 minutes)

Sit quietly in view. Have someone, or the dog, come in at the edge of his view and stay.

- **Looking for:** a small head turn toward them, back toward you, one more look,
  then back to you. Not again for a minute and a half. No glance at the TV or furniture.
- Then ask "what were you looking at?" He should say something caught his eye on
  that side, without claiming who it was.
- **Log rows:** `peripheral_glance` (phases `notice`, `look_back`, `second_look`,
  `return`), `peripheral_recheck`.
- **Tell me:** any look that had no visible reason.

## 6. Quiet delivery and voice tags (as they come up)

These are rare: about 46 tagged lines in 6,000. If he whispers or sighs, his arms
should stay quiet for that phrase. If he laughs aloud, his head should rock as the
laugh starts. Note any that land late.

## 7. Turning his body toward you (last, and only if you want it)

This is the only piece that moves his wheels on his own, so it is switched off. To
try it, add this line to `local/settings.toml` and restart him:

```toml
social_turn_enabled = true
```

Have him on open floor, off the charger. First step out of view for over four
seconds during a conversation. Returning to the same side should start a fresh
20-second wait. Speech from someone off-camera should not count toward the two
required exchanges. Keep the floor clear throughout.

Sit well off to one side, where he has to
crane his neck, and keep a conversation going for half a minute. At a pause he should
tuck his arms, turn in place to face you, and carry on. Say "stop" during a turn to
confirm it halts.

- **Log rows:** `social_turn` (`starting` with the degrees and reason, then the result).
- **Pass:** one turn, toward you, at a pause, and not again for three minutes. Ask
  "why did you turn?" and he should say he was craning his neck.
- **Stop testing and tell me if:** he turns while someone is speaking, turns away
  from you, or turns with nobody he knows in view.

## After the runs

```sh
.venv/bin/python tools/replay_body_language.py --last 10
```

This replays the new sessions, which now log the neck angle, so the numbers on gaze
and the turn-in-place become real ones.
