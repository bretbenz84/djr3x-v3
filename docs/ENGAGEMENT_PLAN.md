# Making Rex more engaging: diagnosis and plan (December 23, 2026)

**All six stages were built on December 23, 2026** (owner: "do all 6 steps ... I don't want him to just sit and yap
at me either, it needs to feel real"). What landed and how it was checked is under [Built](#built). It has not run
on the robot. The diagnosis below is from session logs and code at `7e80f40`.

## What the logs show

| Robot sessions of 2+ minutes | Nov 25 - Dec 3 (13) | Dec 5 - 14 (16) | Dec 15 - 23 (20) |
| --- | ---: | ---: | ---: |
| Lines he started, per 10 quiet minutes | 16.9 | 21.8 | 12.4 |
| Planned wait before a quiet beat, median | 6 s | 10 s | 15 s |
| Planned beats that are silent (pose, look, drive) | 36% | 33% | 52% |

"Quiet" counts each gap between heard lines beyond its first 8 s. Wait and silent share describe plans
as written. Conditions differ between runs, so the timing suggests a cause and does not prove it.
From December 15, 27 of his 32 self-started lines were followed by a person speaking within 12 s.

**Last run, `b0d0a3e0`** (9.4 min): four self-started lines, 37% of the run in gaps over 20 s. One
seven-beat plan, "the cold clear night", written before he had recognized Bret, lasted from 0:46 to
8:03 while Bret talked about his telescope mount. Four of its seven beats were silent, waits were
12-35 s, and its purposes read "do not need to fill the quiet".

**Causes**

1. `e1e5088` (December 15) and `485f21a` (December 17) rewrote the planner and character. They removed the
   self-deprecating line about being ignored (owner ruling, October 17), told him to leave
   room and plan mostly silent activity when ignored, and made questions optional. The character
   gained "Leave the next move to them" and a ban on "routine droid self-mockery".
2. A plan is a script of up to ten beats, performed minutes later. Conversation can bend a beat but
   does not replace the script.
3. A joke that gets nothing has no consequence. The laugh window opens and expires (30 of 62 since
   December 15; all 5 in the last run). After "Then I take back the funeral I held for that
   movement" there were 26 s of nothing.
4. The prompt already changes every turn, and it is too big. A request is 54,000-73,000 tokens:
   75,000 characters of standing rules ("never" 133 times), 73 tools, and on average 67,000
   characters of live notes before trimming. The one thing that matters now is buried.
5. The fast local layer (mood, reflexes, glances) mostly changes posture. Mood never makes him speak.
   In the last run the voice reflex fired 0 times and mood only moved between happy and settled.
6. He is on the charger in 24 of 39 December runs, where his own driving is off, so play must work parked.

## Keep and replace (the proposal)

Keep the single conversation owner, tools, memory, identity rules and output path. Replace the
long script, and stop adding a prompt rule for each complaint.

## Stages

### 1. Undo the quiet (small)
- Restore the ignored line and the October 17 behaviour.
- Enforce pace in code: with someone here, a spoken beat waits at most 12 s, no two silent
  beats run in a row, and at least half of a plan speaks.
- Keep the gentler manner for when someone asks for room or is having a hard time, as a state
  that starts and ends, rather than his everyday character.

### 2. Notice when a joke dies (small)
- When a line meant as a joke gets no laugh, smile or words in about 6 s, he gets one short
  line at his own expense, with a deflated head and visor. Include jokes he starts himself.
- At most one per silence, and not after every dud. Recent ones are supplied so they vary. Never after a
  serious line, when the person is talking to someone else, or in quiet mode.

### 3. A director in place of the script (the main change)
- Local code keeps a few drives that rise and fall by the second: boredom, curiosity, mischief,
  affection, embarrassment. Quiet, a new object, a laugh, a dud or a snub move them.
- When one crosses its threshold, code picks a kind of move: tease, personal question, callback,
  bet, story, challenge, physical bit, asking for help. Weights come from the moment, what he did
  last, and what this person has answered or laughed at.
- The model receives a brief of a few lines (the move, why now, two or three relevant facts) and
  writes the words. It can still choose another tool. No extra model call per reply.
- The larger model still sets one or two aims for a visit. It no longer writes timed beats.
- The same drives show before he speaks: fidgeting and a sigh at 5-8 s, then a line. This is the
  outward job for the nervous system.

### 4. Shrink the prompt
- Send rules, tools and notes only when the situation needs them. Target about 20,000 tokens.
  Stop, privacy, identity and memory rules stay on every request.
- Do it in steps, checking tool choice and memory saves against the present prompt each time.

### 5. Newer model, tested blind
- Plans and lull lines: `gpt-5.6-terra` to `gpt-6.2-sol`. Same input price, cheaper output.
- Replies: compare `gpt-6-luna` with `gpt-6.2-sol` after stage 4. Before it, Sol is unaffordable.

| Estimated OpenAI text cost per 30 days at December's use | |
| --- | ---: |
| Now | $28 |
| Plans and lull lines on Sol, standard | $27 |
| Replies also on Sol Fast, present prompt | about $200 |
| Replies also on Sol Fast, prompt near 20,000 tokens | about $75 |

From logged December tokens and [published prices](https://developers.openai.com/api/docs/pricing).
Excludes web search, photo checks and ElevenLabs. The last row assumes about 12,000 cached tokens per reply.

### 6. Reasons to come back
- The shutdown review leaves one thing for next time: a bet to settle, a question he has been
  chewing on, a grudge, the next part of a story. He opens with it.
- Short games that work parked: predictions with a running score, twenty questions, two truths and a
  lie, "convince me". Four of the last ten recorded arrival greetings were about the telescope.

## Built

| Stage | Where | What changed from the plan above |
| --- | --- | --- |
| 1 Pace | `director.py` | Kept in code: 3.5-6 s of quiet before his first line, then 7-11, 13-20, 24-36 and 40-60 s as lines go unanswered (first version: 8-14 s and up, too slow for the owner). "At least half of a plan speaks" is prompt guidance; the director decides what runs |
| 2 Dead jokes | `director.py`, `session._director_heard` | No laugh, smile or word in 5.5 s: one rueful line, then only a wince for the next 100 s |
| 3 Director | `director.py`, `moves.py`, `agency.py` | Fifteen kinds of move. A plan is now three to six untimed ideas, one of the things he can pick |
| 4 Prompt | `own_turn.py`, `hosted.py`, `openai_tools.py`, `field_guide.py` | His own lines about 2,000-7,000 tokens (were 60,000). Replies about 36,000 in simulation (were 54,000-73,000 on the robot), of which about 25,000 are reused. The 20,000 target was not reached: the tools alone are about 20,000 |
| 5 Models | `settings.py` | Since December 26, Luna Fast for replies and Sol Standard for plans and his own lines |
| 6 Reasons to return | `parlor.py`, `reflection.py` | Bets, twenty questions, two truths and a lie, "convince me", a running score, and one saved opener |

A structural fault turned up on the way: a plan's follow-up to an unanswered question held back everything behind
it for up to four minutes. A held idea now holds back nothing.

### Evidence (December 23)

`tools/check_visit.py` plays whole visits with fictional people: production scheduler, session, planner and reply
models, simulated body, playback and clock. A small model plays the person and Sol scores the transcript. One or two
visits per case per version, so read the scores as direction only.

| Score of 10, or as named | Before: quiet / busy / playful | After (last three rounds; two for playful) |
| --- | --- | --- |
| Alive | 4 / 7 / 7 | 6-8 / 8 / 8 |
| Good company | 7 / 8 / 6 | 7-8 / 7-8 / 8-9 |
| Funny | 2 / 7 / 7 | 5-8 / 7-8 / 9 |
| Lines he starts in a silent visit | 0 in 5 min | 4-5 in 3-4 min |
| Longest stretch with nothing, silent visit | 280 s | about 40 s |
| Judged as nagging | no | no |

Reply start (first model output): Sol Standard median .95 s and 90th percentile 1.63 s over 29 replies, against 1.11 and
1.57 s for Luna Fast over 26, both with the shorter prompt.

Tool choice with the shorter prompt on Sol, fictional text probes: action requests 16 of 16, settings 8 of 8,
asking names 5 of 5, addressee 23 of 24 (a stray search phrase got an answer), saving 4 of 5 in both runs. There is no
matching run of the old prompt on the same day.

Cost in simulation: $0.028 a reply and $0.011 a line or plan of his own. At December's pace that is about $45-60 a month;
real visits carry more saved memory than the fictional person. `reply_service_tier = "fast"` doubles the reply part.

### Second round, after the owner's first reaction (December 23)

"Waiting 15 seconds to talk feels like he's not engaging", "it should cool down, faster at first then slower", and "he
shouldn't play 20 questions by himself". Waits were shortened as above and the lull floor went from 5 to 3 s. His own move is
now a dare; the game starts when the person agrees, gets one nudge if they go quiet, and is then set aside.

The visits above ran with an 8 s floor the robot does not have (the tool missed the setting), so their timing was slower
than production. Corrected, one visit each: he acted after 6.0, 12.0, 19.1, 25.8 and 44.4 s of quiet in the silent visit (six lines in
4 min); alive 7/8/7, company 8/7/8, funny 7/8/8 for quiet/busy/playful, none judged nagging. A busy-person visit the same day,
still with the 8 s floor, was judged nagging. Model and speech time add about 1.5 s to each wait.

### Still open

Everything a person would notice in the room: the timing, whether the wince and the glances read as feeling, whether the
dead-joke line is fired when someone did laugh, and whether it is fun. His own weights for each kind of move are first
guesses; `move_outcomes` shifts them by what each person answers.

## How to judge it

Sit quiet for five minutes. Expect a first line within about 15 s, six to eight lines in all, small wordless reactions between them, and
fewer things said *to* you the longer you say nothing. (The 25 lines per 10 minutes first proposed here would have been yapping.)
At least 60% of his lines answered on ordinary visits, first audio still under 4 s. The owner's own verdict outranks all of them.
