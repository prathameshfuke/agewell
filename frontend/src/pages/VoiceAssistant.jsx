import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { BookHeart, Mic, Send, Square, Volume2 } from 'lucide-react'
import { api } from '../api/client'
import { useAuth } from '../contexts/AuthContext'
import { ElderPage, Split } from '../components/ElderNav'
import { useT } from '../lib/i18n'

const MAX_RECORDING_MS = 30000
const Recognition = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)

/** Plays the server's voice, or the phone's own voice when the server sent none (all TTS providers down). */
function say(reply, audioBase64, language) {
  window.speechSynthesis?.cancel()
  if (audioBase64) {
    const audio = new Audio(`data:audio/wav;base64,${audioBase64}`)
    return audio.play().catch(() => {})
  }
  if (!window.speechSynthesis) return
  const utterance = new SpeechSynthesisUtterance(reply)
  utterance.lang = language
  utterance.rate = 0.9
  window.speechSynthesis.speak(utterance)
}

export default function VoiceAssistant() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const { t, lang } = useT()
  const language = lang === 'hi' ? 'hi-IN' : 'en-IN'

  const [turns, setTurns] = useState([]) // {role, content, saved?, audio?, language?}
  const [state, setState] = useState('idle') // idle | listening | recording | thinking
  const [typed, setTyped] = useState('')
  const [error, setError] = useState('')
  const recognitionRef = useRef(null)
  const recorderRef = useRef(null)
  const stopTimerRef = useRef(null)
  // Browser recognition is free; after it fails once (no network service, blocked) record audio for the server.
  const useBrowserStt = useRef(Boolean(Recognition))
  const endRef = useRef(null)
  const inputRef = useRef(null)

  // Braces matter: newer browsers return a Promise from scrollIntoView, and React would call it as the cleanup.
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [turns])
  useEffect(() => () => {
    recognitionRef.current?.abort()
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
    clearTimeout(stopTimerRef.current)
    window.speechSynthesis?.cancel()
  }, [])

  const ask = async ({ text, audio }) => {
    setState('thinking')
    setError('')
    if (text) setTurns((list) => [...list, { role: 'user', content: text }])
    const history = turns.slice(-6).map(({ role, content }) => ({ role, content }))
    const result = await api.askAssistant(user.id, { text, audio, language, history })
    setState('idle')
    // Failures read as the assistant talking, not as an app error.
    if (!result || result.success === false) {
      const reply = result?.error === 'We could not hear anything. Please try again.'
        ? t('I did not hear anything. Please press the button and speak again.')
        : t('I could not connect just now. Please check the internet and try again in a moment.')
      setTurns((list) => [...list, { role: 'assistant', content: reply, language }])
      say(reply, null, language)
      return
    }
    setTurns((list) => [
      ...(text || !result.transcript ? list : [...list, { role: 'user', content: result.transcript }]),
      { role: 'assistant', content: result.reply, saved: result.saved_memory, audio: result.audio_base64, language: result.language },
    ])
    say(result.reply, result.audio_base64, result.language || language)
    if (result.needs_text) inputRef.current?.focus()
  }

  const startBrowserStt = () => {
    const recognition = new Recognition()
    recognition.lang = language
    recognition.interimResults = false
    recognition.maxAlternatives = 1
    let heard = ''
    recognition.onresult = (e) => { heard = e.results[0][0].transcript }
    recognition.onerror = (e) => {
      if (e.error === 'no-speech' || e.error === 'aborted') return
      if (e.error === 'not-allowed') setError(t('Please allow the microphone for AgeWell, then try again.'))
      else { useBrowserStt.current = false; setError(t('Please press the button and speak again.')) }
    }
    recognition.onend = () => {
      recognitionRef.current = null
      if (heard.trim()) ask({ text: heard.trim() })
      else setState('idle')
    }
    recognitionRef.current = recognition
    setState('listening')
    recognition.start()
  }

  const startRecording = async () => {
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      setError(t('Please allow the microphone for AgeWell, then try again.'))
      return
    }
    const recorder = new MediaRecorder(stream)
    const chunks = []
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data)
    recorder.onstop = () => {
      clearTimeout(stopTimerRef.current)
      stream.getTracks().forEach((track) => track.stop())
      const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
      if (blob.size) ask({ audio: blob })
      else setState('idle')
    }
    recorderRef.current = recorder
    recorder.start()
    setState('recording')
    stopTimerRef.current = setTimeout(() => recorder.state === 'recording' && recorder.stop(), MAX_RECORDING_MS)
  }

  const toggleMic = () => {
    setError('')
    window.speechSynthesis?.cancel()
    if (state === 'listening') return recognitionRef.current?.stop()
    if (state === 'recording') return recorderRef.current?.stop()
    if (state !== 'idle') return undefined
    if (useBrowserStt.current) return startBrowserStt()
    if (typeof MediaRecorder === 'undefined') return setError(t('This browser cannot record. Please type your question.'))
    return startRecording()
  }

  const sendTyped = (e) => {
    e.preventDefault()
    if (!typed.trim() || state !== 'idle') return
    const text = typed.trim()
    setTyped('')
    ask({ text })
  }

  const busy = state === 'thinking'
  const live = state === 'listening' || state === 'recording'

  return (
    <ElderPage title={t('Talk to AgeWell')} subtitle={t('Ask about your medicines or the people and things you saved. Say "remember that ..." to save something new.')} art="voice">
      <Split
        aside={
          <button type="button" onClick={() => navigate('/elder/memories')} className="band flex w-full items-center gap-4 text-left">
            <BookHeart className="h-10 w-10 shrink-0 text-primary" strokeWidth={1.5} aria-hidden="true" />
            <span>
              <span className="block text-xl font-bold">{t('Memory bank')}</span>
              <span className="mt-1 block text-lg text-sage-700">{t('See and change what the assistant remembers.')}</span>
            </span>
          </button>
        }
      >
        <section aria-live="polite" aria-label={t('Conversation')} className="space-y-4">
          {turns.length === 0 && (
            <p className="text-xl text-sage-700">
              {t('Try: "Who is Rohan?" or "Remember that my glasses are on the bedside table."')}
            </p>
          )}
          {turns.map((turn, i) => (
            <div key={i} className={turn.role === 'user' ? 'ml-8 rounded-[20px] bg-paper-2 p-4 sm:ml-16' : 'mr-8 rounded-[20px] border border-line bg-white p-4 sm:mr-16'}>
              <p className="break-words text-xl">{turn.content}</p>
              {turn.role === 'assistant' && (
                <div className="mt-2 flex flex-wrap items-center gap-3">
                  <button type="button" onClick={() => say(turn.content, turn.audio, turn.language || language)}
                    className="inline-flex min-h-11 items-center gap-2 rounded-full px-3 text-base text-primary hover:bg-paper-2">
                    <Volume2 className="h-5 w-5" aria-hidden="true" /> {t('Hear again')}
                  </button>
                  {turn.saved && <span className="text-base font-bold text-emerald-800">{t('Saved to your memory bank')}</span>}
                </div>
              )}
            </div>
          ))}
          <div ref={endRef} />
        </section>

        {error && <p role="alert" className="text-lg font-bold text-rose-700">{error}</p>}

        <div className="flex flex-col items-center gap-3">
          <button
            type="button"
            onClick={toggleMic}
            disabled={busy}
            aria-pressed={live}
            className={`flex h-28 w-28 items-center justify-center rounded-full text-white shadow-elevated transition-transform focus-visible:outline focus-visible:outline-4 focus-visible:outline-offset-4 focus-visible:outline-primary disabled:opacity-60 ${live ? 'scale-105 bg-rose-600' : 'bg-primary'}`}
          >
            {live ? <Square className="h-12 w-12" aria-hidden="true" /> : <Mic className="h-12 w-12" aria-hidden="true" />}
            <span className="sr-only">{live ? t('Stop') : t('Press and speak')}</span>
          </button>
          <p className="text-xl font-bold" role="status">
            {busy ? t('Thinking...') : live ? t('Listening... press again when you finish') : t('Press and speak')}
          </p>
        </div>

        <form onSubmit={sendTyped} className="flex gap-2" aria-label={t('Type instead')}>
          <label className="min-w-0 flex-1">
            <span className="sr-only">{t('Type instead')}</span>
            <input ref={inputRef} value={typed} onChange={(e) => setTyped(e.target.value)} maxLength={500} lang={lang}
              placeholder={t('Or type your question here')} className="input w-full text-lg" />
          </label>
          <button type="submit" disabled={busy || !typed.trim()} className="btn-primary shrink-0" aria-label={t('Send')}>
            <Send strokeWidth={1.75} aria-hidden="true" />
          </button>
        </form>
      </Split>
    </ElderPage>
  )
}
