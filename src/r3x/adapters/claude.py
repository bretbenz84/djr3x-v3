"""Rex's replies from a Claude model (owner, November 10, after two blind comparisons on his own lines).

The request is the one OpenAIBrain builds (persona, history, the notes for this moment, the tools); only its
wire form and the stream that comes back differ. The planner, picture locator and news search
follow the same setting (owner, November 10: everything on Claude, OpenAI one setting away); they are at the
end of this file. docs/CLAUDE_REPLIES.md has the evidence and what is still unchecked.
"""
import json
import threading
import time

from ..contracts import Cancelled, ProviderFailure, ToolCall, ToolText
from ..providers import Capability
from . import claude_prompt
from .hosted import HTTPProvider, LULL_TRIGGERS, OpenAIBrain, OpenAIVisualLocator, planner_content

URL = 'https://api.anthropic.com/v1/messages'
API_VERSION = '2026-10-21'
MODELS = ('claude-sonnet-5-5', 'claude-haiku-5-5')
# The planner, locator and news search think (adaptive; Haiku 5.5 runs without). Sonnet 5.5 refuses
# `disabled`, and its way to answer without thinking first is `between_tools`.
THINKING = {'claude-sonnet-5-5': {'type': 'adaptive'}, 'claude-haiku-5-5': {'type': 'disabled'}}
# Owner, November 16: replies got slower after the switch (69% of ordinary replies over four seconds against
# 37% on OpenAI; the first word came at 2.7 s against 2.0 s, after ~150 output tokens against ~86). A reply
# is one short line: it starts without thinking first. Only Sonnet 5.5 takes `between_tools`, so a request
# re-sent to another model must not carry it.
REPLY_THINKING = {'claude-sonnet-5-5': {'type': 'between_tools'}, 'claude-haiku-5-5': {'type': 'disabled'}}
# Owner, November 26: the credit ran out on November 25. About one reply request in five was Rex deciding in a
# lull whether to speak up (266 of 1,351 since November 10), each about 6.8 cents on Sonnet; those go to Haiku 5.5,
# about a twentieth of the price. Any line he says in a lull is Haiku's words too.
LULL_MODEL = 'claude-haiku-5-5'
MAX_TOKENS = 4000
OPERATOR = '[Operator note, not said by anyone in the room]\n'
# November 22 (run e54062b9): told "Hey Rex, you are in the workshop.", the whole answer was "Rex is told he's in the
# workshop, so I'll save it as a room name." and no tool call: nothing was kept. Answering without thinking first,
# Claude now and then writes its plan to save something as its answer instead of making the call (the room probe,
# tools/check_room_naming.py: 3 of 8 before Claude's copy allowed a sentence before a call, 1 or 2 of 16 after). Seen
# with the stream recorded, such a reply ends as if a tool call came (stop_reason tool_use) with no call in it. Such an
# answer is never said: the model is told so and answers again, once. A plain answer that says Rex will keep
# something with no call behind it would break the rule that nothing is acknowledged before it is saved anyway.
PROMISE_VERBS = ('save', 'record', 'store', 'log', 'label', 'remember', 'note', 'name')
PROMISE_LEADS = ("i'll", 'i will', "i'm going to", 'i am going to', 'let me', 'going to')
PROMISED_NOTE = ('Nothing was said or done: your answer says you will save or record something, but it made no tool '
                 'call, so nothing would be kept. If something should be kept or done, make that tool call now. Otherwise '
                 'answer in your own words without saying you will keep anything.')
# The room probe, November 22: the call written out as words ('name_room(name="bedroom", ...)'), asked again with the
# note above, came back as a plain line and nothing was kept. A tool named in the words is the one to call.
WRITTEN_CALL_NOTE = ('Nothing was said or done: your answer wrote out {names} as words instead of calling it. Make that '
                     'call now, as a tool call.')
LOST_CALL_NOTE = ('Nothing was said or done: your reply ended as if it made a tool call, but no call arrived. If you meant '
                  'to make one, make it now; otherwise answer in your own words.')


def tools_named(text, offered):
    """Offered tools whose identifiers (names with an underscore, such as name_room) appear in the words."""
    words = text.lower()
    return sorted(name for name in offered if '_' in name and name in words)


def promised_without_call(text, offered):
    """Whether a plain answer is a plan to act rather than a line: it names an offered tool (an identifier such as
    name_room is never something Rex says) or says in the first person that it will save or record something."""
    import re
    words = ' '.join(text.replace('\u2019', "'").lower().split())
    if any('_' in name and name in words for name in offered):
        return True
    leads = '|'.join(re.escape(lead) for lead in PROMISE_LEADS)
    return re.search(rf"\b(?:{leads})\s+(?:go ahead and\s+|just\s+)?(?:{'|'.join(PROMISE_VERBS)})\b", words) is not None


def refused_save(continuation):
    """Whether this answer follows a save that did not go through (its tool result is not ok)."""
    from ..semantics import MEMORY_SAVES
    names = {row.get('call_id'): row.get('name') for row in continuation if row.get('type') == 'function_call'}
    for row in continuation:
        if row.get('type') != 'function_call_output' or names.get(row.get('call_id')) not in MEMORY_SAVES | {'remember_object'}:
            continue
        try:
            outcome = json.loads(row.get('output') or '{}').get('outcome')
        except (TypeError, ValueError, AttributeError):
            continue
        if outcome != 'ok':
            return True
    return False


def reply_brain(settings, secrets, switch=None):
    """The reply model the settings choose; the one place live and replay runs get it from."""
    openai = OpenAIBrain(secrets.openai_api_key, settings.reply_service_tier, lull_model=settings.agency_planner_model,
                         model=settings.openai_reply_model, laughter_enabled=settings.spontaneous_laughter_enabled)
    if settings.llm_provider == 'claude':
        return _with_fallback(ClaudeBrain(secrets.anthropic_api_key, settings.claude_reply_model), openai, secrets, switch)
    return openai


def _blocks(content):
    """OpenAI message content as Claude content blocks."""
    if isinstance(content, str):
        return [{'type': 'text', 'text': content}] if content.strip() else []
    blocks = []
    for part in content:
        if part.get('type') == 'input_image':
            media, _, data = part['image_url'].partition(';base64,')
            blocks.append({'type': 'image', 'source': {'type': 'base64', 'media_type': media.removeprefix('data:'),
                                                       'data': data}})
        elif part.get('text'):
            blocks.append({'type': 'text', 'text': part['text']})
    return blocks


def translate(payload, offered):
    """(system, messages, tools, tool_choice) for the Messages API from an OpenAI Responses payload.

    Tools and persona are the same bytes on every request and are stored for an hour; the history up to the
    newest heard line is stored for five minutes. Notes for this moment follow and are never stored.
    """
    system = [{'type': 'text', 'text': payload['instructions'], 'cache_control': {'type': 'ephemeral', 'ttl': '1h'}}]
    messages, items, stable = [], list(payload['input']), None

    def add(role, blocks, history=False):
        nonlocal stable
        if messages and messages[-1]['role'] == role and role != 'system':
            messages[-1]['content'].extend(blocks)   # One turn per speaker: tool results stay together.
        else:
            messages.append({'role': role, 'content': blocks})
        if history:
            stable = (len(messages) - 1, len(messages[-1]['content']) - 1)

    index = 0
    while index < len(items):
        item = items[index]
        role, kind = item.get('role'), item.get('type')
        if role == 'developer':
            text = item['content']
            while index + 1 < len(items) and items[index + 1].get('role') == 'developer':
                index += 1
                text += '\n\n' + items[index]['content']
            following = items[index + 1] if index + 1 < len(items) else None
            if not messages:
                system.append({'type': 'text', 'text': text})   # Constants for the run, ahead of the history.
            elif (messages[-1]['role'] == 'user' and not any(b['type'] == 'tool_result' for b in messages[-1]['content'])
                  and (following is None or following.get('role') == 'assistant')):
                messages.append({'role': 'system', 'content': text})
            else:
                add('user', [{'type': 'text', 'text': OPERATOR + text}])
        elif role in ('user', 'assistant'):
            if not messages and role == 'assistant':
                add('user', [{'type': 'text', 'text': '(Rex spoke first.)'}])
            blocks = _blocks(item['content'])
            if blocks:
                add(role, blocks, history=not any(b['type'] == 'image' for b in blocks))
        elif kind == 'function_call':
            if not messages:
                add('user', [{'type': 'text', 'text': '(Rex acted first.)'}])
            add('assistant', [{'type': 'tool_use', 'id': item['call_id'], 'name': item['name'],
                               'input': json.loads(item.get('arguments') or '{}')}], history=True)
        elif kind == 'function_call_output':
            output = item.get('output')
            add('user', [{'type': 'tool_result', 'tool_use_id': item['call_id'],
                          'content': output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)}],
                history=True)
        index += 1
    if stable is not None:
        messages[stable[0]]['content'][stable[1]]['cache_control'] = {'type': 'ephemeral'}
    tools = [{'name': t['name'], 'description': t['description'], 'input_schema': t['parameters'],
              'eager_input_streaming': True} for t in payload.get('tools', ())]
    choice = payload.get('tool_choice')
    required = False
    if not tools:
        choice = None
    elif choice == 'none' or not offered:
        choice = {'type': 'none'}
    else:
        # Claude has no way to offer a subset of the stored tools, and Sonnet 5.5 cannot be forced to call
        # one. The moment's tools are named last; the answer is checked against them when it comes back.
        required = isinstance(choice, dict) and choice.get('mode') == 'required'
        note = ('TOOLS FOR THIS TURN: ' + ', '.join(d['name'] for d in offered) + '. No other tool is available now.'
                + (' Answer with exactly one of these tool calls, not plain text.' if required else ''))
        if messages and messages[-1]['role'] == 'system':
            messages[-1]['content'] += '\n\n' + note
        elif messages and messages[-1]['role'] == 'user' and not any(b['type'] == 'tool_result' for b in messages[-1]['content']):
            messages.append({'role': 'system', 'content': note})
        else:
            add('user', [{'type': 'text', 'text': OPERATOR + note}])
        choice = {'type': 'auto', 'disable_parallel_tool_use': True}
    return system, messages, tools, choice, required


class ClaudeBrain(OpenAIBrain):
    short_prompt = False
    RETRYABLE = frozenset({
        'ClaudeConnectError', 'ClaudeConnectTimeout', 'ClaudeReadError', 'ClaudeReadTimeout', 'ClaudeWriteError',
        'ClaudeWriteTimeout', 'ClaudePoolTimeout', 'ClaudeRemoteProtocolError', 'ClaudeHTTP408', 'ClaudeHTTP409',
        'ClaudeHTTP429', 'ClaudeHTTP500', 'ClaudeHTTP502', 'ClaudeHTTP503', 'ClaudeHTTP504', 'ClaudeHTTP529',
        'ClaudeOverloaded'})

    def __init__(self, key: str, model: str = MODELS[0]):
        super().__init__(key)
        self._prefixes = None   # Claude translates the payload into its own cache blocks.
        if model not in MODELS:
            raise ValueError('UnsupportedClaudeReplyModel')
        self.capability = Capability('brain', 'Anthropic Messages', 'one main conversational generation '
                                     f'(lull decisions on {LULL_MODEL})', model, ('httpx',), ('network',))

    def _reply_tools(self, context):
        from ..semantics import reply_tools
        return reply_tools(context)

    def _prompt(self, name, text):
        """Claude's own copy of the prompt (owner, November 16): OpenAI's tuned text stays as it is in
        hosted.py, and a note claude_prompt.py does not rewrite is still the shared one."""
        own = {'persona': claude_prompt.PERSONA, 'voice_reminder': claude_prompt.VOICE_REMINDER}
        return own.get(name, claude_prompt.NOTES.get(name, text))

    def _stream_response(self, payload, snapshot, cancel, offered=None):
        model = LULL_MODEL if snapshot.context.get('trigger') in LULL_TRIGGERS else self.capability.model
        from ..addressee import guarded
        system, messages, tools, choice, required = translate(payload, offered)
        # November 20 (run b048ba2f): told twice in the copy not to, Claude still spoke its comparison when the
        # dog walked in ("...looks a lot like the earlier Max photos... I'll go with Max"). The answer after a
        # look has pictures to compare and, with no thinking first, nowhere to compare them but out loud; it
        # is spoken as it streams, so no filter can catch it. Those answers think first.
        looked = bool(snapshot.images and snapshot.continuation)
        # November 24 (run ab1cd64f): Toby's note was refused and the answer after it, spoken as it streamed, began
        # "The write failed, so I'll just reply. Say [laughs] a dog that...": with no thinking first, Claude worked
        # out aloud how to follow the "never mention it" note and then quoted the line it meant to say. The answer
        # after a refused save thinks first too.
        thinks = looked or refused_save(snapshot.continuation)
        request = {'model': model, 'max_tokens': MAX_TOKENS, 'system': system, 'messages': messages, 'stream': True,
                   'thinking': (THINKING if thinks else REPLY_THINKING)[model], 'output_config': {'effort': 'low'}}
        if tools:
            request.update(tools=tools, tool_choice=choice)
        allowed = {d['name'] for d in offered} if offered else set()
        try:
            for attempt in range(2):
                out = {}
                yield from self._round(request, snapshot, cancel, allowed, out)
                calls, texts, stop = out['calls'], out['texts'], out['stop']
                strays = [c for c in calls.values() if c['name'] not in allowed]
                if strays and guarded(snapshot.context):
                    raise ProviderFailure('UnofferedTool')  # No retry to find an action in an aside.
                if strays and attempt == 0 and stop == 'tool_use' and not out['released']:
                    # Claude sees every stored tool and now and then reaches for one the moment does not
                    # offer. Nothing has been said or done yet: it is told so and answers again, once.
                    if self.trace:
                        self.trace.emit('tool_unoffered', turn_id=snapshot.turn_id, names=[c['name'] for c in strays])
                    request['messages'] = request['messages'] + [
                        {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': c['id'], 'name': c['name'],
                                                           'input': self._parsed(c['json'])} for c in calls.values()]},
                        {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': c['id'], 'is_error': True,
                                                      'content': 'Nothing was done. That tool is not available this turn. '
                                                                 'Available now: ' + ', '.join(sorted(allowed)) + '.'}
                                                     for c in calls.values()]}]
                    continue
                said = ''.join(texts).strip()
                if (not calls and attempt == 0 and stop not in ('refusal', 'max_tokens') and not out['released'] and allowed
                        and (stop == 'tool_use' or (said and promised_without_call(said, allowed)))):
                    if self.trace:
                        self.trace.emit('reply_promised_without_call', turn_id=snapshot.turn_id, text=said[:300], stop=stop)
                    named = tools_named(said, allowed)
                    note = (WRITTEN_CALL_NOTE.format(names=' and '.join(named)) if named else
                            PROMISED_NOTE if said and promised_without_call(said, allowed) else LOST_CALL_NOTE)
                    request['messages'] = request['messages'] + [
                        {'role': 'assistant', 'content': [{'type': 'text', 'text': said or '(nothing)'}]},
                        {'role': 'user', 'content': [{'type': 'text', 'text': OPERATOR + note}]}]
                    continue
                break
            if stop in ('refusal', 'max_tokens'):
                if self.trace:
                    self.trace.emit('model_stream_error', turn_id=snapshot.turn_id, kind='stopped', code=stop)
                raise ProviderFailure('ClaudeRefusal' if stop == 'refusal' else 'ModelIncomplete')
            if calls:
                from ..semantics import ground
                if self.trace and ''.join(texts).strip():
                    self.trace.emit('reply_text_beside_tool', turn_id=snapshot.turn_id, characters=len(''.join(texts)),
                                    tools=[c['name'] for c in calls.values()])
                for call in calls.values():
                    if call['name'] not in allowed:
                        raise ProviderFailure('UnofferedTool')
                    try:
                        arguments = ground(call['name'], json.loads(call['json'] or '{}'), offered)
                    except ValueError as exc:   # Unfinished JSON, or a value the moment does not offer.
                        raise ProviderFailure(str(exc) if not isinstance(exc, json.JSONDecodeError) else 'ModelIncomplete') from None
                    yield ToolCall(call['id'], call['name'], arguments)
            elif required:
                raise ProviderFailure('ToolRequired')
            else:
                # November 19: answering without thinking first, Claude now and then writes its working-out
                # ahead of the line ("The speaker is unresolved... It's addressed to me in context.", run
                # 45da7ce9), a paragraph and a blank line before what Rex says, and all of it was spoken. Of
                # 928 replies since October 25 the three with a paragraph break were all that shape, so only
                # the last paragraph is said; the rest is kept in the log, never spoken.
                working, gap, line = ''.join(texts).strip().rpartition('\n\n')
                if gap and working.strip() and line.strip():
                    if self.trace:
                        self.trace.emit('reply_working_out_unsaid', turn_id=snapshot.turn_id, text=working.strip())
                    yield line.strip()
                else:
                    yield from texts
        except (Cancelled, ProviderFailure):
            raise
        except Exception as exc:
            raise ProviderFailure('Claude' + type(exc).__name__) from None

    def _round(self, request, snapshot, cancel, allowed, out):
        """One request and its stream. Spoken words are yielded as they arrive; the rest is left in `out`.

        Plain words with tools on offer wait for the end of the answer (November 16: considered speaking them
        as they come; most lines are one sentence, so it would gain about 0.2 s, and with no thinking first a
        short "Let me look." before a tool would be heard and the look dropped as a broken turn)."""
        from ..tool_text import STREAMED_FIELDS, TextField
        model = request['model']
        deadline = time.monotonic() + 200
        usage, stop, complete = {}, None, False
        texts, calls, spoken = [], {}, {}
        out.update(calls=calls, texts=texts, stop=None, released=False)
        with self.client.stream('POST', URL, json=request, headers={
                'x-api-key': self.key, 'anthropic-version': API_VERSION, 'content-type': 'application/json'}) as response:
            if response.status_code != 200:
                raise ProviderFailure(self._refused(response))
            for line in response.iter_lines():
                cancel.check()
                if time.monotonic() > deadline:
                    raise ProviderFailure('ModelDeadline')
                if not line.startswith('data:'):
                    continue
                event = json.loads(line[5:].strip())
                kind = event.get('type')
                if kind == 'message_start':
                    usage.update(event.get('message', {}).get('usage') or {})
                elif kind == 'content_block_start' and event['content_block'].get('type') == 'tool_use':
                    block = event['content_block']
                    if len(calls) >= 4:
                        raise ProviderFailure('ToolCallLimit')
                    calls[event['index']] = {'id': block['id'], 'name': block['name'], 'json': ''}
                    if snapshot.stream_tool_text and block['name'] in STREAMED_FIELDS and block['name'] in allowed:
                        spoken[event['index']] = TextField(STREAMED_FIELDS[block['name']])
                elif kind == 'content_block_delta':
                    delta = event['delta']
                    if delta.get('type') == 'text_delta':
                        if snapshot.tools_enabled:
                            texts.append(delta['text'])   # Words beside a tool call are never said.
                            if sum(map(len, texts)) > 4000:
                                raise ProviderFailure('UnphasedReplyLengthLimit')
                        else:
                            paused = time.monotonic()
                            out['released'] = True
                            yield delta['text']
                            deadline += time.monotonic() - paused
                    elif delta.get('type') == 'input_json_delta' and event['index'] in calls:
                        call = calls[event['index']]
                        call['json'] += delta.get('partial_json', '')
                        if len(call['json']) > 8000:
                            raise ProviderFailure('ToolCallLimit')
                        field = spoken.get(event['index'])
                        if field is not None:
                            words = field.feed(delta.get('partial_json', ''))
                            finished = field.state == 'done'
                            if words or finished:
                                paused = time.monotonic()
                                out['released'] = True
                                yield ToolText(call['id'], call['name'], words, finished)
                                deadline += time.monotonic() - paused
                            if finished:
                                del spoken[event['index']]
                elif kind == 'message_delta':
                    stop = event.get('delta', {}).get('stop_reason') or stop
                    usage.update(event.get('usage') or {})
                elif kind == 'message_stop':
                    complete = True
                elif kind == 'error':
                    code = str((event.get('error') or {}).get('type'))[:80]
                    if self.trace:
                        self.trace.emit('model_stream_error', turn_id=snapshot.turn_id, kind=kind, code=code)
                    raise ProviderFailure('ClaudeOverloaded' if code == 'overloaded_error' else
                                          'ClaudeCreditExhausted' if code == 'billing_error' else 'ModelIncomplete')
        if not complete:
            raise ProviderFailure('ModelStreamTruncated')
        read, write = usage.get('cache_read_input_tokens') or 0, usage.get('cache_creation_input_tokens') or 0
        if self.trace:
            self.trace.emit('model_usage', model=model, turn_id=snapshot.turn_id,
                            input_tokens=(usage.get('input_tokens') or 0) + read + write, cached_tokens=read,
                            cache_write_tokens=write, output_tokens=usage.get('output_tokens') or 0)
        out['stop'] = stop

    @staticmethod
    def _parsed(text):
        try:
            value = json.loads(text or '{}')
        except ValueError:
            return {}
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _refused(response) -> str:
        """The failure a refused request stands for. Out of credit is not retried; Rex says a saved line."""
        try:
            error = json.loads(response.read() or b'{}').get('error') or {}
        except Exception:
            error = {}
        if (response.status_code == 402 or error.get('type') == 'billing_error'
                or 'credit balance' in str(error.get('message', '')).lower()):
            return 'ClaudeCreditExhausted'
        return f'ClaudeHTTP{response.status_code}'


# The helpers beside the conversation. Each asks for one JSON answer in a fixed shape; none speaks or saves.
HELPER_MODEL, LOOK_MODEL = MODELS[0], MODELS[1]   # Looks happen while he rolls: the quick model.
_LIMITS = {'minimum': 'at least {}', 'maximum': 'at most {}', 'minLength': 'at least {} characters',
           'maxLength': 'at most {} characters', 'minItems': 'at least {} items', 'maxItems': 'at most {} items'}


def plain(schema):
    """The schema without the size limits Claude's fixed-shape answers refuse, each kept as a written note.
    Whoever receives the answer still checks it (the plan owner, news.stories, the drive owner)."""
    if isinstance(schema, list):
        return [plain(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {key: plain(value) for key, value in schema.items() if key not in _LIMITS}
    notes = [_LIMITS[key].format(schema[key]) for key in _LIMITS if key in schema and not isinstance(schema[key], dict)]
    if notes and 'type' in schema:
        out['description'] = '; '.join(filter(None, [schema.get('description'), *notes]))
    return out


def _json_answer(text, failure):
    try:
        value = json.loads(text)
    except ValueError:
        raise ProviderFailure(failure) from None
    if not isinstance(value, dict):
        raise ProviderFailure(failure)
    return value


def _post(client, key, request, seconds):
    """One whole (unstreamed) answer; the body, or the failure it stands for."""
    import httpx
    try:
        response = client.post(URL, json=request, timeout=httpx.Timeout(seconds, connect=5), headers={
            'x-api-key': key, 'anthropic-version': API_VERSION, 'content-type': 'application/json'})
    except httpx.HTTPError as exc:
        raise ProviderFailure('Claude' + type(exc).__name__) from None
    if response.status_code != 200:
        raise ProviderFailure(ClaudeBrain._refused(response))
    return response.json()


class ClaudeAgencyPlanner(ClaudeBrain):
    """Private narrative/planning only; no output executor, personal-fact writes or retries.
    One streamed JSON plan in a fixed shape, cancellable while it arrives."""

    def __init__(self, key, model=HELPER_MODEL):
        super().__init__(key, model)
        self.capability = Capability('agency_planner', 'Anthropic Messages',
            'persisted evidence-grounded character narrative and activity plan', model,
            ('httpx',), ('network; only at idle plan creation/revision',), required=False)

    def plan(self, facts, cancel, images=()):
        from ..agency import plan_schema
        from ..contracts import Snapshot
        if self.client is None: raise ProviderFailure('AgencyPlannerNotStarted')
        snapshot = Snapshot('agency', facts['request_id'], facts['revision'], ())
        model = self.capability.model
        request = {'model': model, 'max_tokens': 8000, 'stream': True, 'thinking': THINKING[model],
                   'system': [{'type': 'text', 'text': claude_prompt.CHARACTER + '\n' + claude_prompt.PLANNER_INSTRUCTIONS,
                               'cache_control': {'type': 'ephemeral'}}],
                   'messages': [{'role': 'user', 'content': _blocks(planner_content(facts, images))}],
                   'output_config': {'effort': 'medium', 'format': {'type': 'json_schema', 'schema': plain(plan_schema())}}}
        out = {}
        try:
            text = ''.join(self._round(request, snapshot, cancel, set(), out))
        except (Cancelled, ProviderFailure):
            raise
        except Exception as exc:
            raise ProviderFailure('Claude' + type(exc).__name__) from None
        if out['stop'] != 'end_turn':
            raise ProviderFailure('AgencyPlanMissing')
        return _json_answer(text, 'AgencyPlanMissing')


class ClaudeReflector(ClaudeBrain):
    """The daily reflection on Claude (reflection.py): one JSON answer in a fixed shape; never speaks or saves."""

    def __init__(self, key, model=HELPER_MODEL):
        super().__init__(key, model)
        self.capability = Capability('reflection', 'Anthropic Messages',
            'daily review of saved conversation: proposals for his tastes and rapport', model,
            ('httpx',), ('network; at most one call a day, at live shutdown',), required=False)

    def reflect(self, facts, cancel):
        from ..contracts import Snapshot
        from ..reflection import CLAUDE_OUTPUT_TOKENS, INSTRUCTIONS, schema_for
        if self.client is None: raise ProviderFailure('ReflectorNotStarted')
        snapshot = Snapshot('reflection', 'reflection', 0, ())
        model = self.capability.model
        request = {'model': model, 'max_tokens': CLAUDE_OUTPUT_TOKENS, 'stream': True, 'thinking': THINKING[model],
                   'system': [{'type': 'text', 'text': claude_prompt.CHARACTER + '\n' + INSTRUCTIONS}],
                   'messages': [{'role': 'user', 'content': _blocks(facts)}],
                   'output_config': {'effort': 'medium', 'format': {'type': 'json_schema', 'schema': plain(schema_for(facts))}}}
        out = {}
        try:
            text = ''.join(self._round(request, snapshot, cancel, set(), out))
        except (Cancelled, ProviderFailure):
            raise
        except Exception as exc:
            raise ProviderFailure('Claude' + type(exc).__name__) from None
        if out['stop'] != 'end_turn':
            raise ProviderFailure('ReflectionMissing')
        return _json_answer(text, 'ReflectionMissing')


class ClaudeVisualLocator(OpenAIVisualLocator):
    """The drive owner's bounded looks (where a thing is, which floor is open) answered by a Claude model."""

    def __init__(self, key: str, model: str = LOOK_MODEL):
        super().__init__(key, model)
        self.capability = Capability('visual_locator', 'Anthropic Messages',
                                     'locate described things and open floor for the drive base',
                                     model, ('httpx',), ('network',), required=False)

    def _ask(self, instructions, name, schema, text, image, cancel, more=()):
        if not self.available():
            raise ProviderFailure('VisualLocatorUnavailable')
        self.calls += 1
        model = self.capability.model
        request = {'model': model, 'max_tokens': 1500, 'system': instructions, 'thinking': THINKING[model],
                   'output_config': {'format': {'type': 'json_schema', 'schema': plain(schema)}},
                   'messages': [{'role': 'user', 'content': _blocks([
                       {'type': 'input_text', 'text': text},
                       *({'type': 'input_image', 'image_url': i.data_url} for i in (image, *more))])}]}
        cancel.check()
        body = _post(self.client, self.key, request, 20)
        cancel.check()
        answer = ''.join(b.get('text', '') for b in body.get('content', []) if b.get('type') == 'text')
        if body.get('stop_reason') != 'end_turn':
            raise ProviderFailure('LocatorResultMalformed')
        return _json_answer(answer, 'LocatorResultMalformed'), body.get('usage', {})


class ClaudeNewsSearch(HTTPProvider):
    """One hosted web search returning structured JSON plus the pages actually searched.

    The public-observation worker's searches (once a day, plus budgeted interest topics) and, with
    its own capability, web_search.WebSearch's lookups for a person's question (owner, November 28).
    It neither speaks nor saves anything; news.stories() or web_search.grounded() validates the answer.
    """
    # The plain search. On November 10 the newer filtering one (web_search_20260209) returned 1 and 2 of the 5
    # daily stories asked for, twice; this returned all 5, sooner, on the same request.
    SEARCH = {'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 6}

    def __init__(self, key: str, model: str = HELPER_MODEL, capability: Capability | None = None,
                 timeout: float = 180, max_uses: int = 6, effort: str = 'medium'):
        super().__init__()
        self.key, self.trace, self.timeout, self.effort = key, None, timeout, effort
        self.tool = {**self.SEARCH, 'max_uses': max_uses}
        self.capability = capability or Capability('news_search', 'Anthropic Messages web_search',
                                     'daily searched stories and interest news', model, ('httpx',),
                                     ('network; at most a few searches a day',), required=False)

    def search(self, prompt: str, schema: dict | None = None, name: str = 'stories') -> tuple[dict, list[str], dict]:
        from ..news import STORY_SCHEMA
        if self.client is None:
            raise ProviderFailure('NewsSearchNotStarted')
        model = self.capability.model
        request = {'model': model, 'max_tokens': 8000, 'thinking': THINKING[model], 'tools': [self.tool],
                   'output_config': {'effort': self.effort,
                                     'format': {'type': 'json_schema', 'schema': plain(schema or STORY_SCHEMA)}},
                   'messages': [{'role': 'user', 'content': prompt}]}
        sources, usage, searches, answer = [], {}, 0, ''
        for _ in range(4):   # A long search pauses and is resumed as it stands.
            body = _post(self.client, self.key, request, self.timeout)
            content = body.get('content') or []
            for block in content:
                if block.get('type') == 'web_search_tool_result' and isinstance(block.get('content'), list):
                    sources += [r['url'] for r in block['content'] if isinstance(r, dict) and r.get('url')]
            for name, value in (body.get('usage') or {}).items():
                if isinstance(value, int):
                    usage[name] = usage.get(name, 0) + value
            searches += ((body.get('usage') or {}).get('server_tool_use') or {}).get('web_search_requests') or 0
            if body.get('stop_reason') != 'pause_turn':
                # The stories are the text after the last search; anything before it is working notes.
                last = max((i for i, b in enumerate(content) if b.get('type') != 'text'), default=-1)
                answer = ''.join(b.get('text', '') for b in content[last + 1:])
                break
            request['messages'] = [request['messages'][0], {'role': 'assistant', 'content': content}]
        if body.get('stop_reason') != 'end_turn':
            raise ProviderFailure('NewsSearchResultMalformed')
        return _json_answer(answer, 'NewsSearchResultMalformed'), sources, {**usage, 'web_search_calls': searches}


def agency_planner(settings, secrets, switch=None):
    from .hosted import OpenAIAgencyPlanner
    openai = OpenAIAgencyPlanner(secrets.openai_api_key, settings.agency_planner_model)
    if settings.llm_provider == 'claude':
        return _with_fallback(ClaudeAgencyPlanner(secrets.anthropic_api_key), openai, secrets, switch)
    return openai


def reflector(settings, secrets):
    """The daily reflection's model: the planner's, whichever service runs Rex. No fallback to the other
    service: its allowance is counted at one model's rates."""
    if settings.llm_provider == 'claude':
        return ClaudeReflector(secrets.anthropic_api_key)
    from .hosted import OpenAIReflector
    return OpenAIReflector(secrets.openai_api_key, settings.agency_planner_model)


def news_search(settings, secrets, switch=None):
    from .hosted import OpenAINewsSearch
    openai = OpenAINewsSearch(secrets.openai_api_key)
    if settings.llm_provider == 'claude':
        return _with_fallback(ClaudeNewsSearch(secrets.anthropic_api_key), openai, secrets, switch)
    return openai


def web_search(settings, secrets, switch=None):
    """The search behind search_web (owner, November 28): one question, a few seconds, while he waits."""
    from .hosted import OpenAINewsSearch
    from ..web_search import TIMEOUT_SECONDS, capability
    openai = OpenAINewsSearch(secrets.openai_api_key, capability=capability('gpt-6-luna'),
                              timeout=TIMEOUT_SECONDS, reasoning_effort='low', always_search=True)
    if settings.llm_provider == 'claude':
        claude = ClaudeNewsSearch(secrets.anthropic_api_key, capability=capability(HELPER_MODEL),
                                  timeout=TIMEOUT_SECONDS, max_uses=3, effort='low')
        return _with_fallback(claude, openai, secrets, switch)
    return openai


def visual_locator(settings, secrets, switch=None):
    openai = OpenAIVisualLocator(secrets.openai_api_key)
    if settings.llm_provider == 'claude':
        return _with_fallback(ClaudeVisualLocator(secrets.anthropic_api_key), openai, secrets, switch)
    return openai


# Owner, November 10: the Claude credit comes with his Max plan, so it is used first; when it runs out
# everything moves to the prepaid OpenAI balance and Rex says so once, with a saved line.
SWITCHED = 'ClaudeCreditSwitchedToOpenAI'   # The saved line's key in session.CREDIT_LINES.


class ModelSwitch:
    """Shared by every Claude model of a run: once one finds the credit gone, all of them use OpenAI."""

    def __init__(self):
        self.lock = threading.Lock()
        self.on_openai = False
        self.notice_owed = False
        self.trace = None

    def flip(self, capability):
        with self.lock:
            if self.on_openai:
                return
            self.on_openai = self.notice_owed = True
        if self.trace:
            self.trace.emit('model_provider_switched', reason='ClaudeCreditExhausted', found_by=capability,
                            to='openai')


def _with_fallback(claude, openai, secrets, switch):
    if switch is None or not secrets.openai_api_key.strip():
        return claude   # No prepaid OpenAI balance to move to: out of credit stays a saved line.
    return CreditFallback(claude, openai, switch)


class CreditFallback:
    """A Claude model with its OpenAI counterpart behind it.

    Calls go to Claude until the credit is gone, then to OpenAI for the rest of the run (a restart tries
    Claude again). A reply that had not said anything yet is asked again of OpenAI, so the person still
    gets an answer; one cut off after words were heard is not repeated. Both are started and closed."""

    def __init__(self, claude, openai, switch):
        object.__setattr__(self, '_pair', (claude, openai))
        object.__setattr__(self, 'switch', switch)

    @property
    def current(self):
        return self._pair[1] if self.switch.on_openai else self._pair[0]

    @property
    def capability(self):
        return self.current.capability

    def __getattr__(self, name):
        value = getattr(self.current, name)
        if name in ('reply', 'plan', 'locate', 'route', 'search', 'describe'):
            return self._guarded(name)
        return value

    def __setattr__(self, name, value):
        if name == 'trace':
            self.switch.trace = value
        for provider in self._pair:
            setattr(provider, name, value)

    def start(self):
        for provider in self._pair:
            provider.start()

    def cancel(self):
        for provider in self._pair:
            provider.cancel()

    def close(self):
        for provider in self._pair:
            provider.close()

    def _guarded(self, name):
        claude, openai = self._pair
        if self.switch.on_openai:
            return getattr(openai, name)
        if name == 'reply':
            return self._reply
        def call(*args, **kwargs):
            try:
                return getattr(claude, name)(*args, **kwargs)
            except ProviderFailure as exc:
                if str(exc) != 'ClaudeCreditExhausted':
                    raise
            self.switch.flip(claude.capability.name)
            return getattr(openai, name)(*args, **kwargs)
        return call

    def _reply(self, snapshot, cancel):
        claude, openai = self._pair
        released = False
        try:
            for item in claude.reply(snapshot, cancel):
                released = True
                yield item
            return
        except ProviderFailure as exc:
            if str(exc) != 'ClaudeCreditExhausted':
                raise
        self.switch.flip(claude.capability.name)
        if released:
            raise ProviderFailure(SWITCHED)   # Words were heard; the next turn starts on OpenAI.
        yield from openai.reply(snapshot, cancel)
