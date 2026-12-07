import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { ArrowLeft, Mic, MicOff, Send, Stethoscope } from 'lucide-react'

import { api } from '../../api/client'
import { useAuth } from '../../contexts/AuthContext'
import ElderNav from '../../components/ElderNav'
import FamilyNav from '../../components/FamilyNav'
import { Card, Button } from '../../components/ui'
import { PageLayout, PageHeader, PageMain, PageSection } from '../../components/layout'

const DIAGNOSIS_COMPLAINT_DRAFT_KEY = 'agewell_diagnosis_complaint_draft'
const SPEECH_CONNECTORS = new Set(['and', 'or', 'but', 'then', 'because'])

function normalizeSpeechToken(token) {
    return (token || '').toLowerCase().replace(/^[^\p{L}\p{M}\p{N}']+|[^\p{L}\p{M}\p{N}']+$/gu, '')
}

function compactSpeechPrefixes(tokens) {
    const output = []
    let index = 0

    while (index < tokens.length) {
        let overlap = 0
        const maxOverlap = Math.min(output.length, tokens.length - index)
        const previousToken = normalizeSpeechToken(output[output.length - 1])
        const canTreatAsRestart = !SPEECH_CONNECTORS.has(previousToken)

        if (canTreatAsRestart) {
            for (let size = maxOverlap; size >= 1; size -= 1) {
                if (output.length > 1 && size < 2) continue

                let matches = true
                for (let offset = 0; offset < size; offset += 1) {
                    if (normalizeSpeechToken(output[offset]) !== normalizeSpeechToken(tokens[index + offset])) {
                        matches = false
                        break
                    }
                }

                if (matches) {
                    overlap = size
                    break
                }
            }
        }

        if (overlap > 0) {
            index += overlap
            continue
        }

        output.push(tokens[index])
        index += 1
    }

    return output
}

function compactIncrementalSpeech(rawText) {
    const normalized = (rawText || '')
        .replace(/[|]+/g, ' ')
        .replace(/\s+([,.!?;:])/g, '$1')
        .replace(/\s+/g, ' ')
        .trim()

    if (!normalized) return ''

    const tokens = normalized.split(/\s+/)
    let compactedTokens = compactSpeechPrefixes(tokens)

    const prefixLength = Math.min(3, compactedTokens.length)
    if (prefixLength >= 2) {
        const prefix = compactedTokens.slice(0, prefixLength).map(normalizeSpeechToken)
        const restartIndexes = []

        for (let index = 0; index <= tokens.length - prefixLength; index += 1) {
            const matches = prefix.every((token, offset) => normalizeSpeechToken(tokens[index + offset]) === token)
            if (matches) restartIndexes.push(index)
        }

        if (restartIndexes.length >= 3) {
            const latestRestart = restartIndexes[restartIndexes.length - 1]
            compactedTokens = compactSpeechPrefixes(tokens.slice(latestRestart))
        }
    }

    return compactedTokens
        .join(' ')
        .replace(/\s+([,.!?;:])/g, '$1')
        .replace(/[.:;,\s]+$/g, '')
        .trim()
}

function cleanComplaintText(rawText) {
    return compactIncrementalSpeech(rawText)
}

function saveComplaintDraft(value) {
    try {
        sessionStorage.setItem(DIAGNOSIS_COMPLAINT_DRAFT_KEY, value)
    } catch {
        // Ignore storage errors and continue typing.
    }
}

function mergeComplaintParts(existing, spoken) {
    const base = cleanComplaintText(existing)
    const next = cleanComplaintText(spoken)

    if (!base) return next
    if (!next) return base

    const normalizedBase = base.toLowerCase()
    const normalizedNext = next.toLowerCase()

    if (normalizedBase.endsWith(normalizedNext)) return base
    if (normalizedNext.startsWith(normalizedBase)) return next

    return `${base} ${next}`.trim()
}

export default function SymptomInput() {
    const navigate = useNavigate()
    const { user, profile, activeRole, linkedElderId } = useAuth()

    const [complaint, setComplaint] = useState(() => {
        try {
            return sessionStorage.getItem(DIAGNOSIS_COMPLAINT_DRAFT_KEY) || ''
        } catch {
            return ''
        }
    })
    const [listening, setListening] = useState(false)
    // Speech recognition needs the language up front; most users speak Hindi, so that is the default.
    const [voiceLang, setVoiceLang] = useState(() => localStorage.getItem('voiceLang') || 'hi-IN')
    const [submitting, setSubmitting] = useState(false)
    const [error, setError] = useState('')

    const recognitionRef = useRef(null)
    const voiceBaseRef = useRef('')
    const voiceTranscriptRef = useRef('')
    const recorderRef = useRef(null)
    // Some browsers expose speech recognition with no working service behind it: then record for the server.
    const useServerStt = useRef(!(window.SpeechRecognition || window.webkitSpeechRecognition))

    useEffect(() => () => {
        if (recorderRef.current?.state === 'recording') {
            recorderRef.current.onstop = null
            recorderRef.current.stream.getTracks().forEach((track) => track.stop())
        }
    }, [])

    const patientId = useMemo(() => {
        if (activeRole === 'caregiver') return linkedElderId
        return user?.id
    }, [activeRole, profile, user])

    const updateComplaintFromVoice = useCallback((spokenText) => {
        const mergedComplaint = mergeComplaintParts(voiceBaseRef.current, spokenText)
        setComplaint(mergedComplaint)
        saveComplaintDraft(mergedComplaint)
    }, [])

    useEffect(() => {
        const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition
        if (!SpeechRecognition) return

        const recognition = new SpeechRecognition()
        recognition.continuous = true
        recognition.interimResults = true
        recognition.maxAlternatives = 1

        recognition.onresult = (event) => {
            const finalParts = []
            const interimParts = []

            for (let index = 0; index < event.results.length; index += 1) {
                const result = event.results[index]
                const transcript = result?.[0]?.transcript || ''
                if (!transcript) continue

                if (result.isFinal) {
                    finalParts.push(transcript)
                } else {
                    interimParts.push(transcript)
                }
            }

            const transcript = cleanComplaintText([...finalParts, ...interimParts].join(' '))
            if (!transcript) return

            voiceTranscriptRef.current = transcript
            updateComplaintFromVoice(transcript)
        }

        recognition.onend = () => setListening(false)
        recognition.onerror = (event) => {
            setListening(false)
            if (event.error === 'aborted' || event.error === 'no-speech') return
            if (event.error === 'not-allowed') {
                setError('Please allow the microphone for AgeWell, then try again.')
                return
            }
            useServerStt.current = true
            setError('Please press Voice Input and speak again.')
        }

        recognitionRef.current = recognition

        return () => {
            try {
                recognition.abort()
            } catch {
                // The browser may already have stopped recognition.
            }
        }
    }, [updateComplaintFromVoice])

    const recordForServer = async () => {
        let stream
        try {
            stream = await navigator.mediaDevices.getUserMedia({ audio: true })
        } catch {
            setError('Please allow the microphone for AgeWell, then try again.')
            return
        }
        const recorder = new MediaRecorder(stream)
        const chunks = []
        const timer = setTimeout(() => recorder.state === 'recording' && recorder.stop(), 30000)
        recorder.ondataavailable = (event) => event.data.size && chunks.push(event.data)
        recorder.onstop = async () => {
            clearTimeout(timer)
            stream.getTracks().forEach((track) => track.stop())
            setListening(false)
            const result = await api.transcribe(new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }))
            if (result.text) updateComplaintFromVoice(result.text)
            else setError(result.error || 'We could not hear anything. Please try again.')
        }
        recorderRef.current = recorder
        recorder.start()
        setListening(true)
    }

    const toggleVoiceInput = () => {
        setError('')
        if (listening) {
            if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
            else recognitionRef.current?.stop()
            setListening(false)
            return
        }

        voiceBaseRef.current = cleanComplaintText(complaint)
        voiceTranscriptRef.current = ''

        if (useServerStt.current) {
            recordForServer()
            return
        }

        try {
            recognitionRef.current.lang = voiceLang
            recognitionRef.current.start()
            setListening(true)
        } catch {
            setListening(false)
            setError('Voice input is already active. Please stop it and try again.')
        }
    }

    const handleSubmit = async () => {
        if (!patientId) {
            setError('No patient profile found for diagnosis session.')
            return
        }

        const cleanedComplaint = cleanComplaintText(complaint)

        if (!cleanedComplaint) {
            setError('Please describe your symptoms first.')
            return
        }

        if (cleanedComplaint !== complaint) {
            setComplaint(cleanedComplaint)
            saveComplaintDraft(cleanedComplaint)
        }

        setSubmitting(true)
        setError('')

        const result = await api.startDiagnosisSession(patientId, cleanedComplaint)
        setSubmitting(false)

        if (!result.success) {
            setError(result.error || 'Could not start diagnosis session.')
            return
        }

        const firstQuestion =
            result.next_question ||
            result.initial_question ||
            result.initialQuestion ||
            result.question ||
            ''
        const normalizedFirstQuestion = (firstQuestion || '').trim()
        const safeFirstQuestion = /^error[:\s]/i.test(normalizedFirstQuestion)
            ? 'Are your symptoms getting worse compared to earlier today?'
            : normalizedFirstQuestion

        if (!safeFirstQuestion) {
            setError('Diagnosis service did not return the first question. Please retry.')
            return
        }

        try {
            sessionStorage.removeItem(DIAGNOSIS_COMPLAINT_DRAFT_KEY)
            sessionStorage.setItem(
                `agewell_diag_qa_${result.session_id}`,
                JSON.stringify({
                    session_id: result.session_id,
                    currentQuestion: safeFirstQuestion,
                    extractedSymptoms: result.extracted_symptoms || [],
                    qaPairs: [],
                    progress: '1/8',
                    done: false,
                    audioBase64: result.audio_base64 || null,
                })
            )
        } catch {
            // Ignore storage errors and continue with flow.
        }

        navigate(`/diagnosis/qa?session_id=${encodeURIComponent(result.session_id)}`, {
            replace: true,
            state: {
                session_id: result.session_id,
                next_question: safeFirstQuestion,
                initial_question: safeFirstQuestion,
                extracted_symptoms: result.extracted_symptoms || [],
                raw_complaint: cleanedComplaint,
                patient_id: patientId,
                audio_base64: result.audio_base64 || null,
                has_audio: Boolean(result.has_audio),
            }
        })
    }

    return (
        <PageLayout
            header={
                <PageHeader>
                    <div className="flex items-center gap-3">
                        <motion.button
                            whileTap={{ scale: 0.95 }}
                            onClick={() => navigate('/diagnosis')}
                            className="btn-icon-ghost"
                            aria-label="Back"
                        >
                            <ArrowLeft className="w-6 h-6" />
                        </motion.button>
                        <div>
                            <h1 className="text-2xl font-serif text-sage-900">Describe your symptoms</h1>
                        </div>
                    </div>
                </PageHeader>
            }
            nav={activeRole === 'caregiver' ? <FamilyNav /> : <ElderNav onImOk={() => { }} />}
        >
            <PageMain>
                <PageSection>
                    <Card>
                        <div className="flex items-center gap-2 mb-3">
                            <Stethoscope className="w-5 h-5 text-sage-600" />
                            <h2 className="text-xl font-bold text-sage-800">What are you feeling today?</h2>
                        </div>

                        <textarea
                            value={complaint}
                            onChange={(e) => {
                                const nextValue = e.target.value
                                setComplaint(nextValue)
                                saveComplaintDraft(nextValue)
                            }}
                            placeholder="Example: I feel dizzy since morning and my chest feels heavy."
                            className="w-full min-h-32 p-4 text-lg rounded-2xl border-2 border-sage-200 focus:outline-none focus:ring-2 focus:ring-sage-300 resize-y"
                        />

                        <div className="mt-4 flex items-center gap-2" role="group" aria-label="Voice language">
                            <span className="text-sage-700">Speak in:</span>
                            {[['hi-IN', 'हिंदी', 'hi'], ['en-IN', 'English', 'en']].map(([code, label, lang]) => (
                                <button
                                    key={code}
                                    type="button"
                                    lang={lang}
                                    aria-pressed={voiceLang === code}
                                    disabled={listening}
                                    onClick={() => { setVoiceLang(code); localStorage.setItem('voiceLang', code) }}
                                    className={`rounded-xl border-2 px-4 py-2 text-lg ${voiceLang === code ? 'border-sage-600 bg-sage-100 font-semibold' : 'border-sage-200'}`}
                                >
                                    {label}
                                </button>
                            ))}
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-4">
                            <Button
                                variant={listening ? 'danger' : 'secondary'}
                                size="lg"
                                icon={listening ? MicOff : Mic}
                                onClick={toggleVoiceInput}
                                fullWidth
                            >
                                {listening ? 'Stop Listening' : 'Voice Input'}
                            </Button>
                            <Button
                                variant="primary"
                                size="lg"
                                icon={Send}
                                iconPosition="right"
                                onClick={handleSubmit}
                                loading={submitting}
                                fullWidth
                            >
                                Start Questions
                            </Button>
                        </div>

                        {error && (
                            <p className="text-rose-600 font-semibold mt-3 text-lg">{error}</p>
                        )}
                    </Card>
                </PageSection>
            </PageMain>
        </PageLayout>
    )
}
