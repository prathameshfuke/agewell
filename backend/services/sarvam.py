"""Sarvam AI REST calls: speech to text (Saaras), chat (Sarvam 105B), text to speech (Bulbul).

Keys: SARVAM_API_KEYS, comma separated (several accounts are fine), or a single SARVAM_API_KEY.
A key that comes back out of credits, invalid or rate limited (402/403/429) rests for
SARVAM_COOLDOWN_SECONDS and the next key is tried. With every key resting, callers use their fallbacks.
SARVAM_FEATURES (default "stt,chat,tts") picks which parts may spend Sarvam credits at all,
e.g. "tts" keeps Sarvam only for the Hindi voice.
"""
import logging
import os
import time

import requests

logger = logging.getLogger(__name__)

BASE_URL = 'https://api.sarvam.ai'
STT_MODEL = os.getenv('SARVAM_STT_MODEL', 'saaras:v4')
CHAT_MODEL = os.getenv('SARVAM_CHAT_MODEL', 'sarvam-105b-conversations')
TTS_MODEL = os.getenv('SARVAM_TTS_MODEL', 'bulbul:v3')
TTS_SPEAKER = os.getenv('SARVAM_TTS_SPEAKER', 'priya')
COOLDOWN_SECONDS = int(os.getenv('SARVAM_COOLDOWN_SECONDS', '3600'))
TTS_LANGUAGES = {'bn-IN', 'en-IN', 'gu-IN', 'hi-IN', 'kn-IN', 'ml-IN', 'mr-IN', 'od-IN', 'pa-IN', 'ta-IN', 'te-IN'}

# ponytail: per-process cooldowns; each gunicorn worker learns about an empty key on its own first failure.
_resting = {}  # key -> monotonic time it may be used again


class SarvamError(Exception):
    pass


def _keys():
    raw = os.getenv('SARVAM_API_KEYS', '') or os.getenv('SARVAM_API_KEY', '')
    return [k.strip() for k in raw.split(',') if k.strip()]


def _ready_keys():
    now = time.monotonic()
    return [k for k in _keys() if _resting.get(k, 0) <= now]


def enabled(feature):
    """True when Sarvam may be used for feature ('stt', 'chat' or 'tts') right now."""
    features = {f.strip() for f in os.getenv('SARVAM_FEATURES', 'stt,chat,tts').lower().split(',')}
    return feature in features and bool(_ready_keys())


def _post(path, timeout, **kwargs):
    """POST with the first usable key, moving to the next key when one is out of credits or limited."""
    last = 'no usable Sarvam key'
    for index, key in enumerate(_ready_keys()):
        try:
            response = requests.post(f'{BASE_URL}{path}', headers={'api-subscription-key': key}, timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            raise SarvamError(type(exc).__name__) from exc  # network trouble is not the key's fault
        if response.status_code in (402, 403, 429):
            _resting[key] = time.monotonic() + COOLDOWN_SECONDS
            logger.warning('Sarvam key #%s returned %s; resting it for %ss', index + 1, response.status_code, COOLDOWN_SECONDS)
            last = f'HTTP {response.status_code}'
            continue
        if not response.ok:
            raise SarvamError(f'HTTP {response.status_code}')
        try:
            return response.json()
        except ValueError as exc:
            raise SarvamError('bad JSON') from exc
    raise SarvamError(last)


def transcribe(audio, filename, mimetype):
    """Speech to text with language auto-detect. Returns (transcript, language_code)."""
    data = _post('/speech-to-text', 30, files={'file': (filename, audio, mimetype)},
                 data={'model': STT_MODEL, 'mode': 'transcribe', 'language_code': 'unknown'})
    return (data.get('transcript') or '').strip(), data.get('language_code') or ''


def chat(messages, max_tokens=400):
    data = _post('/v2/chat/completions', 30, json={
        'model': CHAT_MODEL, 'messages': messages, 'temperature': 0.3, 'max_tokens': max_tokens,
        'response_format': {'type': 'json_object'}})
    try:
        return (data['choices'][0]['message']['content'] or '').strip()
    except (KeyError, IndexError, TypeError) as exc:
        raise SarvamError('no choices') from exc


def speak(text, language):
    """Text to speech. Returns base64 WAV."""
    data = _post('/text-to-speech', 20, json={
        'text': text[:2500], 'language_code': language if language in TTS_LANGUAGES else 'en-IN',
        'model': TTS_MODEL, 'speaker': TTS_SPEAKER, 'pace': 0.9})
    audios = data.get('audios') or []
    if not audios:
        raise SarvamError('no audio')
    return audios[0]
