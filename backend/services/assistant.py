"""Voice assistant: answers from the elder's memory bank and medicine list, and saves new memories.

Each step tries Sarvam first, then a fallback, so running out of Sarvam credits never breaks the assistant:
  speech to text  Sarvam Saaras  -> Groq Whisper     (the browser's own recognition runs before both)
  reply           Sarvam 105B    -> Groq chat model
  voice           Sarvam Bulbul  -> Bhashini         -> none (the browser reads the reply aloud)
"""
import json
import logging
import os

from services import sarvam
from services import tts as bhashini
from services.groq_service import MODEL as GROQ_MODEL, _get_client as groq_client

logger = logging.getLogger(__name__)

CATEGORIES = ('person', 'place', 'routine', 'health', 'story', 'note')
LANGUAGE_NAMES = {'hi-IN': 'Hindi', 'en-IN': 'English', 'bn-IN': 'Bengali', 'gu-IN': 'Gujarati', 'kn-IN': 'Kannada',
                  'ml-IN': 'Malayalam', 'mr-IN': 'Marathi', 'od-IN': 'Odia', 'pa-IN': 'Punjabi', 'ta-IN': 'Tamil',
                  'te-IN': 'Telugu'}
GROQ_WHISPER = os.getenv('GROQ_WHISPER_MODEL', 'whisper-large-v3')

SYSTEM = """You are AgeWell's voice companion for an older person in India{name_part}. Speak like a kind, patient family member.
Reply in {language}, in 1 to 3 short spoken sentences. No markdown, no lists, no emojis.

Memory bank (facts the user and their family saved, newest first):
{memories}

Today's medicines:
{medicines}

Rules:
- For questions about people, places, where things are kept or routines, use only the memory bank. If the answer is not there, say you do not know yet and offer to remember it.
- Never diagnose and never suggest starting, stopping or changing a medicine or dose. For medicine doubts, say to ask their doctor or family.
- If they mention a fall, chest pain, trouble breathing, a lot of pain or feeling very unwell, tell them to press the red Emergency button or call 112 now.
- When they ask you to remember something, or tell you a lasting personal fact (a person's name or relation, where something is kept, a routine), save it.

Answer with only this JSON object:
{{"reply": "what you say to them", "remember": null}}
or, to save a fact:
{{"reply": "...", "remember": {{"category": "person|place|routine|health|story|note", "content": "the fact as one short sentence"}}}}"""


def transcribe(audio, filename, mimetype):
    """(transcript, language_code, provider). Raises RuntimeError when every provider failed."""
    if sarvam.enabled('stt'):
        try:
            text, language = sarvam.transcribe(audio, filename, mimetype)
            return text, language, 'sarvam'
        except sarvam.SarvamError as exc:
            logger.warning('Sarvam STT failed (%s); trying Groq', exc)
    client = groq_client()
    if client:
        try:
            result = client.audio.transcriptions.create(file=(filename, audio), model=GROQ_WHISPER)
            return (result.text or '').strip(), '', 'groq'
        except Exception as exc:
            logger.warning('Groq STT failed: %s', type(exc).__name__)
    raise RuntimeError('speech to text unavailable')


def _chat(messages):
    if sarvam.enabled('chat'):
        try:
            return sarvam.chat(messages), 'sarvam'
        except sarvam.SarvamError as exc:
            logger.warning('Sarvam chat failed (%s); trying Groq', exc)
    client = groq_client()
    if client:
        try:
            response = client.chat.completions.create(
                model=GROQ_MODEL, messages=messages, max_tokens=700, temperature=0.3,
                response_format={'type': 'json_object'}, reasoning_effort='low')
            return (response.choices[0].message.content or '').strip(), 'groq'
        except Exception as exc:
            logger.warning('Groq chat failed: %s', type(exc).__name__)
    raise RuntimeError('chat unavailable')


def speak(text, language):
    """(base64 WAV or None, provider)."""
    if sarvam.enabled('tts'):
        try:
            return sarvam.speak(text, language), 'sarvam'
        except sarvam.SarvamError as exc:
            logger.warning('Sarvam TTS failed (%s); trying Bhashini', exc)
    audio = bhashini.text_to_speech(text, language)
    return (audio['audio_base64'], 'bhashini') if audio else (None, 'browser')


def parse_reply(raw):
    """{'reply', 'remember'} from the model output; plain text becomes the reply."""
    cleaned = (raw or '').replace('```json', '').replace('```', '').strip()
    start, end = cleaned.find('{'), cleaned.rfind('}')
    try:
        data = json.loads(cleaned[start:end + 1]) if start != -1 and end > start else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return {'reply': cleaned[:600], 'remember': None}
    reply = str(data.get('reply') or '').strip()[:600]
    memory = data.get('remember')
    if isinstance(memory, dict):
        content = ' '.join(str(memory.get('content') or '').split())[:300]
        category = memory.get('category') if memory.get('category') in CATEGORIES else 'note'
        memory = {'category': category, 'content': content} if content else None
    else:
        memory = None
    return {'reply': reply, 'remember': memory}


def _context(client, elder_id):
    profile = (client.table('profiles').select('full_name').eq('id', elder_id).limit(1).execute().data or [{}])[0]
    memories = client.table('memories').select('category, content').eq('elder_id', elder_id) \
        .order('created_at', desc=True).limit(80).execute().data or []
    meds = client.table('medications').select('name, dosage, dosage_unit, schedule_times') \
        .eq('user_id', elder_id).eq('is_active', True).execute().data or []
    memory_text = '\n'.join(f"- ({m['category']}) {m['content']}" for m in memories) or '(empty)'
    med_text = '\n'.join(
        f"- {m['name']} {m.get('dosage') or ''}{m.get('dosage_unit') or ''} at {', '.join(m.get('schedule_times') or [])}"
        for m in meds) or '(none)'
    first_name = (profile.get('full_name') or '').split(' ')[0]
    return first_name, memory_text, med_text


def answer(client, elder_id, text, language, history):
    """Run one turn. Returns {'reply', 'saved_memory', 'chat_provider'}."""
    first_name, memory_text, med_text = _context(client, elder_id)
    system = SYSTEM.format(name_part=f' named {first_name}' if first_name else '',
                           language=LANGUAGE_NAMES.get(language, 'Hindi'), memories=memory_text, medicines=med_text)
    messages = [{'role': 'system', 'content': system}, *history, {'role': 'user', 'content': text}]
    raw, provider = _chat(messages)
    parsed = parse_reply(raw)
    saved = None
    if parsed['remember']:
        client.table('memories').insert({'elder_id': elder_id, 'created_by': elder_id, 'source': 'assistant',
                                         **parsed['remember']}).execute()
        saved = parsed['remember']
    reply = parsed['reply'] or ('मैं समझ नहीं पाई, फिर से बोलिए।' if language == 'hi-IN' else 'Sorry, I did not catch that. Please say it again.')
    return {'reply': reply, 'saved_memory': saved, 'chat_provider': provider}


if __name__ == '__main__':
    assert parse_reply('{"reply": "Rohan is your grandson.", "remember": null}') == {'reply': 'Rohan is your grandson.', 'remember': None}
    got = parse_reply('```json\n{"reply":"ठीक है","remember":{"category":"place","content":"Keys are in the  top drawer"}}\n```')
    assert got == {'reply': 'ठीक है', 'remember': {'category': 'place', 'content': 'Keys are in the top drawer'}}
    assert parse_reply('{"reply":"ok","remember":{"category":"bogus","content":"x"}}')['remember']['category'] == 'note'
    assert parse_reply('just text')['reply'] == 'just text'
    assert parse_reply('{"reply":"ok","remember":{"category":"note","content":"  "}}')['remember'] is None
    print('assistant parse checks passed')
