# DJ-R3X v3

This is the software that brings Rex to life. Rex is a life-size DJ-R3X droid (the DJ robot
from Star Wars' Oga's Cantina) built on a wheeled base. He listens, talks, recognizes the
people he knows, remembers what they tell him, looks around with his camera, moves his head
and arms, lights up, and drives around the house.

The program runs on a Mac inside the robot. Speech recognition, voice and face recognition and
most vision run on the Mac itself. Rex's replies come from a hosted AI model (OpenAI or Claude,
your choice) and his voice comes from ElevenLabs.

The earlier version of Rex, [djr3x-v2](https://github.com/bretbenz84/djr3x-v2), is no longer
maintained. Its design didn't hold up: many separate pieces each listened and reacted to speech on
their own, so they fought over what Rex said and did and were hard to fix. This version replaces it
from the ground up. It reuses some of v2's sounds, models and ideas but never depends on it while
running.

## What Rex can do

### Talk with people
- Just talk to him. He waits until you've finished your sentence, answers in his own voice, and
  his mouth lights and head move as he speaks. When he shows a feeling (skeptical, delighted,
  amused, proud, warm, offended or deflated), his posture carries through the reply and relaxes
  afterward. Insult him and he may look away, then check back.
  Laughter, mischief, sarcasm and excitement in his voice can also cue movement
  as a phrase starts playing.
- A good laugh together can leave Rex noticeably happier. His idle movement picks up and
  his head rides a little higher. His mood can color later replies and plans, soften as
  the conversation moves on, or change with the next exchange. He starts fresh each run.
- If you step away after a conversation, Rex may make one quiet remark to himself.
  He needs a current picture with scene sharing enabled and can let the moment pass.
  After that remark, if he recognizes you alone again during the visit, he can ask
  what you got up to. If you speak first, he follows your lead.
- He keeps talking until he's finished his line. To cut him off, say "stop", "shut up", "be quiet"
  or "whoa", or say "Hey Rex" to get his attention.
- "Be quiet" or "shut up" also stops him from chatting or wandering off on his own until you invite
  him to talk again. "Stop" pauses that for a couple of minutes.
- He filters out motor noise and barking when listening for words. With [room sounds](docs/ROOM_SOUNDS.md)
  enabled he can also notice a sigh, a doorbell, a crash or music. He can answer “Did you hear that?”
  or bring it up himself during a lull. He can mishear things, including sounds from TV.
- If one of the paid services runs out of credit, he tells you which account needs topping up
  instead of going silent.

### Know who he's talking to
- When Rex realizes you're talking to a pet, another person or another device, he gives that
  exchange 25 seconds to continue. He can still answer when you clearly turn back to him.
  To ask him to move or look right away, start with “Hey Rex” in the same request.
  Stop and shutdown commands still work.
- He learns people's voices and faces, so he can greet you by name and know who said what.
- Introduce someone ("Rex, this is Jeremy") and he starts learning that person's voice and face. "This is
  Jeremy, remember his face" saves the face he is looking at right away, and adds to what he has if he already
  knows them.
- When someone is new to him he asks about their life, reacts to what they say and offers something of his own, even with
  others in the room. If they trail off, he asks for the rest. (Not yet run on the robot.)
- He's careful about it: if he isn't sure who's speaking, he doesn't guess.

### Remember things
- Tell him about yourself or someone else ("Jeremy loves the Kings") and he remembers it, along
  with who told him. He brings these things up later, in other conversations.
- You can correct something he got wrong, or ask him to forget it.
- Leave a message for someone ("when Jeremy gets here, tell him dinner's in the fridge") and he passes it on
  the next time he sees or hears them. "Never mind" takes it back.
- Name a pet or an object and he remembers what it looks like. Ask him which dog he sees
  and he can compare the pictures. Routine sightings stay quiet unless you've asked him for
  a celebrity entrance and that bit is due.
- He remembers what he's said lately, so he doesn't keep repeating the same topics, and he notices
  how long it has been since he last saw you.
- He remembers what happened to him: something he went looking for and found, a trip to another room, a
  trip that went wrong, a look you asked him to take, something new in a room he knows. Ask "what did you
  think of the Christmas tree?" after he has left the room, or days later, and he answers from what he saw
  and did, keeping what he saw apart from what he was only told. Ask what it looked like and he looks back
  at the picture he kept. These memories last two weeks unless his daily reflection keeps one for good, and
  "forget about that" drops one. (Software complete December 12; not yet run on the robot.)
- A joke that landed can become a running gag. He can also remember a bit you made up
  together and bring it back when you're alone with him, even as a hello.
- With [shared laughter](docs/SPONTANEOUS_LAUGHTER.md) enabled, Rex can join in when someone laughs
  after a playful reply or laughs back at his own laugh. When he hears laughter on its own,
  he can decide whether to join in. He uses saved recordings. Live tuning is still pending.

### Have a mind of his own
- When nobody needs him, he picks something to do: catch up with someone he knows, get to know a
  stranger, go look at something interesting in the room, or liven up a quiet moment.
- He gets bored, curious, mischievous, fond or embarrassed, and it changes what he does next: a question about your life, a
  tease, an old joke with a new twist, a small favor he wants from you, a thought muttered to himself. When a joke dies he
  owns up to it. If you'd rather sit quietly he settles down and keeps you company instead of pressing.
  ([How it works](docs/ENGAGEMENT_PLAN.md#built); not yet run on the robot.)
- He may open a visit with something he saved from the last one, like a bet you still have to settle.
- A familiar hello can be short and warm, pick up a thread or come with a gesture.
  During a lull he can try out an idea of his own, ask a real question or let the moment pass.
  [Listening checks for familiar company](docs/INITIAL_TEST_PROGRAM.md#familiar-company) are pending.
- Over several days Rex learns which things he usually sees around the house. Dogs passing
  through can fade into the background. A suitcase in an unexpected room can catch his
  interest during a lull. Ask about either and he still has his usual view and photo tools.
  [Household learning](docs/IMPLEMENTATION_STATUS.md#household-learning--december-17)
  uses existing detections and a small local history. Live checks are pending.
- When people take turns talking to Rex, he can keep answering the first person through
  other voices. His reply model uses nearby turns to judge which comments are for him.
  [Group listening checks](docs/INITIAL_TEST_PROGRAM.md#replies-in-a-group) are pending.
- A pause can mean someone is still thinking. Rex can leave room for them. With object detection
  running, his OpenAI planner can also wait for something to come into view. He might glance over,
  say something if it fits, or keep it to himself. [Live listening checks](docs/INITIAL_TEST_PROGRAM.md#december-15-companion-checks)
  are pending.
- He has tastes of his own. Mention camping and he lets you know what he thinks of sleeping on the ground;
  ask why and he explains. He keeps his opinion out of it when someone is upset or the talk is between
  other people. With the daily reflection switched on (`reflection_enabled`, a few cents a day), he can
  pick up new tastes from what happens in conversation and learn how he gets on with each person.
- That same review usually leaves him a dream. After at least four hours off, he might share
  it with you during a hello or suddenly remember it in a lull. A nightmare might leave him wanting
  a little reassurance. He keeps an untold dream until the next one, a week at most. Once he tells it, you can ask about
  it again. His startup sounds and movements stay the same.
- He can bring up news headlines, local weather and stories about things you've told him you're
  interested in, but only when a conversation has run out of steam.
- Ask him to look something up ("search the web for...", "who won the World Series?", "there was an
  earthquake today") and he searches the web and tells you what he found and where.

### Put on a show
- **Jokes.** Ask "Got a joke about that?" or "Another one." With OpenAI and
  `joke_writer_enabled` (default on), the reply model can ask Sol Fast for one joke using up to six recent
  exchanges with the same audience. Rex delivers it directly and listens for a laugh when shared
  laughter is enabled. Ordinary banter stays with the reply model. No jokes are generated in the background.
- **Impressions.** "Do an impression of Jimmy Carter" (or of someone he knows, or of you) and he
  writes a short parody and performs it in that person's voice. Every so often he slips a surprise
  cameo into the conversation too.
  - Celebrities and people he knows are voiced on the Mac itself, with no service needed. That's slow:
    a line can take 15 to 30 seconds to make, and he fills the wait with thinking chirps.
  - "Impersonate me" is different. He has you repeat a few lines after him, then makes a copy of your
    voice at ElevenLabs. That's quick, but it takes one of your ElevenLabs account's voice slots
    while Rex is running. He deletes the copy when he shuts down. Once you have a copy, any impression
    of you uses it. "Speak in my voice from now on" keeps it on: everything he says comes out in your
    voice, still his own words, until you say "use your own voice".
- **Roasts.** "Roast me" gets a few jabs written from what he knows about you; say it was weak and he
  comes back with different ones.
- **Repeat after me.** Say "repeat after me", then your line (a pause is fine), and he says it back word
  for word in his own voice.
- **Accents and characters.** Ask him to talk with an accent (British, French, Irish and many more),
  like a pirate, or like a hype DJ, and he keeps it up for ten minutes. Ask whether he's gay and he
  goes full proud, rainbow lights and all. "Drop the accent" ends it.
- **Christmas mode.** "Turn on Christmas mode" or "be Santa for us" and he talks like Santa in a Santa
  voice. Jingle bells play as it comes on, his eyes glow tree-bulb yellow, and his
  chest becomes Christmas lights: coloured bulbs in the squares and icicles dropping down the three bars (LED
  firmware 0.11.0). It stays on until you turn it off ("Christmas is
  over"), ask for another voice, or he restarts.
- **Fortune teller.** "Read my fortune" and his eyes, mouth and chest glow purple while he gives you a
  spooky, playful fortune made from what he knows about you, in his own voice slowed a little with a soft
  crystal-ball echo.
- **Toasts.** "Give us a toast" and he toasts the people there by name, from what he knows about them,
  his throttle hand rising as a glass as he begins, held up while he speaks and lowered when he finishes.
  If he's holding a cup, he keeps
  holding it.
- **Small games.** Twenty questions, two truths and a lie, a bet on something you'll both find out, or talk him out of a
  ridiculous opinion. He keeps score and minds losing.
- **Jeopardy.** "Let's play Jeopardy" for up to four players, with real boards, music, Daily Doubles
  and Final Jeopardy. Rex hosts and judges the answers. The board can be shown on a TV.
- **Celebrity entrances.** Tell him "treat PJ like Kings royalty whenever he shows up" and that person
  gets a grand entrance when they arrive. "Stop that bit" turns it off.
- **Music.** Ask for a song, album, artist, genre or playlist. He introduces it like a DJ and plays it
  from the Mac's Apple Music library. Say "Hey Rex" to pause it. While a song plays he dances to it.
- **Dancing.** "Dance for us" and he dances for 30 seconds, head, arms and lights.
  When unplugged with room all around, he starts with a turn in place and back while wiggling
  his fingers. Music alone keeps the wheels still. "Stop" or "stop dancing" ends it.
  "Wiggle your fingers" moves both hands together. Ask for different tempos
  and one hand wiggles twice as fast. You can specify the hero or throttle hand.
- He can tell when someone smiles at his jokes, and reacts accordingly.

### See and move
- He sees through his camera: ask "what do you see?" or "look left and see if the cup is there".
- If a familiar fixture disappears, he can bring it up during a pause. A change he
  saw but never mentioned can get another chance when he sees the gap again.
- On “face me,” if he can't locate a face, he can turn toward the closest sustained
  radar return. A direction you give him takes priority. Radar can't tell who spoke.
- His head turns toward whoever he's talking to and follows faces. When he's not talking his body
  keeps moving slowly so he feels alive. Someone arriving at the edge of his view gets a glance, and
  a second look if they stay. He can also pose, gesture and dance with his arms.
- With `social_turn_enabled` on, he turns his body to face people he has been talking with far off
  to one side. It is off unless you switch it on.
- The lights in his head and chest show when he's talking and how he's feeling.
- With more than one person around, "come here" takes him to whoever said it, even from across the room. If he can't
  tell who that was, he asks. (Not yet run on the robot.)
- He drives on request ("come here", "turn around", "find the door and go to it") and sometimes on
  his own. He tucks arms according to direction and nearby obstacles, then waits for
  clearance before unfolding. Thin branches and overhanging furniture can still escape
  the sensors. He steers around obstacles and stops right away when told to. **He can't see stairs or
  ledges, so keep him away from them.**
- He can tell which room he's in and learns new rooms when you tell him.
- He can answer questions about his battery, charging, tilt, and the room's temperature.

### Help around the house
- **House devices.** Through Homebridge, he can tell you what the thermostat is set to or whether a
  light is on, and switch, dim or color lights and plugs or change the thermostat when asked. Locks,
  garage doors and alarms are look-only. He never changes anything on his own.
- **Sentry mode.** "Activate sentry mode until 7pm" and he guards the room: red lights, sweeping head.
  If a stranger shows up he roasts them, records video and sends a phone alert with a photo. Someone
  he knows can stand him down. When the time is up he shuts down.
- **Telepresence.** Call in from another Mac over the home VPN using the Rex Call app
  ([apps/telepresence](apps/telepresence/README.md)) to see and hear through Rex, talk through his
  speaker, aim his head and drive him.

## Using Rex

**Starting him.** Say **"wake up rex"**. A small background program on the robot listens for that
phrase, starts Rex, and also keeps his software up to date. You can also start him by hand from this
folder:

```sh
.venv/bin/python -m r3x live
```

His body wakes to a rising droid sound while everything loads. When his visor lifts, with the sound's
finishing note, he says a short line, and then he is listening.

**Stopping him.** Say **"shut down"**. In the terminal, `quit` or Ctrl-C also exits, and pressing
Enter cancels the line he's working on.

**Useful options and commands:**

| Command | What it does |
| --- | --- |
| `python -m r3x live --gui` | Opens a dashboard window with the camera view, the transcript, manual control of every motor, and a joystick for driving. |
| `python -m r3x live --camera` | Turns the camera on for this run only. |
| `python -m r3x doctor` | Checks that everything is installed and set up, without touching the hardware. |
| `python -m r3x house` | Lists the house devices Rex can see and how each one reads right now. Changes nothing. |
| `python -m r3x telepresence` | Starts telepresence mode so someone can call in. |
| `python -m r3x profiles list` | Lists the people Rex knows. See [core operations](docs/CORE_OPERATIONS.md) for reviewing and deleting people and recordings. |
| `python -m r3x rex opinions` | Lists Rex's own tastes and where each came from. `python -m r3x rex --help` lists the rest: changing an opinion, how he gets on with each person, and what the daily reflection has cost. Run while Rex is off. |

The terminal shows the conversation as it happens. A detailed log of each session is saved under
`local/sessions/`.

## Setting up

### What you need
- An Apple Silicon Mac with Python 3.11, with air moving over it. Rex keeps it busy; a Mac with no fan
  overheats about ten minutes in and everything slows down (the session log records `thermal_pressure`).
- A microphone array (Rex uses a ReSpeaker) and a speaker.
- An ElevenLabs account (his voice) and an OpenAI or Anthropic account (his brain). See
  [AI and voice services](#ai-and-voice-services) below.
- Optional: a camera, a Pololu Maestro servo controller, the LED board, the drive base and radar,
  Homebridge, and the [ntfy](https://ntfy.sh) phone app for sentry alerts. Rex works without any of
  these; he just won't do the things that need them.
- A copy of [djr3x-v2](https://github.com/bretbenz84/djr3x-v2), set up per its own instructions, but
  only if you want room recognition or smile detection (they reuse its model files).

### AI and voice services

Rex needs two paid services: one AI model to think and talk, and ElevenLabs for his voice.

**OpenAI or Anthropic (Claude).** Either one can run Rex; pick it with `llm_provider` in
`local/settings.toml`. Whichever you choose handles his replies, his plans for what to do next, and
his camera looks. Put that service's API key in `local/secrets.toml`. If you use Claude and also add
an OpenAI key, Rex switches to OpenAI when the Claude credit runs out, and tells you he has.

- **Claude Max subscribers:** the Max plan includes $100 a month of Anthropic API credit, which you
  can use for Rex. Create an API key in the Anthropic Console under the account that has the credit,
  and set `llm_provider = "claude"`.
- **OpenAI:** pay-as-you-go API billing through the OpenAI platform.

**ElevenLabs.** Rex's voice, and his accents and character voices, come from ElevenLabs. A
**Creator** plan is enough. Normal use doesn't usually go over its monthly credits. Leave one voice
slot free for "impersonate me", which makes a temporary copy of your voice there.

### Install

From this folder:

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
.venv/bin/python -m pip install -r requirements-live.txt
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/python tools/prepare_core_models.py
.venv/bin/python tools/prepare_face_models.py
```

Core preparation installs [Fluid Speech Pro 8-bit](docs/ASR_COMPARISON.md) for offline
transcription. To upgrade an existing Mac, install the updated live requirements,
run `.venv/bin/python tools/prepare_core_models.py --asr-only`, remove the old
`asr_trust_logprob` line from `local/settings.toml` if present, and check
`.venv/bin/python -m r3x doctor`. No Qwen files are required to run Rex.

Core model preparation also includes the 362 MB local laughter detector. To update an existing robot,
run `.venv/bin/python tools/prepare_core_models.py --laughter-only` after installing the live requirements.
[Check the model and enable shared laughter](docs/SPONTANEOUS_LAUGHTER.md#updating-an-existing-robot)
in `local/settings.toml`. It defaults to off.

Optional extras:

```sh
# Dashboard window (--gui)
.venv/bin/python -m pip install -r requirements-gui.txt

# Impressions in other people's voices (a download of about 4.6 GB)
.venv/bin/python tools/prepare_voice_cloning.py

# Smile detection (needs the v2 copy; set V2 to its folder)
V2=/path/to/djr3x-v2
.venv/bin/python -m pip install --no-deps -r requirements-expressions.txt
.venv/bin/python tools/prepare_face_models.py --landmarker "$V2/assets/models/face/face_landmarker.task"

# Room recognition (needs the v2 copy)
"$V2/venv/bin/python" -I tools/export_place_model.py --cache "$V2/assets/models/mobileclip" --out local/models/places/mobileclip-s2.onnx

# With wheels: near corners seen by the camera (Depth Anything V2 Small, Apache-2.0, 49.6 MB; checked by digest)
mkdir -p local/models/depth
curl -L -o local/models/depth/depth-anything-v2-small-fp16.onnx \
  https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model_fp16.onnx
```

### Configure
1. Copy [secrets.example.toml](secrets.example.toml) to `local/secrets.toml` and fill in your keys.
2. Copy [settings.example.toml](settings.example.toml) to `local/settings.toml`. Every setting is
   explained in that file. The main ones:
   - `llm_provider`: `"openai"` or `"claude"`, which service writes his replies.
   - `camera_enabled`, `servo_port`, `led_port`, `drive_port`, `radar_port`: which hardware is
     connected. Leave a port empty to run without that part (for example, leave `drive_port` empty to
     keep the wheels off while testing).
   - Optional features such as `face_expressions_enabled` and `place_recognition_enabled`.
   - `reflection_enabled` is off by default. When enabled, Rex can make one paid review per day at
     normal shutdown, after parking and before the program exits. Short sessions qualify if they saved
     eligible conversation. The terminal and dashboard show the estimate and result. The program waits
     for the review, so closing can take longer. Nothing runs while Rex is off.
     `reflection_monthly_usd` defaults to $2.50. Check attempts with `python -m r3x rex runs`.
     `python -m r3x rex reflect --dry-run` previews the base review locally. An optional dream
     uses extra tokens on selected reviews and must fit the same allowance. It adds no model call.
3. Run `.venv/bin/python -m r3x doctor` to check everything is in place.

To have "wake up rex" and the menu-bar helper apps run all the time, see
[operator services](docs/OPERATOR_CUTOVER.md). For phone alerts, see [sentry mode](docs/SENTRY_MODE.md).

## Your data stays private

Everything personal lives in the `local/` folder, which is never uploaded to GitHub: settings,
keys, the people Rex knows, their voices and faces, what he remembers, recordings and session logs.
The sounds and famous-voice clips that ship with the project contain nothing personal
([where the voice clips come from](assets/voices/README.md)).

## Testing

```sh
.venv/bin/python tools/run_checks.py              # the full automated test suite (about 2 minutes)
.venv/bin/python tools/run_checks.py --changed    # only the tests affected by your changes
.venv/bin/python tools/run_firmware_checks.py     # tests for the drive and LED board firmware
```

```sh
.venv/bin/python tools/replay_body_language.py    # replays saved sessions through the gaze and posture rules
.venv/bin/python tools/expression_studio.py       # simulated preview of each expression (local/studio/index.html)
```

These tests use fake hardware and fake AI services. They never move the robot, use the microphone,
or spend money. Scripts in `tools/` named `check_*.py` that talk to real AI services cost a little
money each run and are run separately.

## How the program works

Rex's brain is a hosted AI model (a large language model, or LLM). The model can't hear, see or move
on its own. The program on the Mac does all of that and tells the model what is going on.

**What happens when you talk to him:**

1. The Mac hears you, works out when you've finished, turns your speech into text, and works out who
   is speaking from your voice and face.
2. The program packs up everything the model needs into one request:
   - **Who Rex is:** his personality and how he talks.
   - **The rules:** what he may and may not do, and how to use his abilities.
   - **His tools:** a list of 69 things he can do besides talk, each with a short description (all
    listed [below](#rexs-tools)).
     Examples: look through his camera, drive, move his arms, change the lights, save a fact about
     someone, play a song, check the thermostat, start Jeopardy or sentry mode.
   - **The conversation so far.**
   - **The moment right now:** who is in the room and who is speaking, what he sees, what he knows
     about the people present, the room he's in, the time and weather, and anything he's in the middle
     of doing.
3. The model sends back either words to say or a tool to use. If it picks a tool, the program checks
   the request is sensible and safe, carries it out, and tells the model how it went. The model then
   decides what to say about it.
4. The words go to ElevenLabs, and Rex speaks them while his mouth lights and head move.

Most lines take one model request. With OpenAI, Luna Fast handles direct replies and arrival
greetings by default. Sol Standard plans what Rex might do next, writes his lines during lulls
and handles the daily reflection. Requested jokes and roasts use Sol Fast.

### Rex's tools

Every request offers the model the full list below. For each moment, the program says which of them it
may actually use; Jeopardy's tools, for example, only work during a game. The program checks every tool
request before carrying it out.

**Talking and taking turns**
- `react` gives a short utterance, a wordless sound or his signature “I've got a very bad feeling about this!”
  as the whole reply.
- `respond_with_gesture`: say a line with a matching feeling shown on his body (a head tilt, a wink, a gesture, lights).
- `respond_with_intent`: reply, and set or change what this conversation is about.
- `remain_silent`: say nothing, when someone is mid-thought, talking to a pet, or talking to someone else.
- `ask_question`: ask someone a question.
- `settle_question`: mark a question he asked as answered, declined or no longer needed.
- `conversation_settings`: how much he talks and fidgets on his own, when someone asks. Talk: normal, less (a
  line of his own every 3 minutes, or the number they give), rare (every 10), quiet (starts nothing, still
  answers) or silent (not a word until released); normal again is how he is invited back. Idle movement:
  lively, normal, calm (about 2½ times fewer idle moves) or still (no idle arm or visor moves, head only on
  people). Either can be for a set time. His replies and his talking motion never change.
- `conversation_feedback`: note when someone turns down his idea or closes a topic, so he drops it.
- `note_bit` records how a joke went over or keeps a shared comic idea for later.
- `tell_joke` requests a single joke from Sol Fast for immediate delivery.
- `voice_mode`: switch an accent or character voice on or off, including Christmas mode (Santa) and a person's
  own voice kept on.
- `roast`: have his writers work up jabs about someone who asked to be roasted.
- `repeat_after_me`: say someone's words back exactly, now or after they pause.
- `tell_fortune`: read someone's fortune, with purple lights for the whole reading.
- `give_toast`: give a toast to the people there, his throttle hand raised as a glass while he speaks and
  lowered when he finishes.
- `impersonate`: do a voice impression of a celebrity, someone he knows, or the speaker.
- `callout`: set up, pause or delete a celebrity-entrance bit for a person or pet.
- `shut_down`: power down.

**People and identity**
- `introduce_person`: learn someone's name when they are introduced, or add a nickname.
- `ask_face_question`: ask who a face in view belongs to, or ask them to come closer.
- `rename_person`: fix the spelling of someone's name.
- `reset_face_identity`: forget a face that was matched to the wrong person.
- `cancel_association`: stop learning a voice when someone says it isn't who he thought.
- `forget_person`: forget a person entirely, with their recordings and facts.

**Remembering**
- `record_claim`: save a fact about someone, with who said it.
- `correct_claim`: update a saved fact, for example a plan that has now happened.
- `retract_claim`: withdraw a saved fact.
- `recall`: look up what he knows about someone, and who told him.
- `recall_conversations`: look up earlier conversations ("what did we talk about last night?").
- `remember_interest`: save something a person is into, which also gets them their own news.
- `remember_followup`: save a plan, birthday or celebration to ask about later.
- `relay_message`: keep a message for someone, or take one back.
- `deliver_message`: pass on a message to the person it was for, now that they are here.
- `remember_episode`: save a short summary of a shared moment from an earlier conversation.
- `retract_episode`: withdraw one of those summaries.
- `use_memory_opportunity`: bring up something he remembers when the moment suits it.

**Seeing**
- `inspect_view`: take a fresh picture (turning his head first if asked) and answer from it.
- `send_photo`: send the picture he just took to the owner's phone with a caption. With a room trip,
  "go see if the dog's on the couch" sends him to look; he sends the photo if you asked for one,
  otherwise he comes back and tells you.
- `describe_view`: describe what's in the picture, and optionally remember the description.
- `use_visual_memory`: answer from something he saw recently, without taking a new picture.
- `revise_visual`: correct a description of something he saw.
- `retract_visual`: withdraw a wrong description of something he saw.
- `inspect_visual_memory`: look closely at a pet or object and compare it with ones he's been taught.
- `remember_object`: save a pet, object or room someone teaches him.
- `edit_object_memory`: correct or forget a pet or object he was taught.
- `defer_photo_teaching`: hold off saving a pet or object when it isn't clear which one was meant.
- `name_room`: learn the name of the room he's in.
- `name_place`: learn the name of the building he's in (home, work, a friend's house).
- `correct_room`: fix or forget a room he got wrong.

**Moving and lights**
- `set_robot_pose`: move his head, visor or arms into named poses, one after another ("look down and wave"). It also holds something light: "can you hold this?" reaches his throttle hand out open while he
  looks down at it and says "Okay, ready."; the fingers close four seconds later (sooner if you say "there you go"),
  and the arm folds in holding it. "I didn't make it" opens it to try again. "Give it back" or "let it go" reaches it back out, and the fingers open when
  you say you have it or someone comes to take it. "Put it on the floor" lowers the hand and lets go. He
  remembers holding something between runs, so a restart never drops it.
- `set_robot_joints`: move any of his 18 servos to an exact position when asked.
- `shift_attention`: glance somewhere on his own, silently.
- `animate_lights`: play a light animation (sparkle, blink, or a mood colour).
- `drive_base`: drive the wheels: turn, move, face or approach a person or thing, or go find something.
  “Back up three feet and then shut down” can end the trip with a normal shutdown.
  If he travels part of the final distance and runs out of room, he still shuts down.
  An explicit stop, refusal, fault or obstruction before a later step leaves him on.

**Information and the house**
- `weather`: look up current weather and the forecast.
- `news_today`: read the headlines and stories already fetched today.
- `search_web`: search the web right now for what someone asked (one paid search per question).
- `use_observation`: bring up a news story or the weather in a lull.
- `calendar`: work out dates, weekdays and times exactly ("how many days until Christmas?").
- `systems_status`: read his battery, charging, tilt and the room's temperature and humidity.
- `house_devices`: check or change lights, plugs and the thermostat through Homebridge.
- `music`: play, pause or skip music from Apple Music.
- `personal_history`: look up his own backstory (Star Tours, the Cantina) before talking about it.
- `sentry_mode`: start guarding the room.

**His own goals**
- `wait_for`: hold off on the next step of his goal until the moment is right.
- `revise_agency_plan`: drop his current goal when it no longer fits, so a new one is planned.

**Jeopardy**
- `jeopardy_setup`: start a game and set the players.
- `jeopardy_pick`: take the square a player chose.
- `jeopardy_wager`: take a Daily Double or Final Jeopardy wager.
- `jeopardy_ruling`: rule an answer right or wrong.
- `jeopardy_control`: repeat a clue, read the board, move to the next round, and so on.

### How many tokens a line uses

AI services charge by the **token**, a chunk of text about three-quarters of a word long. Because the
program sends Rex's whole picture of the moment every time, the requests are large. In recent sessions on
Claude:

- A typical request was about **90,000 to 100,000 tokens** going in, and about 200 tokens coming back.
- Averaged over everything (including the background planning), that works out to about **80,000
  tokens sent for each line Rex speaks**.

### How prompt caching keeps that affordable

Most of a request is the same every time: his personality, the rules, the tool list, and the earlier
part of the conversation. Only the end, the moment right now and the latest thing said, is new.

Both OpenAI and Anthropic offer **prompt caching**. The service remembers the start of a recent request,
and when the next request begins exactly the same way it reuses that part instead of reading it again.
Reused tokens cost about a tenth of the normal price. The program is careful to keep the unchanging
parts first and identical between requests so they get reused. On Claude, the personality and tools are
kept for an hour and the conversation for five minutes.

In recent sessions about **three-quarters of the tokens sent were reused from the cache**. Only about
20,000 tokens per request were read fresh. That makes the input side of each request cost roughly a
third of what it would without caching. The first request after Rex starts, or after a long quiet
spell, pays full price to fill the cache.

### Ground rules the code enforces

- **One brain.** A single AI conversation decides what Rex says and does. Separate parts of the
  program handle hearing, recognizing people, remembering, and driving the hardware, and each one
  checks the brain's decisions before acting on them.
- **No pretending.** Rex never says he saved something, moved somewhere or did something until it has
  actually happened.
- **No guessing who's talking.** A voice that only sort of sounds like you doesn't become you.
- **Safety first.** Code, not the AI, enforces physical limits: obstacle checks, arm clearance while
  driving, and an instant stop when told.

## More detail

| Document | About |
| --- | --- |
| [DESIGN.md](DESIGN.md) | How the program is designed: who decides what, and how identity and memory work. |
| [Drive base](docs/DRIVE_BASE_INTEGRATION.md) | Wheels, radar and driving safety. |
| [Servos](docs/SERVO_INTEGRATION.md) | Head and arm movement. |
| [Embodiment plan](docs/EMBODIMENT_PLAN.md) | Conversational gaze, body language and brief glances toward peripheral activity. |
| [Body language live tests](docs/EMBODIMENT_LIVE_TESTS.md) | What to watch on Rex, one feature at a time. |
| [Lights](docs/LED_INTEGRATION.md) | Head and chest lights. |
| [Dashboard](docs/GUI.md) | The `--gui` window. |
| [Conversation memory](docs/CONVERSATION_MEMORY.md) | What Rex remembers and how. |
| [Proactive conversation](docs/PROACTIVE_CONVERSATION.md) | How Rex starts conversations and joins in. |
| [Rex's tastes](docs/REX_PREFERENCES_PLAN.md) | His own opinions, how he gets on with each person, and the daily reflection. |
| [Rex's own thread](docs/OWN_THREAD_PROPOSAL.md) | Why he did things, what he is up to, and his memory of what happened to him. |
| [Impressions](docs/IMPERSONATION.md) | Voice impressions and cameos. |
| [Jeopardy](docs/JEOPARDY.md) | The Jeopardy game. |
| [Music](docs/MUSIC.md) | Playing music from Apple Music. |
| [House devices](docs/HOUSE_DEVICES.md) | Homebridge lights, plugs and thermostat. |
| [Sentry mode](docs/SENTRY_MODE.md) | Guarding a room and phone alerts. |
| [Room recognition](docs/ROOM_RECOGNITION.md) | Knowing which room he's in. |
| [Room navigation](docs/ROOM_NAVIGATION_PLAN.md) | Going from room to room: his map of spots, how he learns it, and what the runs showed. |
| [Telepresence](docs/TELEPRESENCE_PLAN.md) | Calling in through Rex. |
| [Replies from Claude](docs/CLAUDE_REPLIES.md) | Using Claude instead of OpenAI. |
| [Core operations](docs/CORE_OPERATIONS.md) | Managing the people Rex knows and their recordings. |
| [Operator services](docs/OPERATOR_CUTOVER.md) | The always-on wake word and menu-bar apps. |
| [Implementation status](docs/IMPLEMENTATION_STATUS.md) | What's finished and what's still being tested. |
| [Future features](docs/FUTURE_FEATURES.md) | Ideas for later. |
| [AGENTS.md](AGENTS.md) | Rules for anyone (or any AI) working on the code. |
