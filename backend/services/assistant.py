"""Voice assistant: answers from the elder's memory bank and medicine list, and saves new memories.

Each step tries Sarvam first, then a fallback, so running out of Sarvam credits never breaks the assistant:
  speech to text  Sarvam Saaras  -> Groq Whisper     (the browser's own recognition runs before both)
  reply           Sarvam 105B    -> Groq chat model
  voice           Sarvam Bulbul  -> Bhashini         -> none (the browser reads the reply aloud)
With no chat provider left, basic_answer() still replies from the memory bank and medicine list, so the
elder sees a simpler answer, never an error. Spoken audio and replies are cached in ai_cache.
"""
import json
import logging
import os
import re

from services import ai_cache, sarvam
from services import tts as bhashini
from services.groq_service import MODEL as GROQ_MODEL, _get_client as groq_client

logger = logging.getLogger(__name__)

CATEGORIES = ('person', 'place', 'routine', 'health', 'story', 'note')
CATEGORY_ALIASES = {'location': 'place', 'people': 'person', 'relative': 'person', 'family': 'person',
                    'contact': 'person', 'schedule': 'routine', 'habit': 'routine', 'medical': 'health',
                    'memory': 'story', 'fact': 'note', 'other': 'note'}
LANGUAGE_NAMES = {'hi-IN': 'Hindi', 'en-IN': 'English', 'bn-IN': 'Bengali', 'gu-IN': 'Gujarati', 'kn-IN': 'Kannada',
                  'ml-IN': 'Malayalam', 'mr-IN': 'Marathi', 'od-IN': 'Odia', 'pa-IN': 'Punjabi', 'ta-IN': 'Tamil',
                  'te-IN': 'Telugu'}
GROQ_WHISPER = os.getenv('GROQ_WHISPER_MODEL', 'whisper-large-v3')
TTS_CACHE_SECONDS = 30 * 24 * 3600  # same sentence, same voice -> same audio
CHAT_CACHE_SECONDS = 6 * 3600       # same question with the same memories and medicines -> same answer

SYSTEM = """Answer with only a JSON object: {{"reply": "...", "remember": null}} or, to save a fact,
{{"reply": "...", "remember": {{"category": "person|place|routine|health|story|note", "content": "..."}}}}

You are AgeWell's voice companion for an older person in India{name_part}. Speak like a kind, patient family member.
"reply" is what you say: {language}, 1 to 3 short spoken sentences, no markdown, no lists, no emojis.
Talk to the user as "you" (in Hindi, "आप"). The memory bank is written from the user's side: "my grandson" means the user's grandson, so you say "your grandson" (आपका पोता).

Memory bank (facts the user and their family saved, newest first):
{memories}

Today's medicines:
{medicines}

Rules:
- For questions about people, places, where things are kept or routines, use only the memory bank. If the answer is not there, say you do not know yet and offer to remember it.
- Never diagnose and never suggest starting, stopping or changing a medicine or dose. For medicine doubts, say to ask their doctor or family.
- If they mention a fall, chest pain, trouble breathing, a lot of pain or feeling very unwell, tell them to press the red Emergency button or call 112 now.
- When they ask you to remember something, or tell you a lasting personal fact (a person's name or relation, where something is kept, a routine), save it in "remember".
- Write "content" as one short sentence in the user's own words and language, from their side, e.g. "मेरा चश्मा अलमारी में है" or "My glasses are in the cupboard". Never write "the user".
- Only say you saved something when "remember" is filled in."""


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


def _speak_uncached(text, language):
    if sarvam.enabled('tts'):
        try:
            return sarvam.speak(text, language), 'sarvam'
        except sarvam.SarvamError as exc:
            logger.warning('Sarvam TTS failed (%s); trying Bhashini', exc)
    audio = bhashini.text_to_speech(text, language)
    return (audio['audio_base64'], 'bhashini') if audio else (None, 'browser')


def speak(text, language):
    """(base64 WAV or None, provider). Audio is cached, so a repeated sentence costs nothing."""
    parts = [text, language, sarvam.TTS_MODEL, sarvam.TTS_SPEAKER]
    cached = ai_cache.get('tts', parts)
    if cached:
        return cached, 'cache'
    audio, provider = _speak_uncached(text, language)
    if audio:
        ai_cache.put('tts', parts, audio, TTS_CACHE_SECONDS)
    return audio, provider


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
        category = str(memory.get('category') or '').lower().strip()
        category = category if category in CATEGORIES else CATEGORY_ALIASES.get(category, 'note')
        memory = {'category': category, 'content': content} if content else None
    else:
        memory = None
    return {'reply': reply, 'remember': memory}


EMERGENCY_WORDS = ('chest pain', 'fell', 'fall', 'breath', 'faint', 'bleeding', 'stroke', 'unconscious',
                   'सीने', 'छाती', 'गिर', 'सांस', 'साँस', 'बेहोश', 'खून', 'चक्कर')
MEDICINE_WORDS = ('medicine', 'medicines', 'tablet', 'tablets', 'pill', 'pills', 'dose', 'दवा', 'दवाई', 'दवाइयाँ', 'गोली')
REMEMBER = [re.compile(p, re.I | re.S) for p in (
    r'^\s*(?:please\s+)?remember(?:\s+that)?[\s,:]+(.+)$',
    r'^\s*याद\s+(?:रखो|रखना|रखिए|रखें|रख\s+लो|रख\s+लीजिए)\s*(?:कि)?[\s,:]*(.+)$',
    r'^(.+?)\s*(?:,\s*)?(?:यह\s+)?याद\s+(?:रखो|रखना|रखिए|रखें|रख\s+लो|रख\s+लीजिए)\s*[।.!]?\s*$',
)]
STOPWORDS = {'the', 'is', 'are', 'was', 'what', 'who', 'where', 'when', 'how', 'my', 'me', 'did', 'do', 'does', 'a',
             'an', 'of', 'to', 'in', 'on', 'i', 'you', 'please', 'tell', 'about', 'कौन', 'क्या', 'कहाँ', 'कहां', 'कब',
             'है', 'हैं', 'था', 'मेरा', 'मेरी', 'मेरे', 'मुझे', 'का', 'की', 'के', 'को', 'में', 'और', 'बताओ', 'बताइए'}


def _words(text):
    # \w alone splits Hindi at every vowel sign (matra); keep the whole Devanagari block except the danda.
    return {w for w in re.findall(r'[\wऀ-ॣ०-ॿ]+', (text or '').lower()) if w not in STOPWORDS and len(w) > 1}


def explicit_memory(text):
    """{'category': 'note', 'content': ...} when the user plainly said "remember that ..." / "याद रखो कि ..."."""
    for pattern in REMEMBER:
        match = pattern.match(text)
        fact = ' '.join(match.group(1).split()).strip(' .,।')[:300] if match else ''
        if fact:
            return {'category': 'note', 'content': fact}
    return None


def basic_answer(text, language, memories, med_text):
    """Reply without any AI service, from the memory bank and medicine list. Returns (reply, memory to save)."""
    hi = language == 'hi-IN'
    lowered = text.lower()
    if any(w in lowered for w in EMERGENCY_WORDS):
        return ('अगर आपको अभी तकलीफ़ है, तो लाल आपातकाल बटन दबाएँ या 112 पर फ़ोन करें।' if hi else
                'If you are unwell right now, please press the red Emergency button or call 112.'), None
    fact = explicit_memory(text)
    if fact:
        return ('ठीक है, मैंने यह याद रख लिया है।' if hi else 'Okay, I have saved that.'), fact
    if any(w in lowered for w in MEDICINE_WORDS) and med_text != '(none)':
        names = ', '.join(line[2:] for line in med_text.splitlines())
        return (f'आपकी दवाइयाँ हैं: {names}।' if hi else f'Your medicines are: {names}.'), None
    asked = _words(text)
    best = max(memories, key=lambda m: len(asked & _words(m['content'])), default=None)
    if best and asked & _words(best['content']):
        return (f'आपकी यादों में यह लिखा है: {best["content"]}' if hi else f'Here is what I have saved: {best["content"]}'), None
    return ('मुझे अभी इसका जवाब नहीं पता। आप इसे यादों के खज़ाने में सेव कर सकते हैं, या परिवार से पूछ सकते हैं।' if hi else
            'I do not know that yet. You can save it in your memory bank, or ask your family.'), None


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
    return first_name, memories, memory_text, med_text


def answer(client, elder_id, text, language, history):
    """Run one turn. Returns {'reply', 'saved_memory', 'chat_provider'}."""
    first_name, memories, memory_text, med_text = _context(client, elder_id)
    system = SYSTEM.format(name_part=f' named {first_name}' if first_name else '',
                           language=LANGUAGE_NAMES.get(language, 'Hindi'), memories=memory_text, medicines=med_text)
    messages = [{'role': 'system', 'content': system}, *history, {'role': 'user', 'content': text}]
    # The prompt holds the memories and medicines, so any change to them is a new cache key.
    cached = ai_cache.get('chat', messages)
    if cached:
        parsed, provider = parse_reply(cached), 'cache'
    else:
        try:
            raw, provider = _chat(messages)
            parsed = parse_reply(raw)
            if not parsed['remember'] and parsed['reply'] and not explicit_memory(text):  # never replay a save
                ai_cache.put('chat', messages, raw, CHAT_CACHE_SECONDS)
        except RuntimeError:
            reply, memory = basic_answer(text, language, memories, med_text)
            parsed, provider = {'reply': reply, 'remember': memory}, 'basic'
    if not parsed['remember']:
        # Safety net: a plain "remember that ..." is always saved, even if the model forgot to fill "remember".
        parsed['remember'] = explicit_memory(text)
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
    hi_meds = '- Metformin 500mg at 08:00'
    mems = [{'category': 'person', 'content': 'Rohan is my grandson, he lives in Pune'},
            {'category': 'place', 'content': 'Spare key is in the kitchen drawer'}]
    assert 'Rohan' in basic_answer('Who is Rohan?', 'en-IN', mems, hi_meds)[0]
    assert 'kitchen drawer' in basic_answer('where is the spare key', 'en-IN', mems, hi_meds)[0]
    assert basic_answer('remember that the doctor visit is on Monday', 'en-IN', mems, hi_meds)[1] == \
        {'category': 'note', 'content': 'the doctor visit is on Monday'}
    assert basic_answer('याद रखो कि चश्मा मेज़ पर है', 'hi-IN', mems, hi_meds)[1]['content'] == 'चश्मा मेज़ पर है'
    assert basic_answer('चश्मा मेज़ पर है, याद रखना', 'hi-IN', mems, hi_meds)[1]['content'] == 'चश्मा मेज़ पर है'
    assert 'Emergency' in basic_answer('I fell in the bathroom', 'en-IN', mems, hi_meds)[0]
    assert '112' in basic_answer('मुझे सीने में दर्द है', 'hi-IN', mems, hi_meds)[0]
    assert 'Metformin' in basic_answer('मेरी दवा कौन सी है', 'hi-IN', mems, hi_meds)[0]
    hi_mems = [{'category': 'place', 'content': 'मेरा चश्मा अलमारी में है'}, {'category': 'person', 'content': 'दादाजी का नाम रोहन है'}]
    assert 'अलमारी' in basic_answer('मेरा चश्मा कहाँ है', 'hi-IN', hi_mems, '(none)')[0]   # Hindi lookups used to match nothing
    assert basic_answer('what is the weather', 'en-IN', mems, hi_meds)[1] is None
    print('basic answer checks passed')
