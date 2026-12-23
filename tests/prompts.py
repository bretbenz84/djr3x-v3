"""Reads an OpenAI reply request without its cache marks: the persona as `instructions`, plain text rows after it."""


def plain(payload):
    def text(row):
        content = row.get('content')
        if isinstance(content, list) and len(content) == 1 and 'prompt_cache_breakpoint' in content[0]:
            return {**row, 'content': content[0]['text']}
        return row
    persona, *rows = payload['input']
    return {**payload, 'instructions': persona['content'][0]['text'], 'input': [text(r) for r in rows]}
