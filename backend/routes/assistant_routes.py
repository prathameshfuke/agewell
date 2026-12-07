"""POST /api/assistant/ask: one voice-assistant turn for the signed-in elder."""
import json

from flask import Blueprint, jsonify, request

from auth import is_self
from services import assistant
from services.settings_service import get_supabase_client

bp = Blueprint('assistant', __name__, url_prefix='/api/assistant')

MAX_AUDIO_BYTES = 5 * 1024 * 1024  # about a minute of compressed speech; the screen stops recording at 30 s
LANGUAGES = set(assistant.LANGUAGE_NAMES)


def _history(raw):
    """Last few turns from the client, as chat messages. Anything malformed is dropped."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(raw, list):
        return []
    turns = [{'role': t['role'], 'content': str(t.get('content') or '')[:500]}
             for t in raw[-6:] if isinstance(t, dict) and t.get('role') in ('user', 'assistant')]
    return [t for t in turns if t['content']]


@bp.route('/transcribe', methods=['POST'])
def transcribe():
    """Speech to text only (symptom screen, when the browser's own recognition does not work)."""
    audio = request.files.get('audio')
    data = audio.read(MAX_AUDIO_BYTES + 1) if audio else b''
    if not data or len(data) > MAX_AUDIO_BYTES:
        return jsonify({'error': 'Please record up to 30 seconds and try again.'}), 400
    try:
        text, _, _ = assistant.transcribe(data, audio.filename or 'speech.webm', audio.mimetype or 'audio/webm')
    except RuntimeError:
        return jsonify({'error': 'Voice typing is not available right now. Please type instead.'}), 422
    return jsonify({'success': True, 'text': text})


@bp.route('/ask', methods=['POST'])
def ask():
    """Multipart (audio file in 'audio') or JSON/form 'text', plus user_id, language (hi-IN/en-IN/...), history."""
    body = request.get_json(silent=True) or request.form
    user_id = str(body.get('user_id') or '').strip().lower()
    if not user_id or not is_self(user_id):
        return jsonify({'error': 'Only you can talk to your own assistant.'}), 403
    language = body.get('language') if body.get('language') in LANGUAGES else 'hi-IN'

    text, stt_provider = ' '.join(str(body.get('text') or '').split())[:500], None
    audio = request.files.get('audio')
    data = audio.read(MAX_AUDIO_BYTES + 1) if audio and not text else b''
    if data:
        if len(data) > MAX_AUDIO_BYTES:
            return jsonify({'error': 'That recording is too long. Please keep it under 30 seconds.'}), 400
        try:
            text, detected, stt_provider = assistant.transcribe(data, audio.filename or 'speech.webm',
                                                                 audio.mimetype or 'audio/webm')
        except RuntimeError:
            # Every speech service is out (credits, outage). Ask kindly for typing instead of showing an error.
            reply = ('माफ़ कीजिए, मैं अभी ठीक से सुन नहीं पाई। क्या आप नीचे लिखकर पूछ सकते हैं?' if language == 'hi-IN' else
                     'Sorry, I could not hear that clearly. Could you type it below instead?')
            audio_b64, tts_provider = assistant.speak(reply, language)
            return jsonify({'transcript': '', 'reply': reply, 'language': language, 'needs_text': True,
                            'saved_memory': None, 'audio_base64': audio_b64, 'audio_format': 'wav' if audio_b64 else None,
                            'providers': {'stt': None, 'chat': None, 'tts': tts_provider}})
        if detected in LANGUAGES:
            language = detected
    if not text:
        return jsonify({'error': 'We could not hear anything. Please try again.'}), 400

    # answer() falls back to a basic reply from the memory bank when no AI service is left, so no 503 here.
    result = assistant.answer(get_supabase_client(), user_id, text, language, _history(body.get('history')))

    audio_b64, tts_provider = assistant.speak(result['reply'], language)
    return jsonify({
        'transcript': text, 'reply': result['reply'], 'language': language,
        'saved_memory': result['saved_memory'],
        'audio_base64': audio_b64, 'audio_format': 'wav' if audio_b64 else None,
        'providers': {'stt': stt_provider, 'chat': result['chat_provider'], 'tts': tts_provider},
    })
