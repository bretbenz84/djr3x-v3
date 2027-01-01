# Hearing and talking about room sounds

With `room_sounds_enabled` on, the same CED-Tiny pass that logs household events can give Rex
a conversational cue. The [71 labels](../src/r3x/room_sounds.py) cover vocal reactions and body sounds,
footsteps, applause, doorbells, knocks, dogs, alarms, household activity, impacts, weather, TV and music.
Recognition is uncertain. This is not an alarm system.

## Conversation

- A label needs a score of at least 0.55 with speech below 0.30. Playback, wheels and sentry duty
  block cues. The broader motion flag applies only to sounds that might be mechanical, including
  knocks and impacts. A blocked window cannot prevent a subsequent clean detection.
  A giggle or snicker already claimed by the shared
  laughter exchange gets no second response.
- The strongest new label in a window is available for 12 seconds. A newer cue replaces it.
  After one goes to the writer, other sounds get a 30-second rest. The same kind needs two minutes
  without another strong detection. These are starting values pending room tests.
- A trusted reply can use the cue once. In a lull the director can choose it under the usual timing,
  company and quiet rules. The writer may comment, ask or pass. The decision uses the existing
  conversation request. A sound creates no transcript, speaker identity or personal fact.
- Only the label, age and guidance about uncertainty go to the hosted writer. The new labels add
  no audio clips. The original four diagnostic groups still work as below, even for rejected cues.

## Diagnostic logging

- **Listening.** Every second, CED-Tiny (the [voice check](VOICE_CHECK.md)'s model, loaded once for
  both) scores the last 2 s of the microphone's listening channel, so every moment is heard twice. The
  looks run on their own thread; the listening loop only hands over each frame.
- **What gets a clip.** Four kinds, each the highest of its AudioSet classes:
  - doorbell: Doorbell, Ding-dong;
  - knock: Knock;
  - dog: Dog, Bark, Yip, Howl, Bow-wow, Growling, Whimper (dog);
  - alarm: Alarm, Alarm clock, Smoke detector, Fire alarm.
- **An event.** A kind scoring 0.3 or more (`LOG_SCORE`) starts one. Later looks join it until 2 s pass
  without one; one longer than 30 s (an alarm left sounding) is logged in parts. 0.3 sits below the 0.35
  alarm V2 used for dogs, so near misses are kept and a real alarm level can be chosen from this house.
- **What is logged.** One `room_sound` record per event in the session log:
  - the kind, the time of day, how long it lasted, the highest score and its class;
  - the voice score (talk mistaken for a dog shows up here) and the music score;
  - whether Rex was making sound (his voice, a sound effect, the Jeopardy think music) or moving his
    servos or wheels.
  - **A clip:** the event plus 1 s either side, at most 12 s, in `local/room-sounds/<session>/`. A run
    keeps at most 200 clips (about 77 MB). Later events are still logged, without a clip.
- **Totals.** Every 10 minutes and at shutdown, `room_sounds_listened` records:
  - how long it has heard, and how long it missed if it fell behind;
  - the time a look took;
  - events so far by kind.
- **Conversation diagnostics.** Outside sentry duty, the local session log includes peak label scores
  in `room_sounds_listened`, `room_sound_candidate` for strong detections with the decision, and
  `room_sound_taken` when a turn takes a cue. Taking a cue does not mean a comment was delivered.
- **Failure.** If the model fails three times in a row, the listener stops for the run and Rex carries on.
- **Setting.** `room_sounds_enabled`, off by default; the owner turned it on October 26. It needs the
  voice check's model file (`tools/check_voice_check.py prepare`) but not the voice check itself.
- **Privacy.** The clips are room audio and may hold talk, wherever talk scored as one of the four
  kinds. They stay in the ignored `local/room-sounds` folder and are tied to nobody's record, so
  forgetting a person does not remove them. Deleting the folder removes them all.

## Evidence so far (real model on saved audio, this M2)

The owner's 63 labelled September clips, each followed by 6 s of real room sound from Rex's microphone
(the raw input recordings), went through the listener exactly as live frames would (9 minutes):

| What was there | Logged |
|---|---|
| Max's clear bark (B05) | dog, 0.64 |
| Max's quiet bark (A06) | nothing (never above 0.01) |
| A motor sound (A25) | dog, 0.41 (false) |
| The owner talking (C03) | dog, 0.43 (false; voice 0.58) |
| TV and coughs, then motors (D01) | dog, 0.44 (false) |
| Everything else, and the room recordings | nothing |

- **Score levels.** At 0.5 only the real bark would have been an alarm. That is one bark, so it is not
  a threshold yet.
- **Untested sounds.** No doorbell, knock or alarm occurred in the September set.
- **Cost.** A look took a median 5.4 ms (slowest 8.8 ms) on two threads: about 1% of one core. No
  extra model memory, and about 1.2 MB of sound is kept.
- **A test pitfall.** Perfect digital silence between the clips hid even the real bark. Rex's microphone
  never delivers it: none of the 5,622 frames in six raw recordings was silent.

## Measuring false alarms

```sh
.venv/bin/python tools/check_room_sounds.py report                     # hours heard, events by kind and score
.venv/bin/python tools/check_room_sounds.py listen local/validation/room-sounds-YYYYMMDD
.venv/bin/python tools/check_room_sounds.py report --labels local/validation/room-sounds-YYYYMMDD/labels.json
```

`listen` copies every logged clip into a new folder: numbered, with an index (time, kind, score, what
Rex was doing) and an empty `labels.json`. After the owner listens, each event is labelled `real` or
with what it was. `report --labels` then counts real and false alarms at each score from 0.3 to 0.8.

## December 31 playback test

A played doorbell scored 0.651 with speech at 0.153. The motion flag blocked it and was also set on
all 16 speech captures that session. With the narrower motion filter, offline CED-Tiny replay of
the same saved window reproduced the score and the production scheduler passed Doorbell to a
scripted writer. The burp and fart had no saved scores or dedicated clips. Live reactions, misses
and false positives during idle movement still need checking.

## Open

- **A robot run:** how many events an hour, of what, and how many were real.
- **Doorbells.** Try the installed doorbell as well as playback.
- **Over his voice.** The listening channel is turned down about 20 dB while Rex plays, so a doorbell
  over his voice is quieter. Such events are marked.
- **First choices, untuned:** the 2 s look, the 0.3 log level and the class groups.
- **Conversation checks pending.** Ring the bell during a lull, then try a knock followed by
  “Did you hear that?” Try a sigh, a sneeze and TV in company. Check misses and false comments,
  interruptions, repeated remarks, attribution and restraint after a quiet request. Check that sounds
  during playback and movement do not prompt him. Compare with `director_move` entries for `sound`.
