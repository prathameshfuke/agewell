"""Sarvam key rotation and the assistant's fallback chain, with Sarvam, Groq and Bhashini stubbed.
Run: python test_assistant.py"""
import os
from types import SimpleNamespace

os.environ['SARVAM_API_KEYS'] = 'key-a, key-b'
os.environ['SARVAM_FEATURES'] = 'stt,chat,tts'

from services import assistant, sarvam  # noqa: E402


class FakeResponse:
    def __init__(self, status, body=None):
        self.status_code, self.ok, self._body = status, 200 <= status < 300, body or {}

    def json(self):
        return self._body


calls = []


def fake_post(script):
    """script: key -> status code. Records which key each call used."""
    def post(url, headers=None, **_):
        key = headers['api-subscription-key']
        calls.append(key)
        return FakeResponse(script[key], {'choices': [{'message': {'content': '{"reply":"hi","remember":null}'}}],
                                          'audios': ['UklGRg=='], 'transcript': 'namaste', 'language_code': 'hi-IN'})
    return post


def reset():
    sarvam._resting.clear()
    calls.clear()


# 1. Out-of-credits key rests and the next key answers.
reset()
sarvam.requests.post = fake_post({'key-a': 402, 'key-b': 200})
assert sarvam.chat([{'role': 'user', 'content': 'x'}]) == '{"reply":"hi","remember":null}'
assert calls == ['key-a', 'key-b'], calls
calls.clear()
sarvam.chat([{'role': 'user', 'content': 'x'}])
assert calls == ['key-b'], f'resting key-a must be skipped: {calls}'

# 2. Every key exhausted -> Sarvam is skipped and Groq / Bhashini / browser take over.
reset()
sarvam.requests.post = fake_post({'key-a': 429, 'key-b': 403})
groq_reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"reply":"groq","remember":null}'))])
fake_groq = SimpleNamespace(
    chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_: groq_reply)),
    audio=SimpleNamespace(transcriptions=SimpleNamespace(create=lambda **_: SimpleNamespace(text='from whisper'))))
assistant.groq_client = lambda: fake_groq
assert assistant._chat([{'role': 'user', 'content': 'x'}]) == ('{"reply":"groq","remember":null}', 'groq')
assert not sarvam.enabled('chat'), 'all keys resting'
calls.clear()
assert assistant.transcribe(b'audio', 'a.webm', 'audio/webm') == ('from whisper', '', 'groq')
assert calls == [], 'no Sarvam call while every key rests'
assistant.bhashini.text_to_speech = lambda text, lang: {'audio_base64': 'BHASHINI'}
assert assistant.speak('hello', 'hi-IN') == ('BHASHINI', 'bhashini')
assistant.bhashini.text_to_speech = lambda text, lang: None
assert assistant.speak('hello', 'hi-IN') == (None, 'browser')

# 3. A server error is not the key's fault: fall back without resting the key.
reset()
sarvam.requests.post = fake_post({'key-a': 500, 'key-b': 200})
assert assistant._chat([{'role': 'user', 'content': 'x'}])[1] == 'groq'
assert sarvam.enabled('chat') and calls == ['key-a']

# 4. SARVAM_FEATURES limits spending: tts only.
reset()
os.environ['SARVAM_FEATURES'] = 'tts'
sarvam.requests.post = fake_post({'key-a': 200, 'key-b': 200})
assert assistant._chat([{'role': 'user', 'content': 'x'}])[1] == 'groq'
assert assistant.speak('hello', 'hi-IN') == ('UklGRg==', 'sarvam')
assert calls == ['key-a']

# 5. Nothing usable at all -> clear failure the route turns into a 503.
reset()
assistant.groq_client = lambda: None
os.environ['SARVAM_FEATURES'] = 'stt'
sarvam.requests.post = fake_post({'key-a': 402, 'key-b': 402})
try:
    assistant.transcribe(b'audio', 'a.webm', 'audio/webm')
    raise AssertionError('expected RuntimeError')
except RuntimeError:
    pass

print('assistant fallback checks passed')


# 6. Route end to end (auth off in local dev, Supabase and providers stubbed).
class FakeTable:
    def __init__(self, store, name):
        self.store, self.name = store, name

    def __getattr__(self, _):  # select / eq / order / limit chain
        return lambda *a, **k: self

    def insert(self, row):
        self.store.setdefault('inserted', []).append((self.name, row))
        return self

    def execute(self):
        rows = {'memories': [{'category': 'person', 'content': 'Rohan is my grandson'}],
                'medications': [{'name': 'Metformin', 'dosage': '500', 'dosage_unit': 'mg', 'schedule_times': ['08:00']}],
                'profiles': [{'full_name': 'Kamla Devi'}]}
        return SimpleNamespace(data=rows.get(self.name, []))


store = {}
fake_db = SimpleNamespace(table=lambda name: FakeTable(store, name))
seen = {}


def fake_chat(messages):
    seen['system'] = messages[0]['content']
    seen['last'] = messages[-1]['content']
    return '{"reply":"ठीक है, याद रखूँगी।","remember":{"category":"place","content":"Glasses are on the bedside table"}}', 'groq'


import auth  # noqa: E402
import app as flask_app  # noqa: E402
from routes import assistant_routes  # noqa: E402

uid, elder = 'aaaaaaaa-0000-0000-0000-aaaaaaaaaaaa', 'bbbbbbbb-0000-0000-0000-bbbbbbbbbbbb'
auth.SUPABASE_URL, auth.SERVICE_KEY = 'https://x.supabase.co', 'k'
auth.user_from_token = lambda t: uid if t == 'good' else None
auth.can_access = lambda caller, target: caller == target or target == elder  # uid is a caregiver of elder
auth.db_rate_limit = lambda *a, **k: None

assistant_routes.get_supabase_client = lambda: fake_db
assistant._chat = fake_chat
SPEAK = assistant.speak
assistant.speak = lambda text, lang: ('WAV64', 'sarvam')
assistant.transcribe = lambda data, name, mime: ('मेरा चश्मा कहाँ है', 'hi-IN', 'sarvam')
client = flask_app.app.test_client()
web = SimpleNamespace(post=lambda path, **kw: client.post(path, headers={'Authorization': 'Bearer good'}, **kw))

r = web.post('/api/assistant/ask', json={'user_id': uid, 'text': 'remember my glasses are on the bedside table',
                                          'language': 'hi-IN', 'history': [{'role': 'system', 'content': 'x'}]})
assert r.status_code == 200, r.get_json()
body = r.get_json()
assert body['saved_memory'] == {'category': 'place', 'content': 'Glasses are on the bedside table'}
assert body['audio_base64'] == 'WAV64' and body['providers'] == {'stt': None, 'chat': 'groq', 'tts': 'sarvam'}
assert ('memories', {'elder_id': uid, 'created_by': uid, 'source': 'assistant', 'category': 'place',
                     'content': 'Glasses are on the bedside table'}) in store['inserted']
assert 'Rohan is my grandson' in seen['system'] and 'Metformin' in seen['system'] and 'Kamla' in seen['system']

import io  # noqa: E402
r = web.post('/api/assistant/ask', data={'user_id': uid, 'language': 'en-IN',
                                         'audio': (io.BytesIO(b'opus-bytes'), 'speech.webm', 'audio/webm')},
             content_type='multipart/form-data')
assert r.status_code == 200 and r.get_json()['transcript'] == 'मेरा चश्मा कहाँ है'
assert r.get_json()['language'] == 'hi-IN', 'detected language wins over the UI language'

r = web.post('/api/assistant/ask', json={'user_id': uid, 'text': '   '})
assert r.status_code == 400
r = web.post('/api/assistant/ask', data={'user_id': uid, 'audio': (io.BytesIO(b'x' * (5 * 1024 * 1024 + 1)), 'a.webm')},
             content_type='multipart/form-data')
assert r.status_code in (400, 413)

r = web.post('/api/assistant/ask', json={'user_id': elder, 'text': 'hi'})
assert r.status_code == 403, 'a caregiver cannot talk as the elder'
r = client.post('/api/assistant/ask', json={'user_id': uid, 'text': 'hi'})
assert r.status_code == 401, 'no token'

# 7. Cache: the second identical TTS / chat request costs nothing.
from services import ai_cache  # noqa: E402
mem = {}
ai_cache.get = lambda kind, parts: mem.get(ai_cache.key(kind, parts))
ai_cache.put = lambda kind, parts, value, ttl: mem.__setitem__(ai_cache.key(kind, parts), value)
paid = []
assistant._speak_uncached = lambda text, lang: (paid.append(text) or 'AUDIO', 'sarvam')
assistant.speak = SPEAK
assert assistant.speak('नमस्ते', 'hi-IN') == ('AUDIO', 'sarvam')
assert assistant.speak('नमस्ते', 'hi-IN') == ('AUDIO', 'cache') and paid == ['नमस्ते']
assert assistant.speak('नमस्ते', 'en-IN')[1] == 'sarvam', 'language is part of the key'

chat_calls = []
assistant._chat = lambda messages: (chat_calls.append(1) or '{"reply":"Rohan is your grandson.","remember":null}', 'sarvam')
first = web.post('/api/assistant/ask', json={'user_id': uid, 'text': 'who is rohan', 'language': 'en-IN'}).get_json()
again = web.post('/api/assistant/ask', json={'user_id': uid, 'text': 'who is rohan', 'language': 'en-IN'}).get_json()
assert first['providers']['chat'] == 'sarvam' and again['providers']['chat'] == 'cache' and len(chat_calls) == 1
assert again['reply'] == 'Rohan is your grandson.'
assistant._chat = lambda messages: (chat_calls.append(1) or '{"reply":"ok","remember":{"category":"note","content":"x"}}', 'sarvam')
web.post('/api/assistant/ask', json={'user_id': uid, 'text': 'remember x', 'language': 'en-IN'})
web.post('/api/assistant/ask', json={'user_id': uid, 'text': 'remember x', 'language': 'en-IN'})
assert len(chat_calls) == 3, 'replies that save a memory are never cached'


# 8. No AI left at all: still a friendly 200, never an error.
def no_chat(messages):
    raise RuntimeError('chat unavailable')


assistant._chat = no_chat
store.clear()
r = web.post('/api/assistant/ask', json={'user_id': uid, 'text': 'who is Rohan', 'language': 'en-IN'})
assert r.status_code == 200 and r.get_json()['providers']['chat'] == 'basic' and 'Rohan' in r.get_json()['reply']
r = web.post('/api/assistant/ask', json={'user_id': uid, 'text': 'remember that the plumber comes on Friday', 'language': 'en-IN'})
assert r.get_json()['saved_memory'] == {'category': 'note', 'content': 'the plumber comes on Friday'}
assert ('memories', {'elder_id': uid, 'created_by': uid, 'source': 'assistant', 'category': 'note',
                     'content': 'the plumber comes on Friday'}) in store['inserted']


def no_stt(*_):
    raise RuntimeError('speech to text unavailable')


assistant.transcribe = no_stt
r = web.post('/api/assistant/ask', data={'user_id': uid, 'language': 'hi-IN',
                                         'audio': (io.BytesIO(b'opus'), 'speech.webm', 'audio/webm')},
             content_type='multipart/form-data')
assert r.status_code == 200 and r.get_json()['needs_text'] and 'लिखकर' in r.get_json()['reply']

assistant.transcribe = lambda *_: ('मुझे चक्कर आ रहे हैं', 'hi-IN', 'sarvam')
r = web.post('/api/assistant/transcribe', data={'audio': (io.BytesIO(b'opus'), 'speech.webm', 'audio/webm')},
             content_type='multipart/form-data')
assert r.status_code == 200 and r.get_json()['text'] == 'मुझे चक्कर आ रहे हैं'

print('assistant route checks passed')

from services.groq_service import _infer_urgency  # noqa: E402
qa = lambda question, answer: {'question': question, 'answer': answer}
assert _infer_urgency('headache', [qa('Do you have chest pain?', 'no')], '') == 'ROUTINE'  # a "no" is not a symptom
assert _infer_urgency('headache', [qa('Do you have chest pain?', 'yes')], '') == 'GO_NOW'
assert _infer_urgency('I cannot breathe', [], '') == 'GO_NOW'
print('urgency checks passed')
